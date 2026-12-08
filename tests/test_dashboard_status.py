# -*- coding: utf-8 -*-
"""Dashboard > Assets by Status (2026-12-08): current assets per status and per device type x status, CCTV/DVR
left out, standard statuses first, the scope switch and the Excel sheet. Isolated DB like test_dashboard_scope."""
import html
import io
import os
import re
import sys
import tempfile
import unittest

import openpyxl

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.queries import NO_STATUS, get_current_status_table  # noqa: E402

# (batch, branch_no, device, status)
ROWS = [
    (2, "001", "PC", "USING LOCAL"), (2, "001", "PC", "USING LOCAL"), (2, "001", "PC", "WAREHOUSE"),
    (2, "001", "LCD", "BROKEN"), (2, "001", "LCD", "using local "), (2, "001", "PRINTER", "RETURN"),
    (2, "001", "PC", ""), (2, "001", "DVR/CCTV RECORDER", "USING LOCAL"),
    (2, "003", "PC", "USING INTERNET"), (2, "003", "PC", "USING LOCAL"),
    (1, "001", "PC", "LOST"),  # an older month of 001: not current
]


class DashboardStatusTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_statustest_")
        self.app = create_app(csrf=False)
        conn = get_connection()
        try:
            admin_role_id = conn.execute("SELECT id FROM roles WHERE name = 'Admin'").fetchone()["id"]
            conn.execute("INSERT INTO import_batches (id, imported_at, kind, period) VALUES "
                         "(1, datetime('now'), 'asset_report', '2026-01'), "
                         "(2, datetime('now'), 'asset_report', '2026-02')")
            conn.execute("INSERT INTO branches (branch_no, eng_name) VALUES ('001', 'HANOI BRANCH'), "
                         "('003', 'ICT PLANNING DEPARTMENT')")
            for n, (batch, branch, device, status) in enumerate(ROWS):
                conn.execute(
                    "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, "
                    "device_name_raw, serial_tag, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                    (batch, f"k{n}", branch, branch, device, device, f"SN{n}", status))
            conn.commit()
        finally:
            conn.close()
        create_account("statustester", "statustesterpass1", admin_role_id)
        self.client = self.app.test_client()
        self.client.post("/login", data={"username": "statustester", "password": "statustesterpass1"})

    def _standard(self):
        conn = get_connection()
        try:
            return {r["name"] for r in conn.execute("SELECT name FROM status_standard_names")}
        finally:
            conn.close()

    def _others_now(self):
        t = self._table()
        return len([s for s in t["statuses"] if s not in self._standard() and s != NO_STATUS])

    def _table(self, scope=""):
        conn = get_connection()
        try:
            return get_current_status_table(conn, scope=scope)
        finally:
            conn.close()

    def test_counts_and_column_order(self):
        conn = get_connection()
        conn.execute("INSERT OR IGNORE INTO status_standard_names (name) VALUES ('DISPOSAL'), ('LOST')")
        conn.commit()
        standard = [r["name"] for r in conn.execute("SELECT name FROM status_standard_names ORDER BY rowid")]
        conn.close()
        t = self._table()
        self.assertEqual(standard[-2:], ["DISPOSAL", "LOST"])
        self.assertEqual(t["statuses"], standard + [s for s in ("BROKEN", "RETURN") if s not in standard] + [NO_STATUS])
        self.assertEqual(t["totals"], {**{s: 0 for s in standard}, "WAREHOUSE": 1, "USING LOCAL": 4,
                                       "USING INTERNET": 1, "BROKEN": 1, "RETURN": 1, NO_STATUS: 1})
        self.assertEqual(t["total"], 9)  # no DVR, no older month
        rows = {r["device"]: r for r in t["rows"]}
        self.assertEqual([r["device"] for r in t["rows"]], ["PC", "LCD", "PRINTER"])
        self.assertEqual(rows["PC"]["counts"], {"USING LOCAL": 3, "WAREHOUSE": 1, NO_STATUS: 1, "USING INTERNET": 1})
        self.assertEqual(rows["LCD"]["counts"], {"BROKEN": 1, "USING LOCAL": 1})
        self.assertEqual(sum(r["total"] for r in t["rows"]), t["total"])

    def test_scope(self):
        self.assertEqual(self._table("ho")["total"], 2)
        self.assertEqual(self._table("branch")["total"], 7)

    def test_dashboard_shows_it(self):
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("Assets by Status (current)", body)
        self.assertIn("status=USING+LOCAL", body)
        self.assertIn("44.4%", body)  # USING LOCAL 4 of 9
        body = self.client.get("/?scope=ho").get_data(as_text=True)
        self.assertIn("Assets by Status (current)", body)
        self.assertIn("status=USING+LOCAL&amp;scope=ho", body)  # Manage Assets keeps the scope

    def _links_match_manage_assets(self, url):
        """Every status tile and every table number on the Dashboard opens Manage Assets with exactly that many
        assets (user, 2026-12-08: click a status -> its details)."""
        body = self.client.get(url).get_data(as_text=True)
        panel = body[body.index('id="status-table"'):body.index('id="branch-month-table"')]
        links = re.findall(r'<a class="(?:stat-tile|branch-link)" href="([^"]+)"[^>]*>\s*(?:<div class="value">)?(\d+)',
                           panel)
        self.assertGreaterEqual(len(links), 2)
        for href, n in links:
            page = self.client.get(html.unescape(href)).get_data(as_text=True)
            found = re.search(r"<strong>(\d+)</strong> asset\(s\) match", page)
            self.assertEqual(found and found.group(1), n, href)
        return links

    def test_every_tile_and_number_opens_its_assets(self):
        links = self._links_match_manage_assets("/")
        hrefs = [html.unescape(h) for h, _n in links]
        self.assertIn("/assets/?status=WAREHOUSE", hrefs)  # no CCTV/DVR is WAREHOUSE: no device filter needed
        # the DVR is USING LOCAL too: the tile names the devices so the list holds just the tile's 4
        self.assertIn("/assets/?status=USING+LOCAL&device_name=PC&device_name=LCD", hrefs)
        page = self.client.get("/assets/").get_data(as_text=True)
        self.assertEqual(page.count('name="status" value="USING LOCAL"'), 1)  # "using local " not listed twice

    def test_links_keep_the_scope(self):
        for scope in ("ho", "branch"):
            links = self._links_match_manage_assets(f"/?scope={scope}")
            self.assertTrue(all(f"scope={scope}" in h for h, _n in links))
        page = self.client.get("/assets/?scope=ho").get_data(as_text=True)
        self.assertIn("Only <strong>Head Office</strong> units", page)
        self.assertIn('name="scope" value="ho"', page)  # kept when the filters are changed
        self.assertIn("<strong>2</strong> asset(s) match", page)
        self.assertIn("<strong>10</strong> asset(s) match", self.client.get("/assets/?scope=bogus").get_data(as_text=True))

    def test_blank_status_and_device_can_be_listed(self):
        conn = get_connection()
        conn.execute("UPDATE asset_items SET device_name = '' WHERE asset_key = 'k5'")
        conn.commit()
        conn.close()
        self._links_match_manage_assets("/")
        page = self.client.get("/assets/?status=%28NO+STATUS%29").get_data(as_text=True)
        self.assertIn("<strong>1</strong> asset(s) match", page)
        self.assertIn('value="(NO STATUS)" checked', page)
        page = self.client.get("/assets/?device_name=%28UNKNOWN%29").get_data(as_text=True)
        self.assertIn("<strong>1</strong> asset(s) match", page)
        self.assertIn("SN5", page)

    def test_a_tiny_share_is_not_shown_as_zero(self):
        conn = get_connection()
        conn.executemany(
            "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, device_name_raw, "
            "serial_tag, status) VALUES (2, ?, '003', '003', 'PC', 'PC', ?, 'USING LOCAL')",
            [(f"x{i}", f"SX{i}") for i in range(2000)])
        conn.commit()
        conn.close()
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("RETURN &middot; &lt;0.1%", body)  # 1 of 2009
        self.assertNotIn("RETURN &middot; 0.0%", body)
        self.assertIn("USING LOCAL &middot; 99.8%", body)

    def test_excel_sheet(self):
        resp = self.client.get("/export")
        wb = openpyxl.load_workbook(io.BytesIO(resp.data))
        ws = wb["By Status (current)"]
        values = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(values[0][0], "Device")
        self.assertEqual(values[0][:2], ["Device", "Total"])
        self.assertEqual(values[1][0], "PC")
        self.assertEqual(values[-1][0], "Total")
        self.assertEqual(values[-1][:2], ["Total", 9])

    def test_nearly_all_is_not_shown_as_all(self):
        conn = get_connection()
        conn.execute("DELETE FROM asset_items")
        conn.executemany(
            "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, device_name_raw, "
            "serial_tag, status) VALUES (2, ?, '003', '003', 'PC', 'PC', ?, ?)",
            [(f"x{i}", f"SX{i}", "BROKEN" if i == 0 else "USING LOCAL") for i in range(3000)])
        conn.commit()
        conn.close()
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("USING LOCAL &middot; &gt;99.9%", body)  # 2999 of 3000
        self.assertNotIn("100.0%", body)

    def test_odd_status_text_is_escaped_and_linked(self):
        conn = get_connection()
        conn.execute("UPDATE asset_items SET status = 'A&B <I>' WHERE asset_key = 'k5'")
        conn.commit()
        conn.close()
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("A&amp;B &lt;I&gt;", body)
        self.assertNotIn("<I>", body)
        self.assertIn("status=A%26B+%3CI%3E", body)
        resp = self.client.get("/assets/?device_name=PRINTER&status=A%26B+%3CI%3E")
        self.assertIn("SN5", resp.get_data(as_text=True))  # the link really finds it

    def test_many_odd_statuses_share_one_tile(self):
        from app.queries import STATUS_TILE_OTHERS
        odd = [f"ODD{i:02d}" for i in range(STATUS_TILE_OTHERS + 4)]
        conn = get_connection()
        conn.executemany(
            "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, device_name_raw, "
            "serial_tag, status) VALUES (2, ?, '003', '003', 'PC', 'PC', ?, ?)",
            [(f"o{i}", f"SO{i}", s) for i, s in enumerate(odd)])
        conn.commit()
        conn.close()
        t = self._table()
        labels = [tile["label"] for tile in t["tiles"]]
        others = [s for s in t["statuses"] if s not in self._standard() and s != NO_STATUS]
        self.assertTrue(set(odd) <= set(t["statuses"]))  # every one still a table column
        rest = others[STATUS_TILE_OTHERS:]
        self.assertGreaterEqual(len(rest), 2)
        self.assertIn(f"OTHER ({len(rest)} statuses)", labels)
        other = next(tile for tile in t["tiles"] if tile["label"].startswith("OTHER"))
        self.assertEqual(other["n"], sum(t["totals"][s] for s in rest))
        self.assertEqual(sum(tile["n"] for tile in t["tiles"]), t["total"])  # nothing lost or counted twice
        self.assertEqual(labels[-1], NO_STATUS)
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn(f"OTHER ({len(rest)} statuses)", body)
        self.assertIn('title="ODD', body)

    def test_one_odd_status_over_the_limit_keeps_its_own_tile(self):
        from app.queries import STATUS_TILE_OTHERS
        conn = get_connection()
        conn.executemany(
            "INSERT INTO asset_items (batch_id, asset_key, branch_no, branch_dept, device_name, device_name_raw, "
            "serial_tag, status) VALUES (2, ?, '003', '003', 'PC', 'PC', ?, ?)",
            [(f"o{i}", f"SO{i}", f"ODD{i}") for i in range(STATUS_TILE_OTHERS + 1 - self._others_now())])
        conn.commit()
        conn.close()
        t = self._table()
        labels = [tile["label"] for tile in t["tiles"]]
        self.assertEqual(len([s for s in t["statuses"] if s not in self._standard() and s != NO_STATUS]),
                         STATUS_TILE_OTHERS + 1)
        self.assertFalse(any(label.startswith("OTHER") for label in labels))
        self.assertIn("RETURN", labels)

    def test_excel_sheet_follows_the_scope(self):
        ws = openpyxl.load_workbook(io.BytesIO(self.client.get("/export?scope=ho").data))["By Status (current)"]
        rows = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(rows[-1][:2], ["Total", 2])

    def test_empty(self):
        conn = get_connection()
        conn.execute("DELETE FROM asset_items")
        conn.commit()
        conn.close()
        body = self.client.get("/").get_data(as_text=True)
        self.assertIn("No current assets", body)
        ws = openpyxl.load_workbook(io.BytesIO(self.client.get("/export").data))["By Status (current)"]
        rows = [[c.value for c in row] for row in ws.iter_rows()]
        self.assertEqual(rows[-1][:2], ["Total", 0])
        self.assertTrue(all(v == 0 for v in rows[-1][1:]))

    def test_viewer_sees_it_too(self):
        conn = get_connection()
        viewer = conn.execute("SELECT id FROM roles WHERE name = 'Viewer'").fetchone()
        conn.close()
        if not viewer:
            self.skipTest("no Viewer role")
        create_account("statusviewer", "statusviewerpass1", viewer["id"])
        client = self.app.test_client()
        client.post("/login", data={"username": "statusviewer", "password": "statusviewerpass1"})
        self.assertIn("Assets by Status (current)", client.get("/").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
