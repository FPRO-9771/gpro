"""Sign in with fpro.team: a file to copy into another of the team's Flask
sites, as it is. How to use it is docs/sign-on.md in the fpro-website project,
where this file is kept and tested. It needs only Flask and a secret key.

    from fpro_sign_in import current_person, fpro_sign_in, sign_in_required
    app.register_blueprint(fpro_sign_in)

    /sign-in          sends the person to fpro.team
    /sign-in/return   where they come back to
    /sign-out         signs them out, there too

current_person() is None or a dict: `id` (never changes, so keep your own
records by it), `name`, `kind` ("student" or "adult"), `admin`, and `orgs`,
such as {"fpro": {"part": "coach", "teams": ["build"]}}.

After a while fpro.team is asked again whether they are still signed in there.
Usually their browser goes there and back, which they do not notice. A site
used where the signal is bad sets app.config["FPRO_ASK_QUIETLY"] = True: this
server then asks by itself, and they stay signed in while fpro.team cannot be
reached. They stay for Flask's PERMANENT_SESSION_LIFETIME, so set that too.

For a program that works for someone when no browser is open, such as Claude:
lasting_pass() is a pass to keep for the person who is signed in, and
person_with(pass) says who they are now.
"""

import base64
import hashlib
import json
import secrets
import time
from functools import wraps
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from flask import Blueprint, current_app, redirect, request, session, url_for
from itsdangerous import BadData, URLSafeTimedSerializer
from markupsafe import escape

# After this long they are quietly asked for again: they notice nothing while
# they are signed in at fpro.team, and someone who was switched off is out.
GOOD_FOR = 12 * 60 * 60  # seconds
# With FPRO_ASK_QUIETLY:
ASK_EVERY = 60 * 60      # seconds
TRY_AGAIN = 5 * 60       # seconds, when fpro.team could not be reached

# How long someone may take to sign in and still land on the page they wanted
ASKED_FOR = 60 * 60      # seconds

fpro_sign_in = Blueprint("fpro_sign_in", __name__)


def current_person() -> dict | None:
    kept = session.get("fpro_person")
    if not kept:
        return None
    if current_app.config.get("FPRO_ASK_QUIETLY"):
        return kept["person"] if time.time() < kept["ask_at"] else _ask_quietly(kept)
    return kept["person"] if time.time() - kept["at"] < GOOD_FOR else None


def lasting_pass() -> str:
    """A pass for whoever is signed in that signing out does not end. Raises
    OSError when fpro.team gives none."""
    return _ask("/sso/still", 10, lasting="1",
                **{"pass": session["fpro_person"]["pass"]})["pass"]


def person_with(ticket: str) -> tuple[dict, str] | None:
    """Who has this pass, and a new one to keep in its place; or None once
    they are switched off. Raises OSError or ValueError when fpro.team gives
    no answer, which is not a no."""
    try:
        person = _ask("/sso/still", 10, **{"pass": ticket})
    except HTTPError as problem:
        if problem.code == 403:
            return None
        raise
    return person, person.pop("pass")


def sign_in_required(view):
    """Put under the route line of a page only people on the list may open."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_person() is None:
            return redirect(url_for("fpro_sign_in.sign_in", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)
    return wrapped


@fpro_sign_in.get("/sign-in")
def sign_in():
    # A state that says it is the second try, in case the first was forgotten
    state = ("again." if request.args.get("again") else "") + secrets.token_urlsafe(16)
    secret = secrets.token_urlsafe(48)
    digest = hashlib.sha256(secret.encode()).digest()
    response = redirect(_fpro("/sso/authorize?") + urlencode({
        "redirect_uri": _return_address(), "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode()}))
    # Each try has a cookie of its own, not a place in the session: someone may
    # have two tabs open, and a page working in one of them saves the session
    # while the other is on its way.
    asked = {"secret": secret, "next": _own_page(request.args.get("next"))}
    response.set_cookie(_cookie_of(state), _signer(state).dumps(asked), max_age=ASKED_FOR,
                        httponly=True, samesite="Lax", secure=request.is_secure)
    return response


@fpro_sign_in.get("/sign-in/return")
def sign_in_return():
    state = request.args.get("state", "")
    asked = _asked(state)
    if not asked and current_person():  # signed in already, from another tab
        return redirect("/")
    if not asked and state.startswith("again."):  # twice: asking again would never end
        return _sorry("Your browser forgot that you were signing in. Allow cookies for this "
                      "site, or open it in Safari or Chrome instead of inside another app.", 400)
    if not asked:  # too old, or not asked for: ask afresh
        return redirect(url_for("fpro_sign_in.sign_in", again=1))
    try:
        person = _ask("/sso/person", 10, code=request.args.get("code", ""),
                      code_verifier=asked["secret"], redirect_uri=_return_address())
    except (OSError, ValueError):
        current_app.logger.exception("fpro.team did not say who this is")
        return _sorry("Signing in did not work this time. It is not something you did.", 503,
                      asked["next"])
    _keep(person)
    response = redirect(asked["next"])
    response.delete_cookie(_cookie_of(state))
    return response


@fpro_sign_in.get("/sign-out")
def sign_out():
    session.pop("fpro_person", None)
    return redirect(_fpro("/sso/sign-out?") + urlencode({"redirect_uri": _return_address()}))


def _cookie_of(state: str) -> str:
    return "fpro_asked_" + hashlib.sha256(state.encode()).hexdigest()[:16]


def _signer(state: str) -> URLSafeTimedSerializer:
    return URLSafeTimedSerializer(current_app.secret_key, salt=f"fpro-asked-{state}")


def _asked(state: str) -> dict | None:
    """What this browser was doing when it was sent to fpro.team with `state`."""
    try:
        return _signer(state).loads(request.cookies.get(_cookie_of(state), ""), max_age=ASKED_FOR)
    except BadData:
        return None


def _ask(path: str, timeout: int, **form) -> dict:
    """What fpro.team answers. Raises HTTPError when that is no, and another
    OSError or a ValueError when there is no proper answer."""
    question = Request(_fpro(path), data=urlencode(form).encode())
    try:
        with urlopen(question, timeout=timeout) as reply:
            return json.load(reply)
    except HTTPException as broken:  # the answer stopped half way
        raise ConnectionError("The answer broke off") from broken


def _keep(person: dict) -> None:
    ticket = person.pop("pass", "")  # shown to fpro.team to ask again
    now = time.time()
    session["fpro_person"] = {"person": person, "pass": ticket, "at": now,
                              "ask_at": now + ASK_EVERY}
    # Kept after the browser is closed only by a site that asks quietly
    session.permanent = bool(current_app.config.get("FPRO_ASK_QUIETLY"))


def _ask_quietly(kept: dict) -> dict | None:
    """Who they are now, or None once they are signed out at fpro.team or
    switched off. No answer is not a no: they stay, and it is tried again."""
    try:
        _keep(_ask("/sso/still", 3, **{"pass": kept["pass"]}))
    except (OSError, ValueError) as problem:
        if isinstance(problem, HTTPError) and problem.code == 403:
            session.pop("fpro_person")
            return None
        session["fpro_person"] = {**kept, "ask_at": time.time() + TRY_AGAIN}
    return session["fpro_person"]["person"]


def _sorry(words: str, status: int, next_page: str = "/"):
    """A page that needs nothing from the site it is copied into. `words` are
    ours, never something that was sent to us."""
    again = url_for("fpro_sign_in.sign_in", next=next_page)
    return (f'<!doctype html><html lang="en"><meta name="viewport" content="width=device-width">'
            f"<title>Not signed in</title><h1>You are not signed in yet</h1><p>{words}</p>"
            f'<p><a href="{escape(again)}">Try again</a></p></html>'), status


def _fpro(path: str) -> str:
    return current_app.config.get("FPRO_URL", "https://fpro.team") + path


def _return_address() -> str:
    return url_for("fpro_sign_in.sign_in_return", _external=True)


def _own_page(target: str | None) -> str:
    """Only ever a page of this site, never the address of another."""
    ok = target and target.startswith("/") and not target.startswith(("//", "/\\"))
    return target if ok else "/"
