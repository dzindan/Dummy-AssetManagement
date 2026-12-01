"""Live network verification: pings every IP recorded against a branch's
current assets (or, in "range" mode, every IP in a free-typed range/CIDR -
see parse_targets in app/scanner.py), pulls each live machine's PC serial /
PC model / monitor serial / monitor model / logged-on user over the network
(reusing app/scanner.py, lifted as-is from the standalone IP Scanner tool -
ping + `quser` + PowerShell Get-WmiObject, no extra dependencies), and
compares that against what was imported - so a mismatch (wrong serial or
model recorded, different person logged in than the asset is assigned to)
surfaces without a manual walkthrough. Range mode still cross-checks
against imported data (across every branch, not just one) for any scanned
IP that happens to match a known asset; an IP with nothing imported for it
just shows live values with no MATCH/MISMATCH to offer - a plain sweep,
useful for finding devices that were never imported at all.

This only works for machines reachable from wherever this app is running
(same LAN/VPN, WMI/RPC not blocked by firewall, an account with admin rights
on the target) - see the note on the Network Check page itself. A branch
being unreachable just shows every IP as "No response", same as the
original standalone scanner.
"""

from __future__ import annotations

import datetime as dt
import getpass
import io
import logging
import os
import threading
import uuid

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for

from .. import aal_dns, ad_os, asset_os, jobs
from ..auth import current_username, require_permission
from ..db import get_connection, get_setting, log_activity, set_setting
from ..exports import build_workbook, dated_download_name, match_text, send_workbook
from ..paths import safe_filename
from ..queries import get_branch, get_branches_with_current_assets, get_current_assets, os_coverage
from ..scanner import DEFAULT_CONCURRENCY, TargetParseError, parse_targets, run_scan
from ..text_utils import normalize_user_id, serial_key as _normalize_serial

bp = Blueprint("network_check", __name__, url_prefix="/network-check")

_SCANS: dict[str, dict] = {}
_LOCK = threading.Lock()

# On the central server several people scan from the one machine: each
# scan is its owner's (someone else's scan id answers 404, like an import
# job), one running scan per person, and a few at most at once - each one
# runs DEFAULT_CONCURRENCY probes (ping/quser/PowerShell processes) of
# its own. Finished scans are kept a while for their page / Export.
MAX_RUNNING_SCANS = 3
KEEP_FINISHED_SCANS = 30
KEEP_FINISHED_FOR = dt.timedelta(hours=12)


def reset_scans() -> None:
    with _LOCK:
        for state in _SCANS.values():
            state["stop_requested"] = True
        _SCANS.clear()


def _running(state: dict) -> bool:
    return not state["worker_done"]


def _trim_scans() -> None:
    """Forget the oldest finished scans (call with _LOCK held)."""
    now = dt.datetime.now()
    finished = [(sid, st) for sid, st in _SCANS.items() if not _running(st)]
    finished.sort(key=lambda kv: kv[1]["finished_at"] or kv[1]["started_at"])
    extra = max(0, len(finished) - KEEP_FINISHED_SCANS)
    for i, (sid, st) in enumerate(finished):
        if i < extra or now - (st["finished_at"] or st["started_at"]) > KEEP_FINISHED_FOR:
            del _SCANS[sid]


def _own_scan(scan_id: str) -> dict | None:
    """This person's scan (call with _LOCK held), else None."""
    state = _SCANS.get(scan_id)
    if state is None or state["owner"] != current_username():
        return None
    return state


def scan_identity() -> str:
    """The Windows account the probes run as - on the server, the
    scheduled task's service account; it needs admin rights on the PCs."""
    domain = os.environ.get("USERDOMAIN", "")
    user = getpass.getuser()
    return f"{domain}\\{user}" if domain else user


def running_scans() -> list[dict]:
    with _LOCK:
        return [{"owner": st["owner"], "label": st["branch_label"], "done": st["done"],
                 "total": st["total"], "started_at": st["started_at"]}
                for st in _SCANS.values() if _running(st)]


def _latest_own_scan_id() -> str:
    """This person's newest scan, so the page shows it again from any PC
    (the tab's own saved scan wins - see network_check.js)."""
    me = current_username()
    with _LOCK:
        mine = [(st["started_at"], sid) for sid, st in _SCANS.items() if st["owner"] == me]
    return max(mine)[1] if mine else ""

PC_DEVICE_NAMES = set(asset_os.PC_DEVICE_NAMES)
MONITOR_DEVICE_NAMES = {"LCD"}


def _live_pc_serial(hardware: dict | None) -> str:
    if not hardware:
        return ""
    system = hardware.get("system") or {}
    if not system.get("ok"):
        return ""
    items = system.get("items") or []
    return (items[0].get("Serial") or "").strip() if items else ""


def _live_pc_model(hardware: dict | None) -> str:
    if not hardware:
        return ""
    system = hardware.get("system") or {}
    if not system.get("ok"):
        return ""
    items = system.get("items") or []
    return (items[0].get("Model") or "").strip() if items else ""


def _live_monitor_serials(hardware: dict | None) -> list[str]:
    if not hardware:
        return []
    monitors = hardware.get("monitors") or {}
    if not monitors.get("ok"):
        return []
    return [(m.get("SerialNumber") or "").strip() for m in (monitors.get("items") or [])]


def _live_monitor_models(hardware: dict | None) -> list[str]:
    if not hardware:
        return []
    monitors = hardware.get("monitors") or {}
    if not monitors.get("ok"):
        return []
    return [(m.get("Model") or "").strip() for m in (monitors.get("items") or [])]


def _live_logon_users(sessions: dict | None) -> list[str]:
    if not sessions or not sessions.get("ok"):
        return []
    users = []
    for s in sessions.get("sessions") or []:
        username = s.get("username") or ""
        if "\\" in username:
            username = username.split("\\", 1)[1]
        users.append(username)
    return users


def _live_mac(hardware: dict | None) -> str:
    if not hardware:
        return ""
    mac_address = hardware.get("mac_address") or {}
    if not mac_address.get("ok"):
        return ""
    return mac_address.get("mac") or ""


def _live_os(live: dict) -> dict:
    return (live.get("uptime") or {}).get("os") or (live.get("hardware") or {}).get("os") or {}


def _live_os_text(live: dict) -> str:
    info = _live_os(live)
    text = asset_os.os_text({"os_name": info.get("name"), "os_version": info.get("version")})
    return f"{text} {info['arch']}" if text and info.get("arch") else text


def _save_os(live: dict) -> None:
    """Keep the scanned PC's OS (see app/asset_os.py). Never lets a database
    problem end the scan."""
    serial = _live_pc_serial(live.get("hardware"))
    if not serial or not _live_os(live):
        return
    try:
        conn = get_connection()
        try:
            if asset_os.save_scan(conn, serial, live["ip"], live.get("hostname") or "", _live_os(live)):
                conn.commit()
        finally:
            conn.close()
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).exception("Network Check: could not save the OS of %s", live.get("ip"))


UPDATABLE_FIELDS = {
    # field key -> (asset_items column to write)
    "pc_serial": "serial_tag",
    "pc_model": "model_device",
    "monitor_serial": "serial_tag",
    "monitor_model": "model_device",
    "user": "user_id_raw",
}


def compare_result(live: dict, imported_rows: list) -> dict:
    """Cross-check one scanned IP's live hardware/session info against every
    imported asset row recorded at that same IP (there can be several - a
    PC, its monitor, sharing one person's IP). Also carries the asset_items
    id(s) each field would need to write to if the user clicks "Update" on a
    mismatch - see apply_updates() below."""
    imported_pc = next((r for r in imported_rows if r["device_name"] in PC_DEVICE_NAMES and r["serial_tag"]), None)
    imported_monitor = next(
        (r for r in imported_rows if r["device_name"] in MONITOR_DEVICE_NAMES and r["serial_tag"]), None
    )
    imported_user_row = next((r for r in imported_rows if r["user_id_norm"] or r["full_name"]), None)

    live_pc_serial = _live_pc_serial(live.get("hardware"))
    live_pc_model = _live_pc_model(live.get("hardware"))
    live_monitor_serials = _live_monitor_serials(live.get("hardware"))
    live_monitor_models = _live_monitor_models(live.get("hardware"))
    live_users = _live_logon_users(live.get("sessions"))

    # Each *_match stays None ("N/A") whenever there's nothing live to
    # compare - either nothing was imported for that field, or the live read
    # itself failed/came back empty (offline machine, WMI blocked by
    # firewall, no monitor detected...). Only set True/False once there's an
    # actual live value to weigh against the imported one - otherwise "we
    # couldn't read it" would show as a false MISMATCH with no live value to
    # offer an Update for for (see UPDATABLE_FIELDS in network_check.js,
    # which already requires a live value before showing the button - this
    # keeps the badge honest about the same distinction).
    pc_match = None
    if imported_pc and live_pc_serial:
        pc_match = _normalize_serial(live_pc_serial) == _normalize_serial(imported_pc["serial_tag"])

    # Same loose-equality helper as the serial checks (strip everything but
    # A-Z0-9, uppercase) - model text varies in spacing/punctuation between
    # what WMI reports and what got typed into the imported report (e.g.
    # "OptiPlex 7040" vs "OPTIPLEX-7040"), and that's a difference worth
    # ignoring here, not flagging as a mismatch.
    pc_model_match = None
    if imported_pc and imported_pc["model_device"] and live_pc_model:
        pc_model_match = _normalize_serial(live_pc_model) == _normalize_serial(imported_pc["model_device"])

    monitor_match = None
    if imported_monitor and live_monitor_serials:
        target = _normalize_serial(imported_monitor["serial_tag"])
        monitor_match = any(_normalize_serial(s) == target for s in live_monitor_serials)

    monitor_model_match = None
    if imported_monitor and imported_monitor["model_device"] and live_monitor_models:
        target_model = _normalize_serial(imported_monitor["model_device"])
        monitor_model_match = any(_normalize_serial(m) == target_model for m in live_monitor_models)

    user_match = None
    if imported_user_row and (imported_user_row["user_id_norm"] or imported_user_row["user_id_raw"]) and live_users:
        target_id = (imported_user_row["user_id_norm"] or imported_user_row["user_id_raw"] or "").upper()
        user_match = any(u.upper() == target_id for u in live_users)

    return {
        "imported_pc_serial": imported_pc["serial_tag"] if imported_pc else "",
        "live_pc_serial": live_pc_serial,
        "pc_match": pc_match,
        "imported_pc_model": imported_pc["model_device"] if imported_pc else "",
        "live_pc_model": live_pc_model,
        "pc_model_match": pc_model_match,
        "pc_asset_ids": [imported_pc["id"]] if imported_pc else [],
        "imported_monitor_serial": imported_monitor["serial_tag"] if imported_monitor else "",
        "live_monitor_serials": live_monitor_serials,
        "monitor_match": monitor_match,
        "imported_monitor_model": imported_monitor["model_device"] if imported_monitor else "",
        "live_monitor_models": live_monitor_models,
        "monitor_model_match": monitor_model_match,
        "monitor_asset_ids": [imported_monitor["id"]] if imported_monitor else [],
        "imported_user": imported_user_row["full_name"] if imported_user_row else "",
        "imported_user_id": (imported_user_row["user_id_norm"] or imported_user_row["user_id_raw"]) if imported_user_row else "",
        "live_users": live_users,
        "user_match": user_match,
        # A mismatched user is corrected on every device at this IP, not just
        # one row - see the module docstring: a PC and its monitor share one
        # person's IP, so they should share the same recorded user too.
        "user_asset_ids": [r["id"] for r in imported_rows],
        # No MAC address is imported anywhere in the asset data, so this is
        # informational only (like hostname) - not something to MATCH/MISMATCH.
        "live_mac": _live_mac(live.get("hardware")),
        # Not in the reports either; saved per serial by _save_os().
        "live_os": _live_os_text(live),
    }


@bp.route("/")
def index():
    conn = get_connection()
    try:
        branches = get_branches_with_current_assets(conn)
    finally:
        conn.close()
    me = current_username()
    return render_template("network_check.html", active_page="network_check", branches=branches,
                           scan_identity=scan_identity(),
                           other_scans=[s for s in running_scans() if s["owner"] != me],
                           last_scan_id=_latest_own_scan_id())


@bp.route("/scan", methods=["POST"])
@require_permission("network_check")
def start_scan():
    body = request.get_json(silent=True) or {}
    mode = (body.get("mode") or "branch").strip()

    # Hardware (WMI system/disk/monitor/CPU/memory) is by far the slowest
    # part of a per-host scan - see HARDWARE_TIMEOUT_S in scanner.py - so
    # it's opt-out per scan rather than always-on, for branches where a
    # quick alive/hostname/session/uptime pass is all that's needed.
    include_hardware = bool(body.get("include_hardware", True))

    # "range" mode sweeps a free-typed IP range/CIDR independent of any one
    # branch - e.g. to catch devices that were never imported at all. `rows`
    # below is then pulled with no branch filter (every current asset,
    # across every branch) so a scanned IP that DOES belong to a known
    # asset still gets cross-checked/compared/Update-able same as branch
    # mode; an IP with no imported asset just shows live values with N/A
    # badges - effectively a plain scan, same as the standalone IP Scanner.
    if mode == "range":
        try:
            targets = parse_targets(body.get("targets", ""))
        except TargetParseError as exc:
            return jsonify({"error": str(exc)}), 400
        branch_no = ""
        branch_label = f"Custom IP range ({len(targets)} address{'es' if len(targets) != 1 else ''})"
    else:
        branch_no = (body.get("branch_no") or "").strip()
        if not branch_no:
            return jsonify({"error": "Select a branch first."}), 400
        targets = None
        branch_label = None

    conn = get_connection()
    try:
        rows = get_current_assets(conn, branch_no=branch_no or None)
        if branch_no:
            branch_row = get_branch(conn, branch_no)
            branch_label = branch_row["eng_name"] if branch_row else branch_no
    finally:
        conn.close()

    # Plain dicts (not sqlite3.Row) so an applied update can mutate a row
    # in place and have the next poll of this same scan reflect it, without
    # a full re-scan.
    snapshot: dict[str, list] = {}
    for row in rows:
        ip = (row["ip"] or "").strip()
        if ip:
            snapshot.setdefault(ip, []).append(dict(row))

    if targets is None:
        targets = sorted(snapshot.keys())
        if not targets:
            return jsonify({"error": "This branch has no current assets with an IP address recorded."}), 400

    owner = current_username()
    scan_id = uuid.uuid4().hex
    with _LOCK:
        _trim_scans()
        running = [st for st in _SCANS.values() if _running(st)]
        if any(st["owner"] == owner for st in running):
            return jsonify({"error": "You already have a scan running - stop it or wait for it to "
                                     "finish first."}), 409
        if len(running) >= MAX_RUNNING_SCANS:
            return jsonify({"error": f"{len(running)} scans are already running on the server - "
                                     "try again in a few minutes."}), 429
        # the worker holds its own reference: still there once the scan is forgotten
        state_ref = _SCANS[scan_id] = {
            "owner": owner,
            "started_at": dt.datetime.now(),
            "finished_at": None,
            "total": len(targets),
            "done": 0,
            "results": [],
            "order": targets,
            "snapshot": snapshot,
            "branch_no": branch_no,
            "branch_label": branch_label,
            "include_hardware": include_hardware,
            "stop_requested": False,
            "worker_done": False,
        }

    def should_stop() -> bool:
        with _LOCK:
            return state_ref["stop_requested"]

    def worker():
        def on_result(result: dict):
            _save_os(result)
            with _LOCK:
                state_ref["results"].append(result)
                state_ref["done"] += 1

        try:
            run_scan(
                targets,
                on_result,
                max_workers=DEFAULT_CONCURRENCY,
                include_hardware=include_hardware,
                should_stop=should_stop,
            )
        finally:
            with _LOCK:
                state_ref["worker_done"] = True
                state_ref["finished_at"] = dt.datetime.now()

    threading.Thread(target=worker, name=f"network-check-{scan_id[:8]}", daemon=True).start()
    return jsonify(
        {
            "scan_id": scan_id,
            "total": len(targets),
            "branch_label": branch_label,
            "include_hardware": include_hardware,
        }
    )


@bp.route("/scan/<scan_id>/stop", methods=["POST"])
@require_permission("network_check")
def stop_scan(scan_id: str):
    with _LOCK:
        state = _own_scan(scan_id)
        if state is None:
            return jsonify({"error": "Scan session not found."}), 404
        state["stop_requested"] = True
    return jsonify({"ok": True})


@bp.route("/scan/<scan_id>/apply", methods=["POST"])
@require_permission("network_check")
def apply_updates(scan_id: str):
    """Write one or more mismatched fields' live-scanned value into the
    database, e.g. after the user clicks "Update" on a single mismatched
    cell, or "Update All" for every mismatch currently shown. Every actual
    change is logged to network_check_log for an audit trail; a value that
    already matches the current DB row is skipped (no-op, not logged)."""
    with _LOCK:
        state = _own_scan(scan_id)
        if state is None:
            return jsonify({"error": "Scan session not found."}), 404
        snapshot = state["snapshot"]
        branch_no = state["branch_no"]

    body = request.get_json(silent=True)
    updates = body.get("updates") if isinstance(body, dict) else None
    if not isinstance(updates, list):
        updates = []

    applied = []
    conn = get_connection()
    try:
        for u in updates:
            if not isinstance(u, dict):
                continue   # a malformed item: skipped, not a 500 (2026-11-29)
            ip = str(u.get("ip") or "").strip()
            field = u.get("field")
            new_value = str(u.get("value") or "").strip().upper()
            asset_ids = u.get("asset_ids") if isinstance(u.get("asset_ids"), list) else []
            column = UPDATABLE_FIELDS.get(field) if isinstance(field, str) else None
            if not (ip and column and asset_ids and new_value):
                continue
            # Only the rows this scan matched to that IP (2026-11-29): any asset id used to be taken, so
            # "Network Check" alone could change any branch's assets - logged under this scan's branch.
            with _LOCK:
                scanned_ids = {r["id"] for r in snapshot.get(ip, [])}

            for asset_id in asset_ids:
                if asset_id not in scanned_ids:
                    continue
                row = conn.execute(f"SELECT {column} FROM asset_items WHERE id = ?", (asset_id,)).fetchone()
                if row is None or row[column] == new_value:
                    continue
                old_value = row[column]
                conn.execute(f"UPDATE asset_items SET {column} = ? WHERE id = ?", (new_value, asset_id))
                if column == "user_id_raw":
                    conn.execute("UPDATE asset_items SET user_id_norm = ? WHERE id = ?",
                                 (normalize_user_id(new_value)[1], asset_id))
                conn.execute(
                    "INSERT INTO logsdb.network_check_log "
                    "(applied_at, branch_no, ip, asset_id, field, old_value, new_value, applied_by) "
                    "VALUES (datetime('now'), ?, ?, ?, ?, ?, ?, ?)",
                    (branch_no, ip, asset_id, field, old_value, new_value, current_username()),
                )
                applied.append({"ip": ip, "field": field, "asset_id": asset_id, "new_value": new_value})

                with _LOCK:
                    for r in snapshot.get(ip, []):
                        if r["id"] == asset_id:
                            r[column] = new_value
                            if column == "user_id_raw":
                                r["user_id_norm"] = normalize_user_id(new_value)[1]
        conn.commit()
    finally:
        conn.close()

    return jsonify({"applied": applied})


def _augmented_results(state: dict) -> list[dict]:
    order = {ip: i for i, ip in enumerate(state["order"])}
    results = sorted(state["results"], key=lambda r: order.get(r["ip"], 0))
    augmented = []
    for r in results:
        imported_rows = state["snapshot"].get(r["ip"], [])
        augmented.append({**r, "compare": compare_result(r, imported_rows)})
    return augmented


@bp.route("/scan/<scan_id>")
def scan_status(scan_id: str):
    with _LOCK:
        state = _own_scan(scan_id)
        if state is None:
            return jsonify({"error": "Scan session not found."}), 404
        results = _augmented_results(state)
        return jsonify(
            {
                "total": state["total"],
                "done": state["done"],
                "finished": state["worker_done"],
                "stopped": state["stop_requested"],
                "branch_label": state["branch_label"],
                "include_hardware": state["include_hardware"],
                "results": results,
            }
        )


NETWORK_CHECK_COLUMNS = [
    ("IP", "ip"),
    ("Alive", lambda r: "Yes" if r["alive"] else "No"),
    ("Hostname", lambda r: r.get("hostname") or ""),
    ("MAC Address", lambda r: r["compare"]["live_mac"]),
    ("Operating System", lambda r: r["compare"]["live_os"]),
    ("PC Serial (Live)", lambda r: r["compare"]["live_pc_serial"]),
    ("PC Serial (Imported)", lambda r: r["compare"]["imported_pc_serial"]),
    ("PC Match", lambda r: match_text(r["compare"]["pc_match"])),
    ("PC Model (Live)", lambda r: r["compare"]["live_pc_model"]),
    ("PC Model (Imported)", lambda r: r["compare"]["imported_pc_model"]),
    ("PC Model Match", lambda r: match_text(r["compare"]["pc_model_match"])),
    ("Monitor Serial (Live)", lambda r: ", ".join(r["compare"]["live_monitor_serials"])),
    ("Monitor Serial (Imported)", lambda r: r["compare"]["imported_monitor_serial"]),
    ("Monitor Match", lambda r: match_text(r["compare"]["monitor_match"])),
    ("Monitor Model (Live)", lambda r: ", ".join(r["compare"]["live_monitor_models"])),
    ("Monitor Model (Imported)", lambda r: r["compare"]["imported_monitor_model"]),
    ("Monitor Model Match", lambda r: match_text(r["compare"]["monitor_model_match"])),
    ("Logged-on User (Live)", lambda r: ", ".join(r["compare"]["live_users"])),
    ("User (Imported)", lambda r: r["compare"]["imported_user"]),
    ("User Match", lambda r: match_text(r["compare"]["user_match"])),
]
NETWORK_CHECK_COLUMN_WIDTHS = [16, 8, 20, 18, 36, 22, 22, 12, 22, 22, 14, 22, 22, 12, 22, 22, 14, 22, 22, 12]


@bp.route("/scan/<scan_id>/export.xlsx")
def export_xlsx(scan_id: str):
    with _LOCK:
        state = _own_scan(scan_id)
        if state is None:
            return jsonify({"error": "Scan session not found."}), 404
        results = _augmented_results(state)
        branch_label = state["branch_label"]

    wb = build_workbook("Network Check", NETWORK_CHECK_COLUMNS, results, widths=NETWORK_CHECK_COLUMN_WIDTHS)
    safe_branch = safe_filename(branch_label, fallback="branch")
    return send_workbook(wb, dated_download_name(f"network_check_{safe_branch}", with_time=True))


NETWORK_CHECK_LOG_SQL = """
    SELECT ncl.*, b.eng_name AS branch_eng_name
    FROM logsdb.network_check_log ncl
    LEFT JOIN branches b ON b.branch_no = ncl.branch_no
    ORDER BY ncl.id DESC LIMIT 500
"""

NETWORK_CHECK_LOG_EXPORT_COLUMNS = [
    ("Applied At", "applied_at"),
    ("Branch", lambda r: r["branch_eng_name"] or r["branch_no"]),
    ("IP", "ip"),
    ("Asset ID", "asset_id"),
    ("Field", "field"),
    ("Old Value", "old_value"),
    ("New Value", "new_value"),
    ("By", lambda r: r["applied_by"] or ""),
]


@bp.route("/log")
def log():
    conn = get_connection()
    try:
        rows = conn.execute(NETWORK_CHECK_LOG_SQL).fetchall()
    finally:
        conn.close()
    return render_template("network_check_log.html", active_page="network_check", rows=rows)


@bp.route("/log/export")
def export_log():
    conn = get_connection()
    try:
        rows = conn.execute(NETWORK_CHECK_LOG_SQL).fetchall()
    finally:
        conn.close()
    wb = build_workbook("Network Check Log", NETWORK_CHECK_LOG_EXPORT_COLUMNS, rows)
    return send_workbook(wb, dated_download_name("network_check_log"))


# --- OS from AD (app/ad_os.py) ---------------------------------------------------


@bp.route("/ad-os")
def ad_os_page():
    conn = get_connection()
    try:
        coverage = os_coverage(conn)
        read_at = conn.execute("SELECT MAX(read_at) AS t FROM asset_os_ad").fetchone()["t"]
    finally:
        conn.close()
    return render_template("ad_os.html", active_page="network_check", coverage=coverage, read_at=read_at,
                           scan_identity=scan_identity(), no_os=asset_os.NO_OS,
                           active_jobs=jobs.ad_runner.active())


def _read_ad(domain: str, by_ip: bool, owner: str) -> dict:
    try:
        computers = ad_os.read_computers(domain)
    except ad_os.AdReadError as exc:
        return {"category": "error", "message": f"Could not read AD: {exc} Nothing was changed."}
    if not computers:
        # an account with no rights to see them looks like this - keep the last read
        return {"category": "error", "message": "AD answered with no computers. Nothing was changed."}
    conn = get_connection()
    try:
        pcs, hosts = ad_os.current_pcs(conn), ad_os.scanned_hosts(conn)
    finally:
        conn.close()
    found = ad_os.match(computers, hosts, pcs, by_ip)  # DNS may take minutes: no connection held
    return _save_found(found, len(computers), "AD", "Read OS from AD", domain or "own domain", owner)


def _save_found(found: dict, read: int, source: str, action: str, target: str, owner: str,
                note: str = "") -> dict:
    """The matches replace the last AD / AAL read (asset_os_ad); none = the last one is kept."""
    if not found:
        return {"category": "error", "message": f"Read {read} computers from {source}, but none could be matched "
                                                 f"to a PC. The last read was kept.{note}"}
    conn = get_connection()
    try:
        ad_os.save(conn, found)
        ways = [how for _c, how in found.values()]
        counts = ", ".join(f"{ways.count(k)} by {k}" for k in asset_os.AD_MATCH_LABELS)
        message = f"Read {read} computers from {source}, matched {len(found)} PCs ({counts}).{note}"
        log_activity(conn, "Network Check", action, owner, target=target, new_value=message)
        conn.commit()
    finally:
        conn.close()
    return {"category": "success", "message": message}


@bp.route("/ad-os/read", methods=["POST"])
@require_permission("network_check")
def read_ad():
    domain = request.form.get("domain", "").strip()
    by_ip = request.form.get("by_ip") == "1"
    owner = current_username()
    if any(j.owner == owner for j in jobs.ad_runner.active()):
        flash("You already have an AD read running.", "error")
        return redirect(url_for("network_check.ad_os_page"))
    label = f"OS from AD ({domain or 'own domain'}{', without IP' if not by_ip else ''})"
    job = jobs.ad_runner.submit(current_app._get_current_object(), "ad_os", label, owner,
                                lambda: _read_ad(domain, by_ip, owner),
                                background=current_app.config.get("AD_READ_BACKGROUND", True))
    return redirect(url_for("network_check.ad_job", job_id=job.id))


@bp.route("/ad-os/jobs/<int:job_id>")
@require_permission("network_check")
def ad_job(job_id):
    job = jobs.ad_runner.get(job_id)
    if job is None:
        flash("That AD read isn't kept any more (the app was restarted).", "info")
        return redirect(url_for("network_check.ad_os_page"))
    if job.owner != current_username():
        abort(404)
    aal = job.kind == "aal_os"
    if not job.done:
        return render_template(
            "import_job.html", active_page="network_check", job=job,
            running=next((j for j in jobs.ad_runner.active() if j.status == "running"), None),
            ahead=jobs.ad_runner.ahead_of(job), noun="scan",
            running_title="Reading the AAL database…" if aal else "Reading Active Directory…",
            waiting_title="Waiting to read AAL…" if aal else "Waiting to read AD…",
            back_name="Network Check > OS from AAL" if aal else "Network Check > OS from AD",
            status_url=url_for("network_check.ad_job_status", job_id=job.id),
            job_url=url_for("network_check.ad_job", job_id=job.id),
            why_one_at_a_time="AD and AAL reads run one at a time.")
    if job.status == "error":
        flash(f"Reading {'AAL' if aal else 'AD'} failed: {job.error}", "error")
    else:
        flash(job.outcome["message"], job.outcome["category"])
    return redirect(url_for("network_check.aal_os_page" if aal else "network_check.ad_os_page"))


@bp.route("/ad-os/jobs/<int:job_id>/status")
@require_permission("network_check")
def ad_job_status(job_id):
    job = jobs.ad_runner.get(job_id)
    if job is None or job.owner != current_username():
        return {"error": "not found"}, 404
    return {"status": job.status, "ahead": jobs.ad_runner.ahead_of(job)}


# --- OS from AAL (app/aal_dns.py) - the same matching from AD Audit Log's database ----------------------


@bp.route("/aal-os")
def aal_os_page():
    conn = get_connection()
    try:
        coverage = os_coverage(conn)
        read_at = conn.execute("SELECT MAX(read_at) AS t FROM asset_os_ad").fetchone()["t"]
    finally:
        conn.close()
    saved = get_setting(aal_dns.SETTING_KEY, "") or ""
    return render_template("aal_os.html", active_page="network_check", coverage=coverage, read_at=read_at,
                           saved_path=saved, db_path=aal_dns.resolve(saved), no_os=asset_os.NO_OS,
                           active_jobs=jobs.ad_runner.active())


@bp.route("/aal-os/path", methods=["POST"])
@require_permission("manage_settings")
def aal_os_path():
    try:
        path = aal_dns.normalize_path(request.form.get("aal_db_path", ""))
    except ValueError as exc:
        flash(str(exc), "error")
        return redirect(url_for("network_check.aal_os_page"))
    old = get_setting(aal_dns.SETTING_KEY, "") or ""
    if path != old:
        set_setting(aal_dns.SETTING_KEY, path)
        conn = get_connection()
        try:
            log_activity(conn, "Settings", "AAL database path", current_username(), target=aal_dns.SETTING_KEY,
                         old_value=old or "(this account's AAL)", new_value=path or "(this account's AAL)")
            conn.commit()
        finally:
            conn.close()
    target = aal_dns.resolve(path)
    if os.path.isfile(target):
        flash(f"AAL database: {target}", "success")
    else:
        flash(f"AAL database: {target} - there is no such file (yet): import will say so until AAL has "
              "written it there.", "info")
    return redirect(url_for("network_check.aal_os_page"))


def _read_aal(saved_path: str, by_ip: bool, owner: str, upload: tuple[str, bytes] | None = None) -> dict:
    """From AAL's database, or (upload = (file name, bytes)) from an Excel file AAL exported."""
    try:
        if upload:
            computers, info = aal_dns.read_workbook(io.BytesIO(upload[1]))
            info["path"] = upload[0]
        else:
            computers, info = aal_dns.read_computers(saved_path)
    except aal_dns.AalReadError as exc:
        return {"category": "error", "message": f"{exc} Nothing was changed."}
    if not computers:
        where = "That file has" if upload else "The AAL database has"
        return {"category": "error", "message": f"{where} no enabled AD computers with an OS - in AAL press "
                                                 "\"Re-read AD\" on its AD Computers page (then export again). "
                                                 "Nothing was changed."}
    note = f" AAL read AD at {info['ad_at'] or '?'}" + (f", DNS at {info['dns_at']}" if info["dns_at"] else "") + "."
    if info["stale"]:
        note += f" That is more than {aal_dns.STALE_HOURS} hours ago - re-read AD in AAL for newer data."
    if by_ip and not info["with_ip"]:
        note += " AAL has no IPs for them yet (its DNS lookup hasn't run) - only hostname / serial matches."
    conn = get_connection()
    try:
        pcs, hosts = ad_os.current_pcs(conn), ad_os.scanned_hosts(conn)
    finally:
        conn.close()
    found = ad_os.match(computers, hosts, pcs, by_ip, resolve=aal_dns.no_lookup)
    return _save_found(found, len(computers), "the AAL file" if upload else "AAL",
                       "Read OS from AAL file" if upload else "Read OS from AAL", info["path"], owner, note)


@bp.route("/aal-os/read", methods=["POST"])
@require_permission("network_check")
def read_aal():
    by_ip = request.form.get("by_ip") == "1"
    owner = current_username()
    if any(j.owner == owner for j in jobs.ad_runner.active()):
        flash("You already have an AD / AAL read running.", "error")
        return redirect(url_for("network_check.aal_os_page"))
    saved = get_setting(aal_dns.SETTING_KEY, "") or ""
    label = f"OS from AAL{'' if by_ip else ' (without IP)'}"
    job = jobs.ad_runner.submit(current_app._get_current_object(), "aal_os", label, owner,
                                lambda: _read_aal(saved, by_ip, owner),
                                background=current_app.config.get("AD_READ_BACKGROUND", True))
    return redirect(url_for("network_check.ad_job", job_id=job.id))



@bp.route("/aal-os/read-file", methods=["POST"])
@require_permission("network_check")
def read_aal_file():
    upload = request.files.get("file")
    name = (upload.filename or "") if upload else ""
    if not name or os.path.splitext(name)[1].lower() not in (".xlsx", ".xlsm"):
        flash("Choose the Excel file (.xlsx) AAL exported from its AD Computers page.", "error")
        return redirect(url_for("network_check.aal_os_page"))
    data = upload.read()
    by_ip = request.form.get("by_ip") == "1"
    owner = current_username()
    if any(j.owner == owner for j in jobs.ad_runner.active()):
        flash("You already have an AD / AAL read running.", "error")
        return redirect(url_for("network_check.aal_os_page"))
    label = f"OS from AAL file {safe_filename(name, fallback='file')}{'' if by_ip else ' (without IP)'}"
    job = jobs.ad_runner.submit(current_app._get_current_object(), "aal_os", label, owner,
                                lambda: _read_aal("", by_ip, owner, (os.path.basename(name), data)),
                                background=current_app.config.get("AD_READ_BACKGROUND", True))
    return redirect(url_for("network_check.ad_job", job_id=job.id))
