"""Duplicate Check (Manage Assets > Duplicates): serials found more than once among CURRENT assets.
2026-11-29: one query instead of one per duplicated serial (27 s -> 0.2 s on the real data)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.queries import find_current_duplicate_serials  # noqa: E402


class DuplicateSerialTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_dupetest_")
        self.app = create_app(csrf=False)
        conn = get_connection()
        try:
            role = conn.execute("SELECT id FROM roles WHERE name = 'Viewer'").fetchone()["id"]
            conn.execute(
                "INSERT INTO import_batches (id, imported_at, kind, period) VALUES "
                "(1, datetime('now'), 'asset_report', '2026-01'), (2, datetime('now'), 'asset_report', '2026-02'), "
                "(3, datetime('now'), 'asset_report', '2026-02')")
            rows = [
                # branch 8001: an old month (not current) and its current month
                (1, "a1", "8001", "OLD-ONLY"), (1, "a2", "8001", "SN-A"),
                (2, "b1", "8001", "SN-A"), (2, "b2", "8001", "sn-b"), (2, "b3", "8001", ""),
                # branch 8002, current: the same serials in another case, one serial only once
                (3, "c1", "8002", "sn-a"), (3, "c2", "8002", "SN-B"), (3, "c3", "8002", "SN-C"), (3, "c4", "8002", ""),
                (2, "b4", "8001", "OLD-ONLY"),
            ]
            for batch, key, branch, serial in rows:
                conn.execute(
                    "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, device_name_raw, "
                    "serial_tag, status) VALUES (?, ?, ?, ?, 'PC', 'PC', ?, 'IN USE')", (batch, key, branch, branch, serial))
            conn.commit()
        finally:
            conn.close()
        create_account("viewer", "viewer-pass-1", role)
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "viewer", "password": "viewer-pass-1"})

    def test_groups_current_serials_case_insensitively(self):
        conn = get_connection()
        try:
            dupes = find_current_duplicate_serials(conn)
        finally:
            conn.close()
        got = {d["serial"].upper(): sorted((r["branch_no"], r["asset_key"]) for r in d["rows"]) for d in dupes}
        # SN-A: 8001's current month + 8002 (the January row is not current); blanks never; SN-C once only;
        # OLD-ONLY is in 8001 twice but only once in its current month
        self.assertEqual(got, {"SN-A": [("8001", "b1"), ("8002", "c1")], "SN-B": [("8001", "b2"), ("8002", "c2")]})
        self.assertEqual([d["serial"].upper() for d in dupes], ["SN-A", "SN-B"])   # sorted by serial
        for d in dupes:
            ids = [r["id"] for r in d["rows"]]
            self.assertEqual(ids, sorted(ids))   # a fixed order inside a group
            self.assertIn("branch_eng_name", d["rows"][0].keys())

    def test_any_page_number_is_a_page_not_a_500(self):
        """2026-11-29: ?page=99999999999999999999 overflowed SQLite's OFFSET (500 on Manage Assets / CCTV)."""
        for url in ("/assets/", "/cctv/"):
            for page in ("99999999999999999999", "-5", "x", "0", "1e9"):
                self.assertEqual(self.client.get(url, query_string={"page": page}).status_code, 200, (url, page))

    def test_no_template_value_inside_inline_script(self):
        """2026-11-29: onsubmit="return confirm('... {{ serial }} ...')" - the browser decodes &#39; back to a
        quote before the script runs: a serial O'NEIL deleted the asset without asking, a crafted one ran
        script. Values go in data-confirm (app.js asks)."""
        import re
        folder = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "templates")
        found = []
        for name in os.listdir(folder):
            if name.endswith(".html"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    text = f.read()
                found += [(name, m.group(0)[:80]) for m in re.finditer(r'\son[a-z]+="[^"]*\{\{', text)]
        self.assertEqual(found, [])

    def test_a_quote_in_a_serial_stays_in_the_confirm_text(self):
        conn = get_connection()
        try:
            conn.execute("UPDATE asset_items SET serial_tag = 'O''NEIL' WHERE serial_tag IN ('SN-A', 'sn-a')")
            conn.commit()
        finally:
            conn.close()
        page = self.client.get("/assets/duplicates").get_data(as_text=True)
        self.assertIn("data-confirm=\"Delete asset #", page)
        self.assertIn("O&#39;NEIL)? This cannot be undone.", page)
        self.assertNotIn("onsubmit=\"return confirm('Delete asset", page)
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "app", "static",
                               "app.js"), encoding="utf-8") as f:
            self.assertIn('getAttribute("data-confirm")', f.read())

    def test_page_and_export(self):
        page = self.client.get("/assets/duplicates")
        self.assertEqual(page.status_code, 200)
        self.assertIn(b"SN-A", page.data.upper())
        export = self.client.get("/assets/duplicates/export")
        self.assertEqual(export.status_code, 200)
        self.assertTrue(export.mimetype.endswith("spreadsheetml.sheet"))


if __name__ == "__main__":
    unittest.main()
