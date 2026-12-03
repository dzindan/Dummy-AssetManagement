"""Every table: search / sort / Excel, every page: top / bottom buttons (user, 2026-12-03) - static/tabletools.js,
the same file in SG, AAL, AM and MM."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app  # noqa: E402


class TableTools(unittest.TestCase):
    def test_every_page_loads_them(self):
        old = os.environ.get("LOCALAPPDATA")
        self.addCleanup(lambda: os.environ.__setitem__("LOCALAPPDATA", old) if old is not None
                        else os.environ.pop("LOCALAPPDATA", None))
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="tt_test_")
        app = create_app(csrf=False)
        client = app.test_client()
        client.post("/setup", data={"username": "me", "password": "password123", "confirm": "password123"})
        self.assertIn("tabletools.js", client.get("/", follow_redirects=True).get_data(as_text=True))
        js = client.get("/static/tabletools.js")
        self.assertEqual(js.status_code, 200)
        self.assertIn(b"__tableTools", js.data)
        js.close()


if __name__ == "__main__":
    unittest.main()
