"""A link that only a person follows.

What is pinned here:

  * the address is never in the page - a bot that opens the link is given a
    blank page with no address, no name and no clue in it;
  * the question is the app's own question, asked with the panel's keys and
    checked by the server's own ``check_person`` - a link is exactly as hard
    to follow as the app is to open;
  * only a good answer is told where the link goes, and a refusal is told
    nothing (it carries no address at all);
  * a link is a token, so it cannot be guessed; it lives in the panel's store,
    so it survives a restart, and it can be deleted, at which point it leads
    nowhere;
  * every visit is counted, people and bots separately, so the operator can
    see a link being tried and not followed.

Run with: python tests/test_redirects.py
"""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# The profiles, the state and the panel's store all go to a scratch folder,
# because all three are read at import time.
scratch = tempfile.mkdtemp(prefix="icloud-links-")
os.environ["ICLOUD_PROFILES"] = os.path.join(scratch, "visitors")
os.environ["ICLOUD_STATE"] = os.path.join(scratch, "state")
os.environ["ICLOUD_ADMIN_STORE"] = os.path.join(scratch, "admin.json")
os.environ.pop("ICLOUD_ADMIN_TOKEN", None)
os.environ.pop("ICLOUD_RECAPTCHA_SITE_KEY", None)
os.environ.pop("ICLOUD_RECAPTCHA_SECRET", None)
os.environ.pop("ICLOUD_TURNSTILE_SITE_KEY", None)
os.environ.pop("ICLOUD_TURNSTILE_SECRET", None)

from starlette.requests import Request  # noqa: E402

import admin  # noqa: E402
import redirects  # noqa: E402
import server  # noqa: E402

passed = 0
failed = 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}  {detail}")


def make_request(method="GET", path="/r/x", body=None, headers=None,
                 cookies=None):
    payload = b"" if body is None else json.dumps(body).encode()
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": payload, "more_body": False}

    rows = []
    for name, value in (headers or {}).items():
        rows.append((name.lower().encode(), str(value).encode()))
    for name, value in (cookies or {}).items():
        rows.append((b"cookie", f"{name}={value}".encode()))
    scope = {"type": "http", "method": method, "path": path,
             "headers": rows, "query_string": b"",
             "client": ("203.0.113.9", 5000)}
    return Request(scope, receive)


def route(path, method="GET"):
    for row in server.app.routes:
        if getattr(row, "path", "") == path and method in getattr(row, "methods", set()):
            return row.endpoint
    raise KeyError(path)


def panel_route(path, method="GET"):
    import re
    for row in admin.ROUTER.routes:
        if method not in getattr(row, "methods", set()):
            continue
        pattern = getattr(row, "path", "")
        if pattern == path:
            return row.endpoint
        if re.fullmatch(re.sub(r"\{[^/}]+\}", "[^/]+", pattern), path):
            return row.endpoint
    raise KeyError(path)


def as_json(answer):
    if isinstance(answer, dict):
        return answer
    try:
        return json.loads(bytes(answer.body).decode("utf-8"))
    except Exception:
        return {}


def status_of(answer):
    return getattr(answer, "status_code", 200)


def body_of(answer):
    try:
        return bytes(answer.body).decode("utf-8")
    except Exception:
        return ""


async def main():
    admin.STORE = admin.Store(Path(scratch) / "panel.json")
    store = admin.STORE
    store.set_token("the-secret")
    admin_cookie = {admin.ADMIN_COOKIE: "the-secret"}

    # ---- what an address may be ------------------------------------------
    check("an https address is an address",
          redirects.clean_target("https://example.com/a?b=c#d")
          == "https://example.com/a?b=c#d")
    check("...and so is an http one",
          redirects.clean_target("http://example.com") == "http://example.com")
    check("...and the spaces around it are not",
          redirects.clean_target("  https://example.com  ") == "https://example.com")
    for bad in ("", "   ", "example.com", "javascript:alert(1)",
                "JavaScript:alert(1)", "data:text/html,hi", "ftp://example.com",
                "https://", "https://example.com/a b", "https://example.com/\npath"):
        check(f"a link cannot point at {bad!r}", redirects.clean_target(bad) == "", bad)
    check("...and an address that is too long is refused",
          redirects.clean_target("https://example.com/" + "a" * 4000) == "")

    # ---- a link is a token ------------------------------------------------
    made = redirects.create(store, "https://example.com/thank-you",
                            label="  the campaign  ")
    token = made["token"]
    check("a link is made", redirects.TOKEN.match(token) is not None, token)
    check("...and it is long enough not to be guessed", len(token) >= 16, token)
    check("...and it says where it goes", made["target"] == "https://example.com/thank-you")
    check("...and its name is trimmed", made["label"] == "the campaign", made["label"])
    check("...and it has not been followed yet",
          made["uses"] == 0 and made["refused"] == 0)
    check("...and its path is the token under /r/", made["path"] == f"/r/{token}")

    other = redirects.create(store, "https://example.org/other")
    check("two links are not the same link", other["token"] != token)

    check("the list has both", len(redirects.links(store)) == 2)
    check("...newest first", redirects.links(store)[0]["token"] == other["token"])
    check("a link is found by its token",
          (redirects.get(store, token) or {}).get("target") == "https://example.com/thank-you")
    check("...and a token that is not one is not a link",
          redirects.get(store, "../../etc/passwd") is None and
          redirects.get(store, "short") is None and
          redirects.get(store, "a" * 16) is None)

    refused = redirects.create(store, "not an address") if False else None
    try:
        redirects.create(store, "javascript:alert(1)")
        bad_made = True
    except ValueError as exc:
        bad_made = "http" in str(exc) and "https" in str(exc)
    check("a link cannot be made out of something that is not an address",
          bad_made, refused)

    # ---- the page --------------------------------------------------------
    store.set_recaptcha(site_key="6Lf9FDUuAAAAAB6zPOs50VciqI8vH0n2CopPuFG9",
                        secret="a-secret", asked=True, min_score=0.5,
                        kind="invisible")
    said = server.challenge_settings()
    page = redirects.page(token, said)

    check("the page carries the question, and not the address",
          "https://example.com/thank-you" not in page, page[:0])
    check("...it is the site's key, which is public", said["site_key"] in page)
    check("...and the action the question is asked under",
          'content="start"' in page)
    check("...and its provider", 'content="recaptcha"' in page)
    check("...and the answer goes back to this link's own check",
          f"/r/{token}/check" in page)
    check("...and the page may fetch the widget, and nothing else",
          "https://www.google.com/recaptcha/" in page and
          "connect-src 'self'" in page and "base-uri 'none'" in page)
    check("...and it is not for a search engine to read",
          "noindex" in page)
    check("...and there is nothing to read: it is blank",
          "<body class=\"invisible\">" in page and
          "<h1" not in page and "<p>" not in page)

    # The checkbox kind is the one thing that has to be looked at, so it is
    # drawn in the middle of the page rather than in a corner.
    store.set_recaptcha(kind="checkbox")
    boxed = redirects.page(token, server.challenge_settings())
    check("a checkbox question is drawn where it can be seen",
          "<body class=\"asking\">" in boxed and
          '<div id="icloud-link-gate"></div>' in boxed)
    store.set_recaptcha(kind="invisible")

    # ---- the link, as a browser asks for it ------------------------------
    with_question = await route("/r/{token}")(token, make_request(path=f"/r/{token}"))
    check("a link with a question in front of it is a page, not a redirect",
          status_of(with_question) == 200, status_of(with_question))
    check("...a blank page", "https://example.com/thank-you" not in body_of(with_question))
    check("...that may not be cached", "no-store" in str(with_question.headers))

    missing = await route("/r/{token}")("a" * 16,
                                        make_request(path="/r/" + "a" * 16))
    check("a link that is not a link leads nowhere",
          status_of(missing) == 404 and
          "location" not in {k.lower() for k in missing.headers},
          (status_of(missing), dict(missing.headers)))
    check("...and says nothing about it", "example" not in body_of(missing))

    # ---- an answer, checked ----------------------------------------------
    real_check = server.check_person

    async def a_person(request):
        return {"ok": True, "said": "a person"}

    async def a_bot(request):
        return {"ok": False, "said": "the score is too low", "reason": "score"}

    async def a_bad_moment(request):
        return {"ok": False, "said": "timeout-or-duplicate", "retry": True}

    check_endpoint = route("/r/{token}/check")

    server.check_person = a_person
    good = await check_endpoint(token, make_request(path=f"/r/{token}/check",
                                                    headers={"x-icloud-challenge": "a-token"}))
    good_data = as_json(good)
    check("a person is told where the link goes",
          status_of(good) == 200 and good_data.get("ok") is True and
          good_data.get("go") == "https://example.com/thank-you", good_data)
    check("...and the visit is counted as a person",
          (redirects.get(store, token) or {}).get("uses") == 1,
          redirects.get(store, token))
    check("...and it may not be cached", "no-store" in str(good.headers))

    server.check_person = a_bot
    bad = await check_endpoint(token, make_request(path=f"/r/{token}/check"))
    bad_data = as_json(bad)
    check("a bot is told nothing at all",
          status_of(bad) == 200 and bad_data.get("ok") is False and
          "go" not in bad_data, bad_data)
    check("...and is not told the address anywhere in the answer",
          "example.com" not in json.dumps(bad_data), bad_data)
    check("...and the refusal is counted", (redirects.get(store, token) or {}).get("refused") >= 1,
          redirects.get(store, token))

    server.check_person = a_bad_moment
    retry = as_json(await check_endpoint(token, make_request(path=f"/r/{token}/check")))
    check("the widget's own bad moment is worth asking again, once",
          retry.get("retry") is True and retry.get("ok") is False and
          "go" not in retry, retry)
    server.check_person = real_check

    gone_check = await check_endpoint("a" * 16, make_request(path="/r/" + "a" * 16 + "/check"))
    check("a link that has been deleted has nothing to check",
          status_of(gone_check) == 404 and "go" not in as_json(gone_check))

    # ---- with no question to ask -----------------------------------------
    store.set_recaptcha(site_key="", secret="", asked=False)
    store.set_turnstile(site_key="", secret="", asked=False)
    open_link = await route("/r/{token}")(token, make_request(path=f"/r/{token}"))
    check("with no question there is nothing in front of the link",
          status_of(open_link) == 302, status_of(open_link))
    check("...and it does what it says", open_link.headers.get("location")
          == "https://example.com/thank-you", dict(open_link.headers))

    # ---- the panel's own room --------------------------------------------
    store.set_recaptcha(site_key="6Lf9FDUuAAAAAB6zPOs50VciqI8vH0n2CopPuFG9",
                        secret="a-secret", asked=True)

    listing = as_json(await panel_route("/admin/api/redirects")(
        make_request("GET", "/admin/api/redirects", cookies=admin_cookie)))
    check("the panel can list the links", len(listing.get("links") or []) == 2, listing)
    check("...and is told whether there is a question", listing.get("asked") is True)

    denied = await panel_route("/admin/api/redirects")(
        make_request("GET", "/admin/api/redirects"))
    check("the links are the admin's", status_of(denied) == 403, status_of(denied))

    made_by_panel = as_json(await panel_route("/admin/api/redirects", "POST")(
        make_request("POST", "/admin/api/redirects",
                     {"target": "https://example.net/x", "label": "from the panel"},
                     cookies=admin_cookie)))
    fresh = (made_by_panel.get("link") or {}).get("token")
    check("the panel can make a link", bool(fresh) and
          (made_by_panel.get("link") or {}).get("target") == "https://example.net/x",
          made_by_panel)
    check("...and it is a link the server already knows",
          redirects.get(store, fresh) is not None)

    wrong = as_json(await panel_route("/admin/api/redirects", "POST")(
        make_request("POST", "/admin/api/redirects",
                     {"target": "javascript:alert(1)"}, cookies=admin_cookie)))
    check("the panel will not make a link out of a hole",
          "http" in str(wrong.get("error")), wrong)

    unknown = await panel_route("/admin/api/redirects/{token}", "DELETE")(
        "b" * 16, make_request("DELETE", "/admin/api/redirects/" + "b" * 16,
                               cookies=admin_cookie))
    check("deleting a link that is not there is a 404",
          status_of(unknown) == 404, status_of(unknown))

    dropped = as_json(await panel_route("/admin/api/redirects/{token}", "DELETE")(
        fresh, make_request("DELETE", "/admin/api/redirects/" + fresh,
                            cookies=admin_cookie)))
    check("the panel can delete a link", dropped.get("ok") is True, dropped)
    check("...and it leads nowhere at once",
          redirects.get(store, fresh) is None)
    check("...and a page for it is a 404",
          status_of(await route("/r/{token}")(fresh, make_request())) == 404)

    # ---- it is kept ------------------------------------------------------
    again = admin.Store(Path(scratch) / "panel.json")
    check("a link survives a restart",
          (redirects.get(again, token) or {}).get("target")
          == "https://example.com/thank-you", redirects.get(again, token))
    check("...with what has been counted on it",
          (redirects.get(again, token) or {}).get("uses") == 1,
          redirects.get(again, token))

    # A bot that hammers a link must not hammer the disk with it: the count
    # is kept, and written down every few.
    for _ in range(6):
        redirects.note_use(store, token, False)
    kept = admin.Store(Path(scratch) / "panel.json")
    check("a bot's visits are counted, and written down in the end",
          (redirects.get(kept, token) or {}).get("refused", 0) >= 5,
          redirects.get(kept, token))

    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
