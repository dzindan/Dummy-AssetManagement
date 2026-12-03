# -*- coding: utf-8 -*-
"""OS from AAL (user, 2026-12-01): AD computers + their DNS IPs read from AD Audit Log's database
(read-only), matched to PCs like an AD read - by IP without asking DNS."""
import datetime as dt
import hashlib
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from unittest import mock

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import aal_dns, ad_os, create_app, jobs  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection, get_setting  # noqa: E402
from app.importer import import_asset_report  # noqa: E402
from app.queries import search_assets  # noqa: E402

NOW = dt.datetime.now()


def ago(days: float) -> str:
    return (NOW - dt.timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")


def make_aal(path: str, computers: list[dict], meta: dict | None = None, wal: bool = True) -> None:
    """A small adaudit.db: AAL's ad_computers columns this module reads, and its meta table."""
    conn = sqlite3.connect(path)
    if wal:
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("CREATE TABLE ad_computers (sid TEXT PRIMARY KEY, sam TEXT NOT NULL, name TEXT NOT NULL DEFAULT '', "
                 "dns_host_name TEXT NOT NULL DEFAULT '', dn TEXT NOT NULL DEFAULT '', "
                 "description TEXT NOT NULL DEFAULT '', os TEXT NOT NULL DEFAULT '', "
                 "os_version TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1, "
                 "is_dc INTEGER NOT NULL DEFAULT 0, last_logon TEXT NOT NULL DEFAULT '', "
                 "ip TEXT NOT NULL DEFAULT '', ip_at TEXT NOT NULL DEFAULT '', dns_ts TEXT NOT NULL DEFAULT '', "
                 "first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, deleted_at TEXT NOT NULL DEFAULT '')")
    conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    for i, c in enumerate(computers):
        row = {"sid": f"S-{i}", "sam": c["name"] + "$", "dns_host_name": c["name"].lower() + ".corp.local",
               "os": "Windows 11 Enterprise", "os_version": "10.0 (22631)", "last_logon": ago(2),
               "first_seen": ago(100), "last_seen": ago(0), **c}
        conn.execute(f"INSERT INTO ad_computers ({', '.join(row)}) VALUES ({', '.join('?' * len(row))})",
                     list(row.values()))
    for k, v in ({"users_last_at": ago(0.1), "computers_dns_at": ago(0.1)} if meta is None else meta).items():
        conn.execute("INSERT INTO meta VALUES (?, ?)", (k, v))
    conn.commit()
    conn.close()


def digest(path: str) -> str:
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="am_aal_read_")
        self.db = os.path.join(self.dir, "adaudit.db")

    def test_reads_enabled_live_computers_with_an_os(self):
        make_aal(self.db, [
            {"name": "PC1", "ip": "10.0.0.1", "dns_ts": ago(1), "os": "Microsoft Windows 10 Pro",
             "os_version": "10.0 (19045)", "description": "Counter 3"},
            {"name": "PC2", "enabled": 0}, {"name": "PC3", "deleted_at": ago(3)}, {"name": "PC4", "os": ""},
            {"name": "PC5", "ip": "10.0.0.5, 10.0.0.6"}])
        computers, info = aal_dns.read_computers(self.db)
        self.assertEqual([c["name"] for c in computers], ["PC1", "PC5"])
        c = computers[0]
        self.assertEqual((c["os"], c["version"], c["ip"], c["description"], c["serial"]),
                         ("Windows 10 Pro", "10.0.19045", "10.0.0.1", "Counter 3", ""))
        self.assertEqual((c["dns"], c["dns_ts"][:10]), ("pc1.corp.local", ago(1)[:10]))
        self.assertEqual((info["path"], info["with_ip"], info["stale"]), (self.db, 2, False))

    def test_folder_path_stale_and_errors(self):
        make_aal(self.db, [{"name": "PC1"}], meta={"users_last_at": ago(3)})
        computers, info = aal_dns.read_computers(self.dir)   # the folder -> its adaudit.db
        self.assertEqual((len(computers), info["path"], info["stale"], info["dns_at"]), (1, self.db, True, ""))
        self.assertRaisesRegex(aal_dns.AalReadError, "No AAL database at",
                               aal_dns.read_computers, os.path.join(self.dir, "nothing.db"))
        other = os.path.join(self.dir, "other.db")
        sqlite3.connect(other).execute("CREATE TABLE x (a)").connection.close()
        self.assertRaisesRegex(aal_dns.AalReadError, "isn't an AAL database", aal_dns.read_computers, other)
        with open(os.path.join(self.dir, "junk.db"), "wb") as f:
            f.write(b"not a database at all" * 100)
        self.assertRaisesRegex(aal_dns.AalReadError, "Could not read",
                               aal_dns.read_computers, os.path.join(self.dir, "junk.db"))

    def test_never_writes_the_file(self):
        make_aal(self.db, [{"name": "PC1", "ip": "10.0.0.1"}], wal=False)
        before = digest(self.db)
        os.chmod(self.db, 0o444)   # a read-only file (a read-only share) still reads
        try:
            self.assertEqual(len(aal_dns.read_computers(self.db)[0]), 1)
        finally:
            os.chmod(self.db, 0o666)
        self.assertEqual(digest(self.db), before)
        self.assertEqual(sorted(os.listdir(self.dir)), ["adaudit.db"])   # no -wal / -shm left behind

    def test_copy_when_read_only_open_fails_but_not_a_huge_file(self):
        make_aal(self.db, [{"name": "PC1", "ip": "10.0.0.1"}])
        bad_uri = "file:" + self.dir.replace("\\", "/") + "/no/such/x.db?mode=ro"
        with mock.patch.object(aal_dns, "_uri", return_value=bad_uri):
            self.assertEqual(len(aal_dns.read_computers(self.db)[0]), 1)       # read from a temporary copy
            with mock.patch.object(aal_dns, "MAX_COPY", 100):
                self.assertRaisesRegex(aal_dns.AalReadError, "too big to copy.*Excel", aal_dns.read_computers, self.db)
        self.assertEqual(sorted(os.listdir(self.dir)), ["adaudit.db"])

    def test_default_path_and_location_json(self):
        home = tempfile.mkdtemp(prefix="am_aal_home_")
        with mock.patch.dict(os.environ, {"LOCALAPPDATA": home}):
            self.assertEqual(aal_dns.default_db_path(), os.path.join(home, "ADAuditLog", "adaudit.db"))
            self.assertEqual(aal_dns.resolve(""), aal_dns.default_db_path())
            os.makedirs(os.path.join(home, "ADAuditLog"))
            with open(os.path.join(home, "ADAuditLog", "location.json"), "w", encoding="utf-8") as f:
                json.dump({"data_dir": r"D:\AALData"}, f)
            self.assertEqual(aal_dns.default_db_path(), os.path.join(r"D:\AALData", "adaudit.db"))

    def test_normalize_path(self):
        self.assertEqual(aal_dns.normalize_path('  "D:\\AALData\\adaudit.db"  '), r"D:\AALData\adaudit.db")
        self.assertEqual(aal_dns.normalize_path(""), "")
        self.assertEqual(aal_dns.normalize_path(r"\\PC\share\adaudit.db"), r"\\PC\share\adaudit.db")
        self.assertEqual(aal_dns.normalize_path(r"%LOCALAPPDATA%\ADAuditLog\\"), r"%LOCALAPPDATA%\ADAuditLog")
        for bad in ("adaudit.db", r"..\x.db", "D:\\a|b.db", "x" * 500, "C:\\a\r\nb"):
            self.assertRaises(ValueError, aal_dns.normalize_path, bad)


AAL_COLUMNS = ["Name", "DNS name", "IP (DNS)", "Role", "Operating system", "OS version", "Status", "Last logon",
               "Days since logon", "Computer password set", "Days since password", "OU", "Description", "Created",
               "Deleted from AD at", "IP looked up at", "DN", "SID"]


def aal_export(rows: list[dict], ad_at: str | None = None, columns=AAL_COLUMNS) -> bytes:
    """An AD Computers export like AAL's export.build_computers_workbook (dates as date cells)."""
    import io
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "AD Computers"
    ws.append(columns)
    for r in rows:
        full = {"DNS name": str(r["Name"]).lower() + ".corp.local", "Role": "Workstation",
                "Operating system": "Windows 11 Enterprise", "OS version": "10.0 (22631)", "Status": "Enabled",
                "Last logon": NOW - dt.timedelta(days=2), **r}
        ws.append([full.get(c) for c in columns])
    info = wb.create_sheet("Filter")
    info.append(["Item", "Value"])
    info.append(["AD data from", ad_at if ad_at is not None else ago(0.1)])
    info.append(["IP", f"from DNS, looked up at {ago(0.1)} - can be old"])
    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()


class WorkbookTests(unittest.TestCase):
    def read(self, data):
        import io
        return aal_dns.read_workbook(io.BytesIO(data))

    def test_reads_an_aal_export(self):
        computers, info = self.read(aal_export([
            {"Name": "PC1", "IP (DNS)": "10.0.0.1", "Operating system": "Microsoft Windows 10 Pro",
             "OS version": "10.0 (19045)", "Description": "Counter 3"},
            {"Name": "PC2", "Status": "Disabled"}, {"Name": "PC3", "Status": "Deleted from AD"},
            {"Name": "PC4", "Operating system": None}, {"Name": "PC5", "Last logon": None}]))
        self.assertEqual([c["name"] for c in computers], ["PC1", "PC5"])
        c = computers[0]
        self.assertEqual((c["os"], c["version"], c["ip"], c["dns"], c["description"], c["dns_ts"]),
                         ("Windows 10 Pro", "10.0.19045", "10.0.0.1", "pc1.corp.local", "Counter 3", ""))
        self.assertEqual(c["logon"][:10], ago(2)[:10])
        self.assertEqual(computers[1]["logon"], "")
        self.assertEqual((info["ad_at"][:10], info["dns_at"][:10], info["stale"], info["with_ip"]),
                         (ago(0.1)[:10], ago(0.1)[:10], False, 1))  # the export says AD was read 0.1 day ago

    def test_columns_found_by_name_and_text_dates(self):
        cols = ["Operating system", "Name", "Last logon", "IP (DNS)"]
        computers, info = self.read(aal_export([{"Name": "PC1", "Last logon": "05/11/2026 08:30",
                                                 "IP (DNS)": "10.0.0.7"}], ad_at=ago(3), columns=cols))
        self.assertEqual((computers[0]["logon"], computers[0]["ip"], info["stale"]),
                         ("2026-11-05 08:30:00", "10.0.0.7", True))

    def test_names_excel_made_numbers_and_a_wrong_sheet_size(self):
        import io
        import re
        import zipfile
        data = aal_export([{"Name": 12345.0, "IP (DNS)": "10.0.0.1"}, {"Name": 678, "IP (DNS)": "10.0.0.2"},
                           {"Name": "PC3"}])
        self.assertEqual([c["name"] for c in self.read(data)[0]], ["12345", "678", "PC3"])
        # a file whose sheet says it is only A1:B2 (some tools write that): every row is still read
        src, out = zipfile.ZipFile(io.BytesIO(data)), io.BytesIO()
        with zipfile.ZipFile(out, "w") as z:
            for item in src.infolist():
                body = src.read(item)
                if item.filename == "xl/worksheets/sheet1.xml":
                    body, n = re.subn(rb'<dimension ref="[^"]+"', b'<dimension ref="A1:B2"', body)
                    self.assertEqual(n, 1)
                z.writestr(item, body)
        self.assertEqual(len(self.read(out.getvalue())[0]), 3)

    def test_not_an_aal_export(self):
        import io
        wb = openpyxl.Workbook()
        wb.active.append(["Serial", "Model"])
        out = io.BytesIO()
        wb.save(out)
        self.assertRaisesRegex(aal_dns.AalReadError, "isn't an AD Computers export", self.read, out.getvalue())
        self.assertRaisesRegex(aal_dns.AalReadError, "Could not open", self.read, b"PK\x03\x04 not really")


class MatchTests(unittest.TestCase):
    def comp(self, name, ip, logon, dns_ts=""):
        return {"name": name, "dns": name.lower(), "description": "", "serial": "", "os": "Windows 11 Pro",
                "version": "10.0.22631", "uac": "", "logon": logon, "ip": ip, "dns_ts": dns_ts}

    def test_a_fresh_dns_record_counts_as_seen_lately(self):
        pcs = [("ABC1234567", "10.0.0.1"), ("XYZ1234567", "10.0.0.2")]
        got = ad_os.match([self.comp("P1", "10.0.0.1", ago(200), dns_ts=ago(3)),
                           self.comp("P2", "10.0.0.2", ago(200), dns_ts=ago(90))], {}, pcs,
                          resolve=aal_dns.no_lookup)
        self.assertEqual({k: (c["name"], how) for k, (c, how) in got.items()}, {"ABC1234567": ("P1", "ip")})

    def test_no_dns_lookup(self):
        with mock.patch.object(ad_os.socket, "getaddrinfo", side_effect=AssertionError("DNS asked")):
            got = ad_os.match([self.comp("P1", "", ago(1))], {}, [("ABC1234567", "10.0.0.1")],
                              resolve=aal_dns.no_lookup)
        self.assertEqual(got, {})


class PageTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_aalos_")
        self.app = create_app(csrf=False)
        self.app.config["AD_READ_BACKGROUND"] = False
        self.client = self.app.test_client()
        conn = get_connection()
        try:
            conn.execute("INSERT INTO branches (branch_no, local_name, eng_name, updated_at)"
                         " VALUES ('001', 'ZETA BRANCH', 'ZETA BRANCH', datetime('now'))")
            roles = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM roles")}
            conn.commit()
        finally:
            conn.close()
        create_account("ad", "adpass1234", roles["Admin"])
        create_account("view", "viewpass12", roles["Viewer"])
        self.client.post("/login", data={"username": "ad", "password": "adpass1234"})
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.append([None] * 7 + ["Branch/TO/Center Name:", "Zeta Branch"])
        ws.append(["NO", "BRANCH / DEPT", "DEVICE NAME", "USER ID", "FULL NAME", "IP", "MODEL DEVICE",
                   "SERIAL/ SERVICE TAG", "STATUS", "REMARK"])
        for i, serial in enumerate(("ABC1234567", "XYZ1234567", "QQQ1234567"), start=1):
            ws.append([i, "ZETA BRANCH", "PC", "111", "A", f"10.0.0.{i}", "DELL", serial, "USING LOCAL", ""])
        path = os.path.join(tempfile.mkdtemp(prefix="am_aalos_f_"), "Zeta Branch 2026-03.xlsx")
        wb.save(path)
        import_asset_report(path, source_label=os.path.basename(path), period="2026-03")
        self.db = os.path.join(tempfile.mkdtemp(prefix="am_aalos_db_"), "adaudit.db")

    def _shown(self):
        conn = get_connection()
        try:
            rows, _ = search_assets(conn, {}, sort="os")
            return {r["serial_tag"]: (r["os_name"], r["os_source"]) for r in rows}
        finally:
            conn.close()

    def _import(self, **form):
        form.setdefault("by_ip", "1")
        with mock.patch.object(ad_os.socket, "getaddrinfo", side_effect=AssertionError("DNS asked")):
            return self.client.post("/network-check/aal-os/read", data=form,
                                     follow_redirects=True).get_data(as_text=True)

    def test_import_matches_by_ip(self):
        make_aal(self.db, [
            {"name": "PC1", "ip": "10.0.0.1", "os": "Windows 10 Pro", "os_version": "10.0 (19045)"},
            {"name": "PC2", "ip": "10.0.0.2", "dns_ts": ago(1), "last_logon": ago(300)},
            {"name": "PC3", "ip": "10.0.0.3"}, {"name": "PC3B", "ip": "10.0.0.3"},   # one IP, two computers
            {"name": "OLD", "ip": "10.0.0.9", "last_logon": ago(300)}])
        page = self.client.post("/network-check/aal-os/path", data={"aal_db_path": self.db},
                                follow_redirects=True).get_data(as_text=True)
        self.assertIn("AAL database: ", page)
        self.assertEqual(get_setting("aal_db_path"), self.db)
        page = self._import()
        self.assertIn("Read 5 computers from AAL, matched 2 PCs (0 by hostname, 2 by ip, 0 by serial).", page)
        self.assertIn("AAL read AD at", page)
        self.assertEqual(self._shown(), {"ABC1234567": ("Windows 10 Pro", "AD (by IP)"),
                                         "XYZ1234567": ("Windows 11 Enterprise", "AD (by IP)"),
                                         "QQQ1234567": (None, None)})
        conn = get_connection()
        try:
            row = conn.execute("SELECT os_version FROM asset_os_ad WHERE serial_key = 'ABC1234567'").fetchone()
            self.assertEqual(row["os_version"], "10.0.19045")
            log = conn.execute("SELECT action, target FROM logsdb.activity_log WHERE action = 'Read OS from AAL'").fetchone()
            self.assertEqual(log["target"], self.db)
        finally:
            conn.close()
        self.assertIn("OS from AAL", self.client.get("/network-check/aal-os").get_data(as_text=True))

    def test_without_ip_and_errors_keep_the_last(self):
        make_aal(self.db, [{"name": "PC1", "ip": "10.0.0.1"}])
        self.client.post("/network-check/aal-os/path", data={"aal_db_path": self.db})
        self._import()
        page = self._import(by_ip="")
        self.assertIn("none could be matched", page)
        self.assertEqual(self._shown()["ABC1234567"][1], "AD (by IP)")
        self.client.post("/network-check/aal-os/path", data={"aal_db_path": self.db + ".gone.db"})
        self.assertIn("No AAL database at", self._import())
        self.assertEqual(self._shown()["ABC1234567"][1], "AD (by IP)")

    def test_stale_and_no_ips_are_said(self):
        make_aal(self.db, [{"name": "PC1"}], meta={"users_last_at": ago(5)})
        self.client.post("/network-check/aal-os/path", data={"aal_db_path": self.db})
        page = self._import()
        self.assertIn("more than 24 hours ago", page)
        self.assertIn("AAL has no IPs for them yet", page)

    def test_path_validation_and_permissions(self):
        page = self.client.post("/network-check/aal-os/path", data={"aal_db_path": "relative.db"},
                                follow_redirects=True).get_data(as_text=True)
        self.assertIn("Use a full path", page)
        make_aal(self.db, [{"name": "PC1", "ip": "10.0.0.1"}])
        viewer = self.app.test_client()
        viewer.post("/login", data={"username": "view", "password": "viewpass12"})
        self.assertEqual(viewer.get("/network-check/aal-os").status_code, 200)
        viewer.post("/network-check/aal-os/path", data={"aal_db_path": self.db})
        with mock.patch("app.aal_dns.read_computers") as read:
            viewer.post("/network-check/aal-os/read", data={"by_ip": "1"})
            read.assert_not_called()
        self.assertIsNone(get_setting("aal_db_path"))

    def _upload(self, data, name="AD computers.xlsx", **form):
        import io
        form.setdefault("by_ip", "1")
        form["file"] = (io.BytesIO(data), name)
        with mock.patch.object(ad_os.socket, "getaddrinfo", side_effect=AssertionError("DNS asked")):
            return self.client.post("/network-check/aal-os/read-file", data=form, content_type="multipart/form-data",
                                    follow_redirects=True).get_data(as_text=True)

    def test_import_an_excel_file(self):
        data = aal_export([{"Name": "PC1", "IP (DNS)": "10.0.0.1"}, {"Name": "PC2", "IP (DNS)": "10.0.0.2"},
                           {"Name": "PC3", "IP (DNS)": "10.0.0.3", "Status": "Disabled"}])
        page = self._upload(data)
        self.assertIn("Read 2 computers from the AAL file, matched 2 PCs (0 by hostname, 2 by ip, 0 by serial).", page)
        self.assertEqual(self._shown()["QQQ1234567"], (None, None))
        self.assertEqual(self._shown()["XYZ1234567"], ("Windows 11 Enterprise", "AD (by IP)"))
        conn = get_connection()
        try:
            log = conn.execute("SELECT target FROM logsdb.activity_log WHERE action = 'Read OS from AAL file'").fetchone()
            self.assertEqual(log["target"], "AD computers.xlsx")
        finally:
            conn.close()
        self.assertIn("Choose the Excel file", self._upload(b"x", name="list.csv"))
        self.assertIn("isn&#39;t an AD Computers export", self._upload(aal_export([], columns=["Serial"])))
        self.assertIn("no enabled AD computers", self._upload(aal_export([{"Name": "P", "Status": "Disabled"}])))
        self.assertEqual(self._shown()["XYZ1234567"][1], "AD (by IP)")   # failed reads kept the last
        viewer = self.app.test_client()
        viewer.post("/login", data={"username": "view", "password": "viewpass12"})
        with mock.patch("app.aal_dns.read_workbook") as read:
            import io
            viewer.post("/network-check/aal-os/read-file", data={"file": (io.BytesIO(data), "a.xlsx")},
                        content_type="multipart/form-data")
            read.assert_not_called()

    def test_background_job_comes_back_to_the_aal_tab(self):
        make_aal(self.db, [{"name": "PC1", "ip": "10.0.0.1"}])
        self.client.post("/network-check/aal-os/path", data={"aal_db_path": self.db})
        self.app.config["AD_READ_BACKGROUND"] = True
        resp = self.client.post("/network-check/aal-os/read", data={"by_ip": "1"})
        job_id = int(resp.headers["Location"].rsplit("/", 1)[1])
        end = dt.datetime.now() + dt.timedelta(seconds=10)
        while not jobs.ad_runner.get(job_id).done and dt.datetime.now() < end:
            self.client.get(f"/network-check/ad-os/jobs/{job_id}/status")
        done = self.client.get(resp.headers["Location"])
        self.assertTrue(done.headers["Location"].endswith("/network-check/aal-os"))
        self.assertIn("matched 1 PCs", self.client.get(done.headers["Location"]).get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
