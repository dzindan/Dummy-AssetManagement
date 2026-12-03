"""CSRF protection: every POST (form or fetch) must carry this session's
secret token, so a page on another site can't make a signed-in user's
browser change anything here.

The token lives in the (signed) session cookie; static/csrf.js reads it
from <meta name="csrf-token"> and adds it to every POST form (a hidden
csrf_token field, also for forms built and .submit()ted by script) and to
every same-site fetch() (an X-CSRF-Token header) - so no template has to
remember a hidden field.
"""

from __future__ import annotations

import hmac
import secrets

from flask import jsonify, redirect, render_template_string, request, session, url_for

SAFE_METHODS = {"GET", "HEAD", "OPTIONS", "TRACE"}
SESSION_KEY = "_csrf"
FIELD = "csrf_token"
HEADER = "X-CSRF-Token"

_REFUSED_PAGE = """<!doctype html><html><head><meta charset="utf-8"><title>Please try again</title>
<style>body{font-family:sans-serif;max-width:640px;margin:3rem auto;padding:0 1rem;line-height:1.5}</style>
</head><body><h1>Please try again</h1>
<p>This page was open from before you signed in again (or before the app was updated), so that last
action wasn't done. <a href="{{ back }}">Go back</a>, reload the page and try again.</p></body></html>"""


def csrf_token() -> str:
    token = session.get(SESSION_KEY)
    if not token:
        token = secrets.token_urlsafe(32)
        session[SESSION_KEY] = token
    return token


def _sent_token() -> str:
    sent = request.headers.get(HEADER, "")
    if not sent and request.mimetype in ("application/x-www-form-urlencoded", "multipart/form-data"):
        sent = request.form.get(FIELD, "")
    return sent


def register_csrf(app) -> None:
    """Call from create_app() after register_auth (the login check answers
    an expired session first, with its own redirect / 401)."""
    app.jinja_env.globals["csrf_token"] = csrf_token

    @app.before_request
    def _check_csrf():
        if not app.config.get("CSRF_ENABLED", True) or request.method in SAFE_METHODS:
            return None
        if request.endpoint is None:
            return None  # 404 / 405 anyway
        expected = session.get(SESSION_KEY, "")
        # A stale page of THIS app in this browser (left open overnight): only when the POST says it comes from
        # this app's own page (Origin / Referer = this host and port - another app on 127.0.0.1 sends the cookie
        # too) and nobody is signed in. Nothing is written to a session the browser didn't send (review
        # 2026-12-02).
        from urllib.parse import urlparse

        from .auth import session_account

        came = bool(request.cookies.get(app.config["SESSION_COOKIE_NAME"]))
        origin = request.headers.get("Origin") or ""
        source = (origin if origin and origin != "null" else request.headers.get("Referer")) or ""
        own_page = bool(source) and urlparse(source).netloc == request.host
        token_ok = bool(expected and _sent_token() and hmac.compare_digest(str(_sent_token()), str(expected)))
        signed_in = not token_ok and session_account() is not None
        if (not token_ok and own_page and came and not signed_in and _sent_token()
                and request.endpoint == "auth.login" and request.form.get("username")):
            # an old login form (it sent a token, just an old one): the form again with a fresh token
            from flask import flash
            flash("The page was out of date - sign in again.", "error")
            return redirect(url_for("auth.login", form=1, next=request.form.get("next", "")))
        if not token_ok and own_page and came and signed_in and request.endpoint == "auth.login":
            return redirect(url_for("auth.login", next=request.form.get("next", "")))
        if not token_ok and own_page and request.endpoint in ("auth.logout", "auth.switch_user"):
            # signed out already (a permanent session's cookie is gone when it expires), or a tab older than the
            # last sign-in (review 2026-12-03): the form - what the view would do, without the token it no longer has
            if came:
                session.clear()
                session["sso_tried"] = True
            resp = redirect(url_for("auth.login", form=1))
            if request.endpoint == "auth.logout":  # leaving the PC: the remembered names go too
                from .routes.auth import RECENT_COOKIE
                resp.delete_cookie(RECENT_COOKIE)
            return resp
        sent = _sent_token()
        if expected and sent and hmac.compare_digest(str(sent), str(expected)):
            return None
        app.logger.warning("CSRF token missing/wrong: %s %s from %s", request.method, request.path,
                           request.remote_addr)
        if request.is_json or request.headers.get("X-Requested-With") == "fetch" or request.headers.get(HEADER):
            return jsonify({"error": "This page is out of date - reload it and try again."}), 400
        back = request.referrer or "/"
        if not back.startswith(request.host_url):
            back = "/"
        return render_template_string(_REFUSED_PAGE, back=back), 400
