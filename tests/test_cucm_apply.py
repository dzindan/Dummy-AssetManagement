"""CUCM Phone Scan > Update (2026-11-29): only what that scan found - the asset it matched, with the value
CUCM gave. Any asset id and any value used to be written, so "Network Check" alone could change any asset."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection  # noqa: E402
from app.routes import cucm_scan  # noqa: E402


class CucmApplyTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_cucmapply_")
        self.app = create_app(csrf=False)
        conn = get_connection()
        try:
            role = conn.execute("SELECT id FROM roles WHERE name = 'Editor'").fetchone()["id"]
            conn.execute("INSERT INTO import_batches (id, imported_at, kind, period) "
                         "VALUES (1, datetime('now'), 'asset_report', '2026-01')")
            for aid, serial in ((10, "OLD-SN"), (11, "OTHER-SN")):
                conn.execute("INSERT INTO asset_items (id, batch_id, asset_key, branch_no, device_name, serial_tag, "
                             "model_device) VALUES (?, 1, ?, '8001', 'IP PHONE', ?, 'CP-7821')", (aid, f"k{aid}", serial))
            conn.commit()
        finally:
            conn.close()
        create_account("ed", "editor-pass-1", role)
        self.client = self.app.test_client()
        self.client.post("/login?form=1", data={"username": "ed", "password": "editor-pass-1"})
        self.scans = mock.patch.dict(cucm_scan._LAST_SCANS, {"s1": [
            {"ip": "10.0.0.5", "imported_asset_id": 10, "sn": "fch123", "live_model_normalized": "CP-8841"}]})
        self.scans.start()

    def tearDown(self):
        self.scans.stop()

    def _apply(self, *updates):
        return self.client.post("/cucm-scan/apply", json={"updates": list(updates)})

    def _row(self, aid):
        conn = get_connection()
        try:
            return conn.execute("SELECT serial_tag, model_device FROM asset_items WHERE id = ?", (aid,)).fetchone()
        finally:
            conn.close()

    def test_only_the_scans_asset_and_value(self):
        res = self._apply(
            {"asset_id": 11, "field": "serial", "value": "fch123", "ip": "10.0.0.5", "scan_id": "s1"},   # not matched
            {"asset_id": 10, "field": "serial", "value": "HACKED", "ip": "10.0.0.5", "scan_id": "s1"},   # not CUCM's
            {"asset_id": 10, "field": "serial", "value": "fch123", "ip": "10.0.0.5"},                    # no scan
            {"asset_id": 10, "field": "serial", "value": "fch123", "ip": "10.0.0.5", "scan_id": "gone"},
        )
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()["applied"], [])
        self.assertEqual(tuple(self._row(10)), ("OLD-SN", "CP-7821"))
        self.assertEqual(tuple(self._row(11)), ("OTHER-SN", "CP-7821"))
        res = self._apply({"asset_id": 10, "field": "serial", "value": "fch123", "ip": "10.0.0.5", "scan_id": "s1"},
                          {"asset_id": 10, "field": "model", "value": "CP-8841", "ip": "10.0.0.5", "scan_id": "s1"})
        self.assertEqual(len(res.get_json()["applied"]), 2)
        self.assertEqual(tuple(self._row(10)), ("FCH123", "CP-8841"))

    def test_malformed_bodies_are_not_500s(self):
        for body in ([1, 2], {"updates": "x"}, {"updates": [None, "x", {"asset_id": [1], "field": {}, "ip": 3}]}, "s"):
            self.assertEqual(self.client.post("/cucm-scan/apply", json=body).status_code, 200, body)


if __name__ == "__main__":
    unittest.main()
