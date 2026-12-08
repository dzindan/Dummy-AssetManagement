from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from . import listing
from .. import asset_os, assetexplorer
from ..auth import current_username, require_permission, safe_next
from ..db import (apply_hand_fix, delete_asset_rows, delete_summary, get_connection, log_activity,
                  prune_stale_unmapped, sync_cctv_asset_link)
from ..importer import branch_for_edited_dept
from ..sorting import current_sort
from ..exports import ASSET_ROW_COLUMNS, build_asset_rows_workbook, build_duplicates_workbook, dated_download_name, send_workbook
from ..queries import (
    ASSET_SORTS,
    NO_DEVICE,
    NO_STATUS,
    UNRESOLVED_BRANCH_FILTER,
    department_options,
    derived_cells,
    find_current_duplicate_serials,
    get_branches_with_current_assets,
    get_current_assets,
    has_unresolved_current_assets,
    inline_edit_suggestions,
    search_assets,
)
from ..text_utils import normalize_handover_date, normalize_user_id, usage_duration_years

bp = Blueprint("asset_edit", __name__, url_prefix="/assets")

# Free-text fields a user can correct by hand (e.g. to resolve a duplicate
# serial flagged by the cleaning report). branch_no/batch_id/asset_key are
# deliberately not editable here - they're derived by the importer, not
# something to hand-edit.
EDITABLE_FIELDS = [
    "device_name",
    "model_device",
    "serial_tag",
    "status",
    "remark",
    "position",
    "branch_dept",
    "full_name",
    "user_id_raw",
    "handover_date",
    "ip",
]

# Every editable field is uppercased except handover_date, which is a date,
# not free text - matches the all-caps convention used everywhere else data
# ends up on a printed form or a report (see lookup.py's UPPERCASE_FIELDS).
UPPERCASE_FIELDS = set(EDITABLE_FIELDS) - {"handover_date"}


def _filters_from_args() -> dict:
    return {
        "branch_no": [v for v in request.args.getlist("branch_no") if v],
        "device_name": [v for v in request.args.getlist("device_name") if v],
        "model_device": [v for v in request.args.getlist("model_device") if v],
        "status": [v for v in request.args.getlist("status") if v],
        "period": [v for v in request.args.getlist("period") if v],
        "os": [v for v in request.args.getlist("os") if v],
        "department": [v for v in request.args.getlist("department") if v],
        "q": request.args.get("q", "").strip(),
        # Branches / Head Office, from a Dashboard link (any other value is ignored)
        "scope": request.args.get("scope", "") if request.args.get("scope") in SCOPE_LABELS else "",
    }


SCOPE_LABELS = {"branch": "Branches", "ho": "Head Office"}


def _has_blank(conn, column: str) -> bool:
    return conn.execute(f"SELECT 1 FROM asset_items WHERE TRIM(COALESCE({column}, '')) = '' LIMIT 1").fetchone() is not None


@bp.route("/")
def index():
    filters = _filters_from_args()
    per_page = listing.parse_per_page()
    page = listing.parse_page()
    sort = current_sort(ASSET_SORTS)

    conn = get_connection()
    try:
        as_of, as_of_options = listing.as_of_month(conn)
        rows, total = search_assets(conn, filters, page=page, per_page=per_page, sort=sort, as_of=as_of)
        total_pages = (total + per_page - 1) // per_page if total else 1
        if page > total_pages:
            # Stale page number (filters changed, or rows were deleted out
            # from under it) - fall back to the last real page instead of
            # rendering an empty table.
            page = total_pages
            rows, total = search_assets(conn, filters, page=page, per_page=per_page, sort=sort, as_of=as_of)
        branches = get_branches_with_current_assets(conn, as_of=as_of)
        show_unresolved_option = has_unresolved_current_assets(conn, as_of=as_of)
        device_names = [
            r["device_name"]
            for r in conn.execute(
                "SELECT DISTINCT device_name FROM asset_items WHERE device_name != '' ORDER BY device_name"
            ).fetchall()
        ]
        if _has_blank(conn, "device_name"):  # rows with no device name, as the Dashboard shows them
            device_names.append(NO_DEVICE)
        model_options = [
            r["model_device"]
            for r in conn.execute(
                "SELECT DISTINCT model_device FROM asset_items WHERE model_device != '' ORDER BY model_device"
            ).fetchall()
        ]
        # Union of the standard status list and whatever status values are
        # actually in use right now, so the filter covers legacy/non-standard
        # values too instead of hiding them the moment a standard list exists.
        current_statuses = {  # as the filter compares them: trimmed, upper-cased
            r["status"].strip().upper()
            for r in conn.execute(
                "SELECT DISTINCT status FROM asset_items WHERE TRIM(status) != ''"
            ).fetchall()
        }
        standard_statuses = {
            r["name"].strip().upper() for r in conn.execute("SELECT name FROM status_standard_names").fetchall()
        }
        status_options = sorted(s for s in current_statuses | standard_statuses if s)
        if _has_blank(conn, "status"):
            status_options.append(NO_STATUS)
        period_options = [p for p in as_of_options if not as_of or p <= as_of]
        selected_branch = listing.selected_branch(conn, filters)
        suggestions = inline_edit_suggestions(conn)
        os_options = asset_os.os_options(conn)
        departments = department_options(conn)
    finally:
        conn.close()

    return render_template(
        "asset_management.html",
        suggestions=suggestions,
        active_page="assets",
        rows=rows,
        total=total,
        filters=filters,
        branches=branches,
        show_unresolved_option=show_unresolved_option,
        unresolved_value=UNRESOLVED_BRANCH_FILTER,
        device_names=device_names,
        model_options=model_options,
        status_options=status_options,
        period_options=period_options,
        os_options=os_options,
        departments=departments,
        as_of=as_of,
        as_of_options=as_of_options,
        selected_branch=selected_branch,
        page=page,
        per_page=per_page,
        per_page_options=listing.PER_PAGE_OPTIONS,
        total_pages=total_pages,
        pagination_qs=listing.pagination_qs(),
        sort=sort,
        scope_label=SCOPE_LABELS.get(filters["scope"], ""),
        scope_off_url=url_for("asset_edit.index", **{k: request.args.getlist(k) for k in request.args
                                                    if k not in ("scope", "page")}),
    )


@bp.route("/export")
def export():
    """Exports exactly what's currently on screen - same `filters` the page
    itself builds from request.args, so a filtered view exports filtered,
    matching branch_detail.export()'s existing "export what you're looking
    at" pattern rather than always dumping every asset."""
    filters = _filters_from_args()
    conn = get_connection()
    try:
        as_of, _ = listing.as_of_month(conn)
        rows, _total = search_assets(conn, filters, sort=current_sort(ASSET_SORTS), as_of=as_of)
    finally:
        conn.close()

    columns = (
        [("Branch", lambda r: r["branch_eng_name"] or r["branch_dept"])]
        + list(ASSET_ROW_COLUMNS)
        + [("User Branch Code", lambda r: r["user_branch_no"] or ""),
           ("Department", lambda r: r["user_department"] or ""),
           ("OS", asset_os.os_text),
           ("OS Source", lambda r: r["os_source"] or ""),
           ("OS Seen At", lambda r: r["os_seen_at"] or ""),
           ("Period", lambda r: r["period"])]
    )
    wb = build_asset_rows_workbook(rows, sheet_title=f"Assets as of {as_of}" if as_of else "Manage Assets",
                                   columns=columns)
    return send_workbook(wb, dated_download_name(f"manage_assets_as_of_{as_of}" if as_of else "manage_assets"))


@bp.route("/export-assetexplorer")
def export_assetexplorer():
    """Same rows as export() (filters + As of month), for ManageEngine
    AssetExplorer's import: one .xlsx with a sheet per AE asset group, laid
    out like the user's AE template - see app/assetexplorer.py."""
    filters = _filters_from_args()
    conn = get_connection()
    try:
        as_of, _ = listing.as_of_month(conn)
        rows, _total = search_assets(conn, filters, sort=current_sort(ASSET_SORTS), as_of=as_of)
        names = assetexplorer.asset_names(get_current_assets(conn, as_of=as_of))
    finally:
        conn.close()
    name = dated_download_name(f"assetexplorer_import_as_of_{as_of}" if as_of else "assetexplorer_import")
    return send_workbook(assetexplorer.build_workbook(rows, names), name)


@bp.route("/duplicates")
def duplicates():
    """On-demand, system-wide duplicate-serial check across every branch's
    current assets - broader than the automatic check shown right after an
    import, which only looks within that one file's own rows."""
    conn = get_connection()
    try:
        dupes = find_current_duplicate_serials(conn)
    finally:
        conn.close()
    return render_template("duplicate_check.html", active_page="assets", dupes=dupes)


@bp.route("/duplicates/export")
def export_duplicates():
    conn = get_connection()
    try:
        dupes = find_current_duplicate_serials(conn)
    finally:
        conn.close()
    if not dupes:
        flash("No duplicate serials found among current assets.", "error")
        return redirect(url_for("asset_edit.duplicates"))
    return send_workbook(build_duplicates_workbook(dupes), dated_download_name("duplicate_assets"))


@bp.route("/bulk-delete", methods=["POST"])
@require_permission("edit_assets")
def bulk_delete():
    ids = [int(x) for x in request.form.getlist("asset_ids") if x.isdigit()]
    if not ids:
        flash("No assets selected.", "error")
    else:
        conn = get_connection()
        try:
            # Manage Assets sends all_months=1; Duplicate Check and the
            # Cleaning Report don't (their rows share a serial on purpose).
            all_months = request.form.get("all_months") == "1"
            counts = delete_asset_rows(conn, "asset_items", ids, all_months=all_months,
                                       performed_by=current_username())
            prune_stale_unmapped(conn)
            conn.commit()
            flash(delete_summary(counts, len(ids)) if all_months
                  else f"Deleted {len(ids)} asset(s)" + (f" and {counts['cctv_items']} matching row(s) in Manage CCTV."
                                                         if counts["cctv_items"] else "."), "success")
        finally:
            conn.close()
    next_url = safe_next(request.form.get("next", ""), url_for("dashboard.index"))
    return redirect(next_url)


@bp.route("/<int:asset_id>/delete", methods=["POST"])
@require_permission("edit_assets")
def delete(asset_id):
    conn = get_connection()
    try:
        row = conn.execute(
            "SELECT id, device_name, serial_tag FROM asset_items WHERE id = ?", (asset_id,)
        ).fetchone()
        if not row:
            flash("Asset not found.", "error")
        else:
            all_months = request.form.get("all_months") == "1"
            counts = delete_asset_rows(conn, "asset_items", [asset_id], all_months=all_months,
                                       performed_by=current_username())
            prune_stale_unmapped(conn)
            conn.commit()
            flash(f"Asset #{asset_id}: " + delete_summary(counts, 1) if all_months
                  else f"Asset #{asset_id} deleted" + (" (and its row in Manage CCTV)." if counts["cctv_items"] else "."),
                  "success")
    finally:
        conn.close()
    next_url = safe_next(request.form.get("next", ""), url_for("dashboard.index"))
    return redirect(next_url)


def _normalize_field(field_name: str, value: str) -> str:
    value = (value or "").strip()
    if field_name == "handover_date":
        return normalize_handover_date(value)
    return value.upper() if field_name in UPPERCASE_FIELDS else value


def _apply_edit(conn, asset, values: dict, performed_by: str) -> list[tuple[str, str]]:
    """Save `values` (every EDITABLE_FIELDS key) onto `asset` (the row as it
    was) - shared by the Edit page and the inline cell save, so both log,
    move branch, sync the CCTV side and apply hand fixes the same way.
    Returns (message, category) pairs for the caller to show. Doesn't commit."""
    asset_id = asset["id"]
    messages = []
    set_clause = ", ".join(f"{f} = ?" for f in EDITABLE_FIELDS)
    conn.execute(f"UPDATE asset_items SET {set_clause} WHERE id = ?", [*(values[f] for f in EDITABLE_FIELDS), asset_id])
    if values["user_id_raw"] != (asset["user_id_raw"] or ""):
        # what Lookup, User History and the Department go by
        conn.execute("UPDATE asset_items SET user_id_norm = ? WHERE id = ?",
                     (normalize_user_id(values["user_id_raw"])[1], asset_id))
    changed = {}
    for field_name in EDITABLE_FIELDS:
        old_value, new_value = asset[field_name] or "", values[field_name]
        if old_value != new_value:
            changed[field_name] = new_value
            log_activity(
                conn, "asset", "Edited asset", performed_by=performed_by,
                target=f"Asset #{asset_id}", field=field_name, old_value=old_value, new_value=new_value,
            )
    # Branch/Dept edited -> move the row to the branch that text
    # resolves to, so the Dashboard/Branch Detail follow the edit.
    new_branch_no, matched, branch_warning = branch_for_edited_dept(
        conn, asset["branch_no"], asset["branch_dept"] or "", values["branch_dept"]
    )
    if new_branch_no != (asset["branch_no"] or ""):
        conn.execute("UPDATE asset_items SET branch_no = ? WHERE id = ?", (new_branch_no, asset_id))
        changed["branch_no"] = new_branch_no
        log_activity(
            conn, "asset", "Edited asset", performed_by=performed_by, target=f"Asset #{asset_id}",
            field="branch_no", old_value=asset["branch_no"] or "", new_value=new_branch_no,
        )
        messages.append((f"Moved to branch {new_branch_no} {matched}.", "success"))
    if branch_warning:
        messages.append((branch_warning, "error"))
    sync_cctv_asset_link(conn, "asset_items", asset_id, changed, performed_by=performed_by)
    fixed = apply_hand_fix(conn, "asset_items", asset_id, asset, changed, performed_by=performed_by)
    if fixed:
        messages.append((f"Same fix applied to this asset's {fixed} other row(s) (other months / CCTV) and "
                         "remembered for future imports.", "success"))
    prune_stale_unmapped(conn)
    return messages


@bp.route("/<int:asset_id>/cell", methods=["POST"])
@require_permission("edit_assets")
def edit_cell(asset_id):
    """Inline (Excel-style) edit of one cell in Manage Assets - JSON in
    {"field", "value"}, JSON out with the saved value and what to redraw.
    Same rules as the Edit page (_apply_edit); only that one field changes."""
    data = request.get_json(silent=True) or {}
    field_name = data.get("field", "")
    if field_name not in EDITABLE_FIELDS:
        return jsonify({"ok": False, "error": f"{field_name or 'That column'} can't be edited here."}), 400
    conn = get_connection()
    try:
        asset = conn.execute("SELECT * FROM asset_items WHERE id = ?", (asset_id,)).fetchone()
        if not asset:
            return jsonify({"ok": False, "error": "Asset not found - it may have been deleted."}), 404
        values = {f: asset[f] or "" for f in EDITABLE_FIELDS}
        values[field_name] = _normalize_field(field_name, str(data.get("value", "")))
        messages = _apply_edit(conn, asset, values, current_username())
        conn.commit()
        row = conn.execute(
            "SELECT ai.*, b.eng_name AS branch_eng_name FROM asset_items ai "
            "LEFT JOIN branches b ON b.branch_no = ai.branch_no WHERE ai.id = ?", (asset_id,)
        ).fetchone()
        derived = derived_cells(conn, asset_id)
    finally:
        conn.close()
    return jsonify({
        "ok": True,
        "user_department": derived["user_department"] or "",
        "os": asset_os.os_text(derived),
        "value": row[field_name] or "",
        "branch_label": row["branch_eng_name"] or row["branch_dept"] or "",
        "usage_duration": usage_duration_years(row["handover_date"]),
        "messages": [{"text": t, "category": c} for t, c in messages],
    })


@bp.route("/<int:asset_id>/edit", methods=["GET", "POST"])
@require_permission("edit_assets")
def edit(asset_id):
    conn = get_connection()
    try:
        if request.method == "POST":
            asset = conn.execute("SELECT * FROM asset_items WHERE id = ?", (asset_id,)).fetchone()
            if not asset:
                flash("Asset not found.", "error")
                return redirect(url_for("dashboard.index"))

            values = {}
            for field_name in EDITABLE_FIELDS:
                values[field_name] = _normalize_field(field_name, request.form.get(field_name, ""))
            for message, category in _apply_edit(conn, asset, values, current_username()):
                flash(message, category)
            conn.commit()
            flash(f"Asset #{asset_id} updated.", "success")
            next_url = safe_next(request.form.get("next", ""), url_for("dashboard.index"))
            return redirect(next_url)

        asset = conn.execute("SELECT * FROM asset_items WHERE id = ?", (asset_id,)).fetchone()
        if not asset:
            flash("Asset not found.", "error")
            return redirect(url_for("dashboard.index"))
        batch = conn.execute(
            "SELECT * FROM import_batches WHERE id = ?", (asset["batch_id"],)
        ).fetchone()
        standard_names, standard_statuses = listing.standard_lists(conn)
    finally:
        conn.close()

    next_url = request.args.get("next", "")
    return render_template(
        "asset_edit.html",
        active_page="assets",
        asset=asset,
        batch=batch,
        standard_names=standard_names,
        standard_statuses=standard_statuses,
        next_url=next_url,
    )
