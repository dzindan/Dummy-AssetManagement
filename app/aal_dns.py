"""Operating systems from AD Audit Log's database (user, 2026-12-01: "thêm phần import DNS PC lấy từ app
AAL, rồi tự map theo IP") - the OS from AD step (app/ad_os.py) without asking AD or DNS from this PC.

AAL (alias AAL, the sibling app) already keeps every AD computer with its OS and the IP its DNS name
leads to (`ad_computers`: ip = A records from the AD-integrated zone, with when the PC registered them
(dns_ts), else asked from DNS). This reads that table and matches the computers to PCs with
`ad_os.match` - by scanned hostname, by IP (AAL's IP, no DNS lookup here), by serial - and saves them
like an AD read (`asset_os_ad`, replaced).

The file: Settings key `aal_db_path` = AAL's adaudit.db or its folder; empty = the AAL of the Windows
account this app runs as (its data folder from %LOCALAPPDATA%\\ADAuditLog\\location.json, else
%LOCALAPPDATA%\\ADAuditLog) - in server mode that is the server's. Same rules as SG's app/aal_source.py.

Read-only, never written: opened with SQLite's mode=ro (AAL keeps it in WAL mode and may be writing - a
reader doesn't block it). When it can't be opened that way (a WAL file without its -shm, a read-only
share), a temporary copy of the file (+ its -wal) is read and deleted.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import tempfile
from datetime import datetime, timedelta
from urllib.parse import quote

from .ad_os import clean_version
from .scanner import _clean_os_name

SETTING_KEY = "aal_db_path"
AAL_FOLDER = "ADAuditLog"
AAL_DB_NAME = "adaudit.db"
AAL_FMT = "%Y-%m-%d %H:%M:%S"
STALE_HOURS = 24          # AAL read AD longer ago than this: said with the result
MAX_PATH = 400
# Can't be opened read-only in place: a temporary copy is read - not of a huge file (AAL keeps its event
# logs in the same database).
MAX_COPY = 1024 * 1024 * 1024


class AalReadError(Exception):
    pass


def default_db_path() -> str:
    """This Windows account's AAL database (AAL's paths.data_dir: location.json, else its home folder)."""
    home = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser(r"~\AppData\Local"), AAL_FOLDER)
    folder = home
    try:
        with open(os.path.join(home, "location.json"), encoding="utf-8") as f:
            moved = json.load(f).get("data_dir")
        if isinstance(moved, str) and moved.strip():
            folder = moved.strip()
    except (OSError, ValueError, AttributeError):
        pass
    return os.path.join(folder, AAL_DB_NAME)


def normalize_path(raw: str) -> str:
    """The saved value: '' (this account's AAL) or a full path to adaudit.db / its folder. Raises ValueError."""
    path = (raw or "").strip().strip('"').rstrip("\\/")
    if not path:
        return ""
    if len(path) > MAX_PATH or any(c in path for c in '<>|?*\0\r\n'):
        raise ValueError("That isn't a file path - e.g. D:\\AALData\\adaudit.db (or leave it empty).")
    if not re.match(r"^([A-Za-z]:[\\/]|\\\\[^\\/]+[\\/][^\\/]+|%[A-Za-z_][A-Za-z0-9_]*%)", path):
        raise ValueError("Use a full path - D:\\AALData\\adaudit.db, \\\\PC\\share\\adaudit.db or "
                         "%LOCALAPPDATA%\\ADAuditLog (or leave it empty for this account's AAL).")
    return path


def resolve(saved: str) -> str:
    """The file to open: the saved path with %VARS% expanded (a folder -> its adaudit.db), else this
    account's AAL."""
    if not saved:
        return default_db_path()
    path = os.path.expandvars(saved)
    if os.path.isdir(path) or not path.lower().endswith(".db"):
        path = os.path.join(path, AAL_DB_NAME)
    return path


def _uri(path: str) -> str:
    return "file:" + quote(os.path.abspath(path).replace("\\", "/"), safe="/:") + "?mode=ro"


def _open(path: str) -> tuple[sqlite3.Connection, str]:
    """-> (read-only connection, temp folder to delete or '')."""
    conn = None
    try:
        conn = sqlite3.connect(_uri(path), uri=True, timeout=10)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return conn, ""
    except sqlite3.Error:
        if conn is not None:
            conn.close()
    conn = None
    size = os.path.getsize(path) + (os.path.getsize(path + "-wal") if os.path.isfile(path + "-wal") else 0)
    if size > MAX_COPY:
        raise AalReadError(f"Can't open {path} read-only (a read-only share?) and it is too big to copy "
                           f"({size // (1024 * 1024)} MB) - use an Excel file exported from AAL instead.")
    tmp = tempfile.mkdtemp(prefix="am_aal_")
    try:
        shutil.copy2(path, os.path.join(tmp, AAL_DB_NAME))
        if os.path.isfile(path + "-wal"):
            shutil.copy2(path + "-wal", os.path.join(tmp, AAL_DB_NAME + "-wal"))
        conn = sqlite3.connect(os.path.join(tmp, AAL_DB_NAME), timeout=10)
        conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchall()
        return conn, tmp
    except BaseException:
        if conn is not None:
            conn.close()
        shutil.rmtree(tmp, ignore_errors=True)
        raise


def _meta(conn, key: str) -> str:
    try:
        row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    except sqlite3.Error:
        return ""
    return row[0] if row else ""


def _stale(read_at: str, now: datetime) -> bool:
    try:
        return now - datetime.strptime(read_at[:19], AAL_FMT) > timedelta(hours=STALE_HOURS)
    except ValueError:
        return False


def read_computers(saved_path: str = "", now: datetime | None = None) -> tuple[list[dict], dict]:
    """AAL's enabled, not deleted computers with an OS, in ad_os.parse_computers' shape (+ dns_ts), and
    info: path, AAL's AD read time (ad_at), DNS lookup time (dns_at), stale, with_ip. Raises AalReadError."""
    path = resolve(saved_path)
    if not os.path.isfile(path):
        raise AalReadError(f"No AAL database at {path} - open AAL on this computer once, or set the path "
                           "of AAL's adaudit.db here.")
    try:
        conn, tmp = _open(path)
    except (OSError, sqlite3.Error) as e:
        raise AalReadError(f"Could not read the AAL database {path}: {e}") from None
    try:
        tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if "ad_computers" not in tables:
            raise AalReadError(f"{path} isn't an AAL database with AD computers (no ad_computers table).")
        cols = {r[1] for r in conn.execute("PRAGMA table_info(ad_computers)")}
        dns_ts = "dns_ts" if "dns_ts" in cols else "''"
        rows = conn.execute(
            f"SELECT name, dns_host_name, description, os, os_version, last_logon, ip, {dns_ts} FROM ad_computers "
            "WHERE deleted_at = '' AND enabled = 1 AND os != '' ORDER BY name").fetchall()
        info = {"path": path, "ad_at": _meta(conn, "users_last_at"), "dns_at": _meta(conn, "computers_dns_at")}
    except sqlite3.Error as e:
        raise AalReadError(f"Could not read the AAL database {path}: {e}") from None
    finally:
        conn.close()
        if tmp:
            shutil.rmtree(tmp, ignore_errors=True)
    computers = []
    for name, dns, desc, os_name, version, logon, ip, ts in rows:
        os_name = _clean_os_name(os_name or "")
        if not name or not os_name:
            continue
        computers.append({"name": name, "dns": dns or "", "description": desc or "", "serial": "",
                          "os": os_name, "version": clean_version(version or ""), "uac": "",
                          "logon": (logon or "")[:19], "ip": ip or "", "dns_ts": (ts or "")[:19]})
    info["stale"] = bool(info["ad_at"]) and _stale(info["ad_at"], now or datetime.now())
    info["with_ip"] = sum(1 for c in computers if c["ip"])
    return computers, info


# --- the same from an Excel file AAL exported (AD Computers > Export to Excel, user 2026-12-01) ------------
# Its sheet "AD Computers" (AAL's export.COMPUTER_COLUMNS) is found by its header names, so a file re-saved
# in Excel or with columns moved still reads. Its "Filter" sheet says when AAL read AD.
SHEET = "AD Computers"
_NEED = {"name": "Name", "os": "Operating system"}
_OPTIONAL = {"dns": "DNS name", "ip": "IP (DNS)", "version": "OS version", "status": "Status",
             "logon": "Last logon", "description": "Description"}
_SKIP_STATUS = {"disabled", "deleted from ad"}
MAX_ROWS = 200_000


def _text(value) -> str:
    if isinstance(value, float) and value.is_integer():
        value = int(value)   # a name like 12345 that Excel stored as a number: not "12345.0"
    return "" if value is None else str(value).strip()


def _when(value) -> str:
    """A date cell (or text as AAL / Excel writes it) -> 'YYYY-MM-DD HH:MM:SS', '' when none."""
    if isinstance(value, datetime):
        return value.strftime(AAL_FMT)
    text = _text(value)
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%d/%m/%Y %H:%M:%S", "%d/%m/%Y %H:%M", "%d/%m/%Y",
                "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).strftime(AAL_FMT)
        except ValueError:
            continue
    return ""


def read_workbook(source, now: datetime | None = None) -> tuple[list[dict], dict]:
    """An AAL AD Computers export (path or binary file) -> (computers, info) like read_computers.
    Raises AalReadError."""
    import openpyxl

    try:
        wb = openpyxl.load_workbook(source, read_only=True, data_only=True)
    except Exception as e:  # noqa: BLE001 - not a workbook / encrypted / too large: said, not a 500
        raise AalReadError(f"Could not open that file as an Excel workbook: {e}") from None
    try:
        sheets = [wb[SHEET]] if SHEET in wb.sheetnames else list(wb.worksheets)
        cols, rows = None, None
        for ws in sheets:
            if hasattr(ws, "reset_dimensions"):
                ws.reset_dimensions()   # a file saved by another tool may state a wrong size: read it all
            rows = ws.iter_rows(values_only=True)
            header = next(rows, None) or ()
            names = {_text(h).lower(): i for i, h in enumerate(header) if _text(h)}
            if all(label.lower() in names for label in _NEED.values()):
                cols = {k: names.get(label.lower()) for k, label in {**_NEED, **_OPTIONAL}.items()}
                break
        if cols is None:
            raise AalReadError("That isn't an AD Computers export from AAL - no sheet with the columns "
                               "\"Name\" and \"Operating system\" (AAL: AD Computers > Export to Excel).")

        def get(row, key):
            i = cols[key]
            return row[i] if i is not None and i < len(row) else None

        computers = []
        for n, row in enumerate(rows):
            if n >= MAX_ROWS:
                raise AalReadError(f"More than {MAX_ROWS} rows - is it the right file?")
            name, os_name = _text(get(row, "name")), _clean_os_name(_text(get(row, "os")))
            if not name or not os_name or _text(get(row, "status")).lower() in _SKIP_STATUS:
                continue
            computers.append({"name": name, "dns": _text(get(row, "dns")), "serial": "",
                              "description": _text(get(row, "description")), "os": os_name,
                              "version": clean_version(_text(get(row, "version"))), "uac": "",
                              "logon": _when(get(row, "logon")), "ip": _text(get(row, "ip")), "dns_ts": ""})
        info = {"path": "", "ad_at": "", "dns_at": ""}
        if "Filter" in wb.sheetnames:
            info_ws = wb["Filter"]
            if hasattr(info_ws, "reset_dimensions"):
                info_ws.reset_dimensions()
            for row in info_ws.iter_rows(values_only=True):
                label, value = _text(row[0] if row else ""), row[1] if len(row) > 1 else None
                if label == "AD data from":
                    info["ad_at"] = _when(value) or _text(value)[:19]
                elif label == "IP":
                    found = re.search(r"looked up at (\d{4}-\d\d-\d\d[ \d:]*)", _text(value))
                    info["dns_at"] = found.group(1).strip() if found else ""
    finally:
        wb.close()
    info["stale"] = bool(info["ad_at"]) and _stale(info["ad_at"], now or datetime.now())
    info["with_ip"] = sum(1 for c in computers if c["ip"])
    return computers, info


def no_lookup(_name: str) -> set[str]:
    """ad_os.match's resolver for AAL rows: the IP is AAL's (DNS zone / lookup) - none asked here."""
    return set()
