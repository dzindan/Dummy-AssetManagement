# -*- coding: utf-8 -*-
"""The CUCM AXL password is never kept in clear text (user, 2026-12-01): DPAPI-encrypted in this PC's
local_settings.json, never in settings.json (the shared data folder) or a data backup."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import cucm, create_app  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection, get_local_settings_path, get_settings_path, set_setting  # noqa: E402

SECRET = "S3cret-AXL!-Pässwörd"


def _files() -> str:
    """Both settings files as they are on disk."""
    out = ""
    for path in (get_settings_path(), get_local_settings_path()):
        if os.path.isfile(path):
            out += open(path, encoding="utf-8").read()
    return out


class AxlPasswordTests(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_cucmsecret_")
        self.app = create_app(csrf=False)
        self.client = self.app.test_client()
        conn = get_connection()
        try:
            role = conn.execute("SELECT id FROM roles WHERE name = 'Admin'").fetchone()["id"]
        finally:
            conn.close()
        create_account("admin", "adminpass1", role)
        self.client.post("/login?form=1", data={"username": "admin", "password": "adminpass1"})

    def test_saved_encrypted_never_in_clear_text(self):
        self.client.post("/settings/cucm", data={"ip": "10.0.0.5", "axluser": "axl", "axlpassword": SECRET})
        self.assertEqual(cucm.get_cucm_config()["axlpassword"], SECRET)
        on_disk = _files()
        self.assertNotIn(SECRET, on_disk)
        self.assertNotIn("S3cret", on_disk)
        local = json.load(open(get_local_settings_path(), encoding="utf-8"))
        self.assertTrue(local[cucm.AXL_PASSWORD_KEY].startswith("dpapi:"))
        shared = json.load(open(get_settings_path(), encoding="utf-8"))
        self.assertNotIn(cucm.AXL_PASSWORD_PLAIN, shared)
        self.assertNotIn(cucm.AXL_PASSWORD_KEY, shared)       # not in the shared / backed-up file
        self.assertEqual(shared["cucm_axluser"], "axl")
        conn = get_connection()
        try:
            logged = " ".join(" ".join(str(v) for v in r) for r in conn.execute("SELECT * FROM logsdb.activity_log"))
        finally:
            conn.close()
        self.assertNotIn("S3cret", logged)

    def test_a_clear_text_one_is_moved_over(self):
        set_setting(cucm.AXL_PASSWORD_PLAIN, SECRET)   # an older version / a restored backup
        self.assertEqual(cucm.axl_password(), SECRET)
        self.assertNotIn(SECRET, _files())
        self.assertEqual(cucm.axl_password(), SECRET)     # read back from the encrypted one
        set_setting(cucm.AXL_PASSWORD_PLAIN, "old-plain")
        create_app(csrf=False)                             # at start, before any scan
        self.assertNotIn("old-plain", _files())
        self.assertEqual(cucm.axl_password(), "old-plain")

    def test_copied_from_another_pc_or_garbage_reads_as_not_set(self):
        set_setting(cucm.AXL_PASSWORD_KEY, "dpapi:bm90IGEgZHBhcGkgYmxvYg==")
        self.assertEqual(cucm.axl_password(), "")
        set_setting(cucm.AXL_PASSWORD_KEY, "plain words")
        self.assertEqual(cucm.axl_password(), "")

    def test_blank_keeps_and_an_explicit_clear(self):
        self.client.post("/settings/cucm", data={"ip": "10.0.0.5", "axluser": "axl", "axlpassword": SECRET})
        self.client.post("/settings/cucm", data={"ip": "10.0.0.5", "axluser": "axl", "axlpassword": ""})
        self.assertEqual(cucm.axl_password(), SECRET)
        conn = get_connection()
        try:
            cucm.save_axl_password(conn, "")
        finally:
            conn.close()
        self.assertEqual(cucm.axl_password(), "")
        self.assertNotIn(cucm.AXL_PASSWORD_KEY, json.load(open(get_local_settings_path(), encoding="utf-8")))


if __name__ == "__main__":
    unittest.main()
