"""Switch user (2026-12-02): signs out and shows the login form at once (no
Windows sign-in straight back in); the form shows the names signed in with on
this browser (a cookie of names only)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app  # noqa: E402
from app.auth import create_account  # noqa: E402
from app.db import get_connection  # noqa: E402


def _role_id(name):
    conn = get_connection()
    try:
        return conn.execute("SELECT id FROM roles WHERE name = ?", (name,)).fetchone()["id"]
    finally:
        conn.close()


class SwitchUser(unittest.TestCase):
    def setUp(self):
        old = os.environ.get("LOCALAPPDATA")
        self.addCleanup(lambda: os.environ.__setitem__("LOCALAPPDATA", old) if old is not None
                        else os.environ.pop("LOCALAPPDATA", None))
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="switch_test_")
        self.app = create_app(csrf=False)
        create_account("boss", "password123", _role_id("Admin"))
        create_account("bob", "password456", _role_id("Viewer"))
        self.client = self.app.test_client()

    def login(self, name, password):
        return self.client.post("/login?form=1", data={"username": name, "password": password})

    def test_switch(self):
        self.login("boss", "password123")
        page = self.client.get("/settings/").get_data(as_text=True)
        self.assertIn("Switch user", page)
        resp = self.client.post("/switch-user")
        self.assertIn("/login", resp.headers["Location"])
        self.assertIn("form=1", resp.headers["Location"])
        page = self.client.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn('data-name="boss"', page)
        self.login("bob", "password456")
        self.client.post("/switch-user")
        page = self.client.get("/login?form=1").get_data(as_text=True)
        self.assertLess(page.index('data-name="bob"'), page.index('data-name="boss"'))  # newest first
        from itsdangerous import URLSafeTimedSerializer
        stored = URLSafeTimedSerializer(self.app.secret_key, salt="recent-users").loads(
            self.client.get_cookie("am_recent_users").value)
        self.assertEqual([n for n, _ in stored], ["bob", "boss"])  # names (and when) only - no password

    def test_opening_the_app_asks_for_a_sign_in(self):
        """User, 2026-12-03: the app opens on the login form (no automatic Windows sign-in, even with AD sign-in
        on); the app's own admin account signs in there; a sign-in from before the app restarted is asked again."""
        from app import auth
        from app.db import set_setting
        set_setting("ad_enabled", "1")
        resp = self.client.get("/", follow_redirects=False)
        self.assertEqual(resp.status_code, 302)
        resp = self.client.get(resp.headers["Location"])
        self.assertEqual(resp.status_code, 200)  # the form, not /sso
        self.assertIn('name="password"', resp.get_data(as_text=True))
        self.login("boss", "password123")  # the app's own admin
        self.assertEqual(self.client.get("/settings/").status_code, 200)
        old = auth.RUN
        self.addCleanup(setattr, auth, "RUN", old)
        auth.RUN = "a-new-start"  # the app was closed and opened again
        resp = self.client.get("/settings/")
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])

    def test_a_typed_name_is_never_logged(self):
        """Review 2026-12-04: a password typed into the name box landed in the server log."""
        import logging
        with self.assertLogs(level=logging.DEBUG) as logs:
            logging.getLogger("app").debug("start")
            for _ in range(2):  # wrong twice (more would lock 127.0.0.1 for the tests after it)
                self.login("MySecretPass!", "nope")
        self.assertTrue(any("Failed sign-in" in line for line in logs.output))
        self.assertNotIn("MySecretPass", "\n".join(logs.output))

    def test_disabled_account_not_offered(self):
        self.login("bob", "password456")
        self.client.post("/switch-user")
        conn = get_connection()
        conn.execute("UPDATE accounts SET is_active = 0 WHERE username = 'bob'")
        conn.commit()
        conn.close()
        self.assertNotIn('data-name="bob"', self.client.get("/login?form=1").get_data(as_text=True))

    def test_switch_with_expired_session_goes_to_the_form(self):
        app = create_app()  # CSRF on
        client = app.test_client()
        client.get("/login?form=1")  # this browser has a session (signed out, its token since changed)
        own = {"Origin": "http://localhost"}  # the app's own page
        resp = client.post("/switch-user", data={"csrf_token": "stale"}, headers=own)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("/login", resp.headers["Location"])
        # another site's POST carries no cookie: refused as before - never a new session over the real one
        self.assertEqual(app.test_client().post("/switch-user", data={"csrf_token": "x"},
                                                headers={"Origin": "http://evil.example"}).status_code, 400)
        # the session cookie already gone (a permanent one expires with its cookie): still the form, no 400
        gone = app.test_client()
        resp = gone.post("/logout", data={"csrf_token": "x"}, headers=own)
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("Set-Cookie", [h for h, v in resp.headers if "session=" in v and h == "Set-Cookie"])
        # another app on 127.0.0.1 (same cookie, another port) or another site: refused as before
        self.assertEqual(client.post("/switch-user", data={"csrf_token": "x"},
                                     headers={"Origin": "http://localhost:9999"}).status_code, 400)
        # another site's login POST carries no cookie: refused as before - never a new session
        self.assertEqual(app.test_client().post("/login", data={"username": "boss", "password": "x"}).status_code, 400)

    def test_a_forged_list_is_ignored(self):
        """Names the app didn't write show nothing - the page never tells which names are accounts."""
        from app.routes.auth import RECENT_COOKIE
        self.client.set_cookie(RECENT_COOKIE, '["boss", "bob", "nobody"]')
        page = self.client.get("/login?form=1").get_data(as_text=True)
        self.assertNotIn('data-name="boss"', page)
        self.assertNotIn('data-name="bob"', page)

    def test_logout_forgets_the_names(self):
        from app.routes.auth import RECENT_COOKIE
        self.login("bob", "password456")
        self.client.post("/switch-user")
        self.assertIsNotNone(self.client.get_cookie(RECENT_COOKIE))  # Switch user keeps them
        self.login("bob", "password456")
        self.client.post("/logout")
        self.assertIsNone(self.client.get_cookie(RECENT_COOKIE))  # Logout (leaving the PC) doesn't

    def test_an_old_login_form_signs_in_after_a_reload(self):
        import re
        app = create_app()  # CSRF on
        client = app.test_client()
        client.get("/login?form=1")
        own = {"Origin": "http://localhost"}
        resp = client.post("/login?form=1", data={"username": "boss", "password": "password123", "csrf_token": "old",
                                                  "next": "/settings/"}, headers=own)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("next=", resp.headers["Location"])  # the page asked for is kept
        page = client.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn("out of date", page)
        token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        resp = client.post("/login?form=1", data={"username": "boss", "password": "password123", "csrf_token": token})
        self.assertEqual(resp.status_code, 302)  # signed in with the fresh token
        self.assertNotIn("/login", resp.headers["Location"])

    def test_logout_from_a_tab_older_than_the_last_sign_in(self):
        """Review 2026-12-03: signed in again in another tab (new token) - the old tab's Logout / Switch user
        still signs out (the form), never the 400 page; an "Origin: null" POST goes by its Referer."""
        import re
        app = create_app()  # CSRF on
        client = app.test_client()
        page = client.get("/login?form=1").get_data(as_text=True)
        token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
        resp = client.post("/login?form=1", data={"username": "boss", "password": "password123", "csrf_token": token})
        self.assertNotIn("/login", resp.headers["Location"])
        for endpoint, headers in (("/switch-user", {"Origin": "http://localhost"}),
                                  ("/logout", {"Origin": "null", "Referer": "http://localhost/settings/"})):
            resp = client.post(endpoint, data={"csrf_token": "from-before-the-sign-in"}, headers=headers)
            self.assertEqual(resp.status_code, 302, endpoint)
            self.assertIn("/login", resp.headers["Location"])
            self.assertIn("/login", client.get("/").headers.get("Location", ""))  # signed out
            page = client.get("/login?form=1").get_data(as_text=True)
            token = re.search(r'name="csrf-token" content="([^"]+)"', page).group(1)
            client.post("/login?form=1", data={"username": "boss", "password": "password123", "csrf_token": token})
        # an old login tab sent after signing in from another tab: into the app, not the 400 page
        resp = client.post("/login?form=1", data={"username": "boss", "password": "x", "csrf_token": "old"},
                           headers={"Origin": "http://localhost"})
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("/login", client.get(resp.headers["Location"]).headers.get("Location", ""))
        # another app / site, even with a session: still refused
        self.assertEqual(client.post("/logout", data={"csrf_token": "x"},
                                     headers={"Origin": "http://localhost:9999"}).status_code, 400)

    def test_a_failed_sign_in_keeps_no_windows_sign_in(self):
        """Review 2026-12-03: undoing a failed sign-in keeps Switch user's "no automatic Windows sign-in"."""
        from flask import g, session
        from app.routes.auth import _undo_sign_in
        with self.app.test_request_context("/login"):
            session["sso_tried"], session["account_id"], g.just_signed_in = True, 1, "boss"
            _undo_sign_in()
            self.assertEqual(dict(session), {"sso_tried": True})
            self.assertIsNone(g.get("just_signed_in"))

    def test_wrong_password_not_remembered(self):
        self.login("bob", "wrong")
        self.assertIsNone(self.client.get_cookie("am_recent_users"))


if __name__ == "__main__":
    unittest.main()
