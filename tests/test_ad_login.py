# -*- coding: utf-8 -*-
"""AD sign-in (app/winauth.py): the Users & Roles panel, the form with an
AD name + password (LogonUser - stood in for here: this PC isn't on a
domain), Windows sign-in (/sso) with a REAL SSPI Negotiate handshake against
this PC's own Windows, the access group, the account made on the first
sign-in, and that the app's own accounts keep working."""
import base64
import os
import re
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import tests._tmpclean  # noqa: E402,F401 - this run's temp folders are deleted when it ends

from app import create_app, winauth  # noqa: E402
from app.auth import create_account, verify_password  # noqa: E402
from app.db import get_connection, set_setting  # noqa: E402

EVERYONE = "S-1-1-0"


def _role_id(name):
    conn = get_connection()
    try:
        return conn.execute("SELECT id FROM roles WHERE name = ?", (name,)).fetchone()["id"]
    finally:
        conn.close()


def _account(username):
    conn = get_connection()
    try:
        return conn.execute("SELECT a.*, r.name AS role_name FROM accounts a JOIN roles r ON r.id = a.role_id "
                            "WHERE username_norm = ?", (username.upper(),)).fetchone()
    finally:
        conn.close()


def _identity(sam="NVA", groups=(EVERYONE,), sid="S-1-5-21-9-9-9-1105"):
    return winauth.Identity(sid=sid, domain="CORP", sam=sam, group_sids=set(groups))


class AdLoginBase(unittest.TestCase):
    def setUp(self):
        os.environ["LOCALAPPDATA"] = tempfile.mkdtemp(prefix="am_adtest_")
        self.app = create_app(csrf=False)
        self.client = self.app.test_client()
        create_account("admin", "adminpass1", _role_id("Admin"))
        patcher = mock.patch.object(winauth, "on_domain", return_value=True)
        patcher.start()
        self.addCleanup(patcher.stop)

    def turn_on(self, group="Everyone", role="", open_="1"):
        for k, v in (("ad_enabled", "1"), ("ad_domain", "CORP"), ("ad_group", group), ("ad_default_role", role),
                     ("ad_open", open_)):
            set_setting(k, v)

    def login_local(self):
        return self.client.post("/login?form=1", data={"username": "admin", "password": "adminpass1"})


@unittest.skipUnless(winauth.available(), "Windows + pywin32 only")
class AdLoginTests(AdLoginBase):
    def test_on_by_default_the_form_first(self):
        # opening the app asks for a sign-in (user, 2026-12-03): no automatic Windows sign-in, a link to it
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        self.assertIn("/sso", resp.get_data(as_text=True))

    def test_turned_off_the_form_is_as_before(self):
        set_setting("ad_enabled", "0")
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)
        self.assertNotIn("Windows session", resp.get_data(as_text=True))
        with mock.patch.object(winauth, "logon") as logon:
            self.client.post("/login", data={"username": "CORP\\nva", "password": "x"})
        logon.assert_not_called()

    def test_by_default_anyone_gets_a_viewer_account_and_is_told(self):
        set_setting("ad_domain", "CORP")
        with mock.patch.object(winauth, "logon", return_value=_identity("NVD", groups=(), sid="S-1-5-21-9-9-9-4000")):
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nvd", "password": "x"},
                                    follow_redirects=True)
        acc = _account("CORP\\NVD")
        self.assertEqual((acc["role_name"], acc["auth_source"], acc["ad_listed"]), ("Viewer", "ad", 0))
        self.assertIn("made with the Viewer role", resp.get_data(as_text=True))

    def test_ad_name_and_password_first_sign_in_makes_the_account(self):
        self.turn_on()
        with mock.patch.object(winauth, "logon", return_value=_identity()) as logon:
            resp = self.client.post("/login?form=1", data={"username": "corp\\nva", "password": "Secret1!"})
        logon.assert_called_once_with("corp\\nva", "Secret1!", "CORP")
        self.assertEqual(resp.status_code, 302)
        acc = _account("CORP\\NVA")
        self.assertEqual((acc["auth_source"], acc["role_name"], acc["ad_sid"]), ("ad", "Viewer", "S-1-5-21-9-9-9-1105"))
        self.assertTrue(acc["password_hash"].startswith("!"))
        self.assertEqual(self.client.get("/").status_code, 200)  # signed in

    def test_not_in_the_access_group_is_refused(self):
        self.turn_on()
        with mock.patch.object(winauth, "logon", return_value=_identity(groups=("S-1-5-21-9-9-9-513",))):
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        self.assertIn("isn&#39;t a member of Everyone", resp.get_data(as_text=True))
        self.assertIsNone(_account("CORP\\NVA"))

    def test_wrong_ad_password_says_so(self):
        self.turn_on()
        with mock.patch.object(winauth, "logon", side_effect=winauth.AuthError("Incorrect username or password.")):
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "bad"})
        self.assertIn("Incorrect username or password.", resp.get_data(as_text=True))

    def test_role_is_kept_and_deactivation_wins(self):
        self.turn_on(role=str(_role_id("Editor")))
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
            self.assertEqual(_account("CORP\\NVA")["role_name"], "Editor")
            conn = get_connection()
            conn.execute("UPDATE accounts SET role_id = ?, is_active = 0 WHERE username_norm = 'CORP\\NVA'",
                         (_role_id("Admin"),))
            conn.commit()
            conn.close()
            self.client.post("/logout")
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        self.assertIn("deactivated", resp.get_data(as_text=True))

    def test_renamed_in_ad_same_account(self):
        self.turn_on()
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        self.client.post("/logout")
        with mock.patch.object(winauth, "logon", return_value=_identity(sam="NVA2")):
            self.client.post("/login?form=1", data={"username": "CORP\\nva2", "password": "x"})
        self.assertIsNone(_account("CORP\\NVA"))
        self.assertEqual(_account("CORP\\NVA2")["ad_sid"], "S-1-5-21-9-9-9-1105")

    def test_same_ad_name_other_person_doesnt_take_the_old_account(self):
        # CORP\\nva deleted in AD, the name given to someone else (another SID)
        self.turn_on()
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        conn = get_connection()
        conn.execute("UPDATE accounts SET role_id = ? WHERE username_norm = 'CORP\\NVA'", (_role_id("Admin"),))
        conn.commit()
        conn.close()
        self.client.post("/logout")
        with mock.patch.object(winauth, "logon", return_value=_identity(sid="S-1-5-21-9-9-9-2222")):
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        self.assertIn("already named", resp.get_data(as_text=True))
        self.assertEqual(_account("CORP\\NVA")["ad_sid"], "S-1-5-21-9-9-9-1105")  # untouched
        self.assertNotEqual(self.client.get("/").status_code, 200)  # not signed in

    def test_renamed_in_ad_onto_a_taken_name_is_refused_not_an_error(self):
        self.turn_on()
        create_account("CORP\\NVA2", "localpass1", _role_id("Viewer"))
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        # the form would check CORP\NVA2 as the app's own account; Windows
        # sign-in (/sso) hands the AD identity straight to sign_in_ad
        from app.auth import SignInRefused, sign_in_ad
        with self.app.app_context(), self.assertRaises(SignInRefused) as refused:
            sign_in_ad(_identity(sam="NVA2"))
        self.assertIn("already has that name", str(refused.exception))
        self.assertEqual(_account("CORP\\NVA")["ad_sid"], "S-1-5-21-9-9-9-1105")

    def test_local_accounts_still_sign_in_and_ad_accounts_have_no_app_password(self):
        self.turn_on()
        self.assertEqual(self.login_local().status_code, 302)
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/logout")
            self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "x"})
        self.client.post("/logout")
        # the "!ad" marker never works as a password, and forgot-password is refused
        with mock.patch.object(winauth, "logon", side_effect=winauth.AuthError("Incorrect username or password.")):
            resp = self.client.post("/login?form=1", data={"username": "CORP\\nva", "password": "!ad"})
        self.assertIn("Incorrect", resp.get_data(as_text=True))
        resp = self.client.post("/forgot-password", data={"username": "CORP\\nva", "answer": "a", "password": "x" * 9,
                                                          "confirm": "x" * 9}, follow_redirects=True)
        self.assertIn("This is an AD account", resp.get_data(as_text=True))

    def add_ad(self, name="corp\\nvb", role="Editor"):
        self.login_local()
        with mock.patch.object(winauth, "user_sid", return_value="S-1-5-21-9-9-9-2000"):
            return self.client.post("/settings/users/accounts/add", data={
                "sign_in": "ad", "username": name, "role_id": _role_id(role)}, follow_redirects=True)

    def test_an_account_set_by_hand_needs_no_group(self):
        self.turn_on(group="")
        self.assertIn("added", self.add_ad().get_data(as_text=True))
        acc = _account("CORP\\NVB")
        self.assertEqual((acc["auth_source"], acc["ad_listed"], acc["role_name"], acc["ad_sid"]),
                         ("ad", 1, "Editor", "S-1-5-21-9-9-9-2000"))
        self.client.post("/logout")
        with mock.patch.object(winauth, "logon", return_value=_identity("NVB", groups=(), sid="S-1-5-21-9-9-9-2000")):
            resp = self.client.post("/login", data={"username": "CORP\\nvb", "password": "x"})
        self.assertEqual(resp.status_code, 302)
        self.assertNotIn("/login", resp.headers["Location"])

    def test_with_a_group_a_listed_account_still_gets_in_outside_it(self):
        self.turn_on(group="Domain Admins")
        self.add_ad()
        self.client.post("/logout")
        with mock.patch.object(winauth, "group_sid", return_value="S-1-5-32-544"), \
                mock.patch.object(winauth, "logon", return_value=_identity("NVB", groups=(), sid="S-1-5-21-9-9-9-2000")):
            resp = self.client.post("/login", data={"username": "CORP\\nvb", "password": "x"})
        self.assertEqual(resp.status_code, 302)

    def test_no_group_and_not_listed_is_refused(self):
        self.turn_on(group="", open_="0")
        with mock.patch.object(winauth, "logon", return_value=_identity("NVC", sid="S-1-5-21-9-9-9-3000")):
            html = self.client.post("/login", data={"username": "CORP\\nvc", "password": "x"}).get_data(as_text=True)
        self.assertIn("has no account here", html)
        self.assertIsNone(_account("CORP\\NVC"))

    def test_an_account_made_by_the_group_is_refused_once_out_of_it(self):
        self.turn_on()
        with mock.patch.object(winauth, "logon", return_value=_identity()):
            self.client.post("/login", data={"username": "CORP\\nva", "password": "x"})
        self.client.post("/logout")
        with mock.patch.object(winauth, "logon", return_value=_identity(groups=())):
            html = self.client.post("/login", data={"username": "CORP\\nva", "password": "x"}).get_data(as_text=True)
        self.assertIn("isn&#39;t a member", html)

    def test_listed_account_deactivated_is_refused(self):
        self.turn_on(group="")
        self.add_ad()
        conn = get_connection()
        conn.execute("UPDATE accounts SET is_active = 0 WHERE username_norm = 'CORP\\NVB'")
        conn.commit()
        conn.close()
        self.client.post("/logout")
        with mock.patch.object(winauth, "logon", return_value=_identity("NVB", groups=(), sid="S-1-5-21-9-9-9-2000")):
            html = self.client.post("/login", data={"username": "CORP\\nvb", "password": "x"}).get_data(as_text=True)
        self.assertIn("deactivated", html)

    def test_add_refuses_a_bad_name_and_one_ad_doesnt_know(self):
        self.turn_on(group="")
        self.login_local()
        html = self.client.post("/settings/users/accounts/add", data={
            "sign_in": "ad", "username": "a b@x", "role_id": _role_id("Viewer")}, follow_redirects=True).get_data(as_text=True)
        self.assertIn("DOMAIN\\username", html)
        with mock.patch.object(winauth, "user_sid", side_effect=winauth.AuthError("AD account not found: CORP\\X")):
            html = self.client.post("/settings/users/accounts/add", data={
                "sign_in": "ad", "username": "corp\\x", "role_id": _role_id("Viewer")}, follow_redirects=True).get_data(as_text=True)
        self.assertIn("AD account not found", html)
        self.assertIsNone(_account("CORP\\X"))

    def test_plain_name_takes_the_default_domain(self):
        self.turn_on(group="")
        self.add_ad("nvb")
        self.assertIsNotNone(_account("CORP\\NVB"))

    def test_switching_an_account_both_ways(self):
        self.turn_on(group="")
        create_account("staff", "staffpass1", _role_id("Viewer"))
        self.login_local()
        acc = _account("staff")
        with mock.patch.object(winauth, "user_sid", return_value="S-1-5-21-9-9-9-4000"):
            self.client.post(f"/settings/users/accounts/{acc['id']}/sign-in", data={"sign_in": "ad", "ad_name": "corp\\nvd"})
        now = _account("CORP\\NVD")
        self.assertEqual((now["id"], now["auth_source"], now["ad_listed"], now["ad_sid"]),
                         (acc["id"], "ad", 1, "S-1-5-21-9-9-9-4000"))
        self.client.post(f"/settings/users/accounts/{acc['id']}/sign-in", data={"sign_in": "local", "password": "newpass123"})
        back = _account("CORP\\NVD")
        self.assertEqual((back["auth_source"], back["ad_listed"], back["ad_sid"]), ("local", 0, None))
        self.assertTrue(verify_password("newpass123", back["password_hash"]))

    def test_the_last_local_admin_stays_local(self):
        self.turn_on(group="")
        self.login_local()
        acc = _account("admin")
        with mock.patch.object(winauth, "user_sid", return_value="S-1-5-21-9-9-9-5000"):
            html = self.client.post(f"/settings/users/accounts/{acc['id']}/sign-in", data={
                "sign_in": "ad", "ad_name": "corp\\boss"}, follow_redirects=True).get_data(as_text=True)
        self.assertIn("keep one active Admin", html)
        self.assertEqual(_account("admin")["auth_source"], "local")

    def test_off_a_domain_the_name_is_kept_unchecked_with_a_note(self):
        self.turn_on(group="")
        self.login_local()
        with mock.patch.object(winauth, "on_domain", return_value=False):
            html = self.client.post("/settings/users/accounts/add", data={
                "sign_in": "ad", "username": "corp\\nve", "role_id": _role_id("Viewer")},
                follow_redirects=True).get_data(as_text=True)
        self.assertIn("isn&#39;t on a domain", html)
        self.assertIsNone(_account("CORP\\NVE")["ad_sid"])

    def test_settings_panel_saves_and_checks_the_group(self):
        self.login_local()
        html = self.client.get("/settings/users/").get_data(as_text=True)
        self.assertIn("AD sign-in", html)
        resp = self.client.post("/settings/users/ad", data={"ad_enabled": "1", "ad_group": "No Such Group 12345",
                                                             "ad_domain": "corp"}, follow_redirects=True)
        self.assertIn("AD group not found", resp.get_data(as_text=True))
        resp = self.client.post("/settings/users/ad", data={"ad_enabled": "1", "ad_group": "Everyone", "ad_domain": "corp",
                                                             "ad_default_role": str(_role_id("Viewer"))},
                                follow_redirects=True)
        self.assertIn("AD sign-in saved", resp.get_data(as_text=True))
        from app.auth import ad_settings
        self.assertEqual((ad_settings()["enabled"], ad_settings()["domain"]), (True, "CORP"))

    def test_domain_field_takes_the_domain_alone(self):
        self.login_local()
        resp = self.client.post("/settings/users/ad", data={"ad_enabled": "1", "ad_domain": "CONTOSO\\99990001"},
                                follow_redirects=True)
        self.assertIn("domain name alone", resp.get_data(as_text=True))
        from app.auth import ad_settings
        self.assertNotIn("\\", ad_settings()["domain"])
        # a whole account saved there by an older version: only its domain is used
        set_setting("ad_domain", "contoso\\99990001")
        self.assertEqual(ad_settings()["domain"], "CONTOSO")
        set_setting("ad_enabled", "1")
        self.client.post("/logout")
        html = self.client.get("/login?form=1").get_data(as_text=True)
        self.assertIn("CONTOSO\\username", html)
        self.assertNotIn("99990001", html)

    def test_an_unexpected_error_in_ad_sign_in_lands_on_the_form(self):
        self.turn_on(group="")
        with mock.patch.object(winauth, "logon", return_value=_identity()), \
                mock.patch("app.routes.auth.sign_in_ad", side_effect=RuntimeError("boom")), \
                self.assertLogs(level="ERROR"):
            resp = self.client.post("/login?form=1", data={"username": "corp\\nva", "password": "x"})
        self.assertEqual(resp.status_code, 200)
        self.assertIn("failed on the server", resp.get_data(as_text=True))

    def test_logout_doesnt_sign_straight_back_in(self):
        self.turn_on()
        self.login_local()
        self.client.post("/logout")
        resp = self.client.get("/login")
        self.assertEqual(resp.status_code, 200)  # the form, not /sso

    def test_split_name(self):
        self.assertEqual(winauth.split_name("corp\\nva", "X"), ("corp", "nva"))
        self.assertEqual(winauth.split_name("nva@corp.local", "X"), ("", "nva@corp.local"))
        self.assertEqual(winauth.split_name(" nva ", "CORP"), ("CORP", "nva"))


@unittest.skipUnless(winauth.available(), "Windows + pywin32 only")
class WindowsSignInTests(AdLoginBase):
    """A real Negotiate handshake: Windows' own SSPI client (this PC's
    logged-on user) against /sso - what a browser does on a domain PC."""

    def handshake(self, client, next_url="/"):
        import sspi

        resp = client.get(f"/sso?next={next_url}", environ_base={"REMOTE_PORT": "50001"})
        self.assertEqual(resp.status_code, 401)
        self.assertEqual(resp.headers["WWW-Authenticate"], "Negotiate")
        auth = sspi.ClientAuth("Negotiate")
        data = None
        for _ in range(5):
            _err, out = auth.authorize(data)
            token = base64.b64encode(out[0].Buffer).decode()
            resp = client.get(f"/sso?next={next_url}", headers={"Authorization": f"Negotiate {token}"},
                              environ_base={"REMOTE_PORT": "50001"})
            if resp.status_code != 401:
                return resp
            data = base64.b64decode(resp.headers["WWW-Authenticate"].split(" ", 1)[1])
        self.fail("handshake didn't finish")

    def test_windows_sign_in_end_to_end(self):
        self.turn_on(group="Everyone")
        resp = self.client.get("/login?next=/lookup/")
        self.assertEqual(resp.status_code, 200)  # the form; Windows sign-in only through its link
        resp = self.handshake(self.client, "/lookup/")
        self.assertEqual((resp.status_code, resp.headers["Location"]), (302, "/lookup/"))
        me = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".upper()
        acc = _account(me)
        self.assertIsNotNone(acc, me)
        self.assertEqual(acc["auth_source"], "ad")
        self.assertEqual(self.client.get("/").status_code, 200)

    def test_windows_sign_in_with_the_defaults_makes_a_viewer(self):
        resp = self.handshake(self.client, "/lookup/")
        self.assertEqual((resp.status_code, resp.headers["Location"]), (302, "/lookup/"))
        me = f"{os.environ.get('USERDOMAIN', '')}\\{os.environ.get('USERNAME', '')}".upper()
        self.assertEqual(_account(me)["role_name"], "Viewer")

    def test_windows_sign_in_not_in_the_group(self):
        self.turn_on(group="Guests")  # this PC's user isn't a Guest
        resp = self.handshake(self.client)
        self.assertIn("form=1", resp.headers["Location"])
        html = self.client.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn("isn&#39;t a member of Guests", html)

    def test_an_unexpected_error_after_the_handshake_lands_on_the_form(self):
        # the server's 500 at /sso (user's AM2.jpg): now logged, and the form instead
        self.turn_on()
        with mock.patch("app.routes.auth.sign_in_ad", side_effect=RuntimeError("boom")), \
                self.assertLogs(level="ERROR") as logs:
            resp = self.handshake(self.client)
        self.assertEqual(resp.status_code, 302)
        self.assertIn("form=1", resp.headers["Location"])
        self.assertIn("boom", "\n".join(logs.output))
        html = self.client.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn("failed on the server", html)

    def test_a_windows_error_reading_the_user_is_not_a_500(self):
        import pywintypes

        self.turn_on()
        with mock.patch.object(winauth, "_identity_from_token",
                               side_effect=pywintypes.error(1332, "LookupAccountSid", "No mapping")):
            resp = self.handshake(self.client)
        self.assertIn("form=1", resp.headers["Location"])
        html = self.client.get(resp.headers["Location"]).get_data(as_text=True)
        self.assertIn("Windows sign-in failed: No mapping", html)

    def test_a_browser_that_cant_lands_on_the_form(self):
        self.turn_on()
        resp = self.client.get("/sso?next=/")
        self.assertEqual(resp.status_code, 401)
        self.assertRegex(resp.get_data(as_text=True), re.escape("/login?next=/&amp;form=1"))
        resp = self.client.get("/sso", headers={"Authorization": "Negotiate !!notbase64"})
        self.assertIn("form=1", resp.headers["Location"])


if __name__ == "__main__":
    unittest.main()
