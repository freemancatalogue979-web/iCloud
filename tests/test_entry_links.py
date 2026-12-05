"""The names in the address that open the app, and the panel's list of them.

Any path on the operator's address opens the launcher - that is the server's
doing, and ``tests/test_sync.py`` is where it is tested. This is the panel's
half of it: what a name may be, which names are written down, and the one
switch a name has - a stopped name is the only path on the address that opens
nothing at all.

The tests call the panel the way the server calls it, and the module under it
directly, so what is tested is the rule and not the plumbing.
"""

import asyncio
import json
import re
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from fastapi import Request

import admin
import entries

passed = 0
failed = 0


def check(name, cond, detail=None):
    global passed, failed
    if cond:
        passed += 1
        print(f"ok   {name}")
    else:
        failed += 1
        print(f"FAIL {name}", detail if detail is not None else "")


def endpoint(path, method="GET"):
    """The function behind one of the panel's routes."""
    for route in admin.ROUTER.routes:
        if method not in getattr(route, "methods", set()):
            continue
        pattern = getattr(route, "path", "")
        if pattern == path:
            return route.endpoint
        filled = re.sub(r"\{[^/}]+\}", "[^/]+", pattern)
        if re.fullmatch(filled, path):
            return route.endpoint
    raise KeyError(path)


def make_request(method="GET", path="/admin/api/links", body=None, token=""):
    """A request the way the server hands one over."""
    payload = b"" if body is None else json.dumps(body).encode()
    sent = {"done": False}

    async def receive():
        if sent["done"]:
            return {"type": "http.disconnect"}
        sent["done"] = True
        return {"type": "http.request", "body": payload, "more_body": False}

    headers = []
    if token:
        headers.append((b"cookie", f"{admin.ADMIN_COOKIE}={token}".encode()))
    scope = {"type": "http", "method": method, "path": path,
             "headers": headers, "query_string": b"",
             "client": ("203.0.113.9", 5000)}
    return Request(scope, receive)


def as_json(answer):
    if isinstance(answer, dict):
        return answer
    try:
        return json.loads(bytes(answer.body).decode("utf-8"))
    except Exception:
        return {}


def status_of(answer):
    return getattr(answer, "status_code", 200)


def refuses(value):
    """Did clean_name say no? What it said, or the name it kept."""
    try:
        return ("kept", entries.clean_name(value))
    except ValueError as exc:
        return ("said", str(exc))


async def main():
    scratch = Path(tempfile.mkdtemp())
    store = admin.Store(scratch / "panel.json")
    admin.STORE = store

    # ---- what a name may be ---------------------------------------------
    # A name is what goes after the operator's address, so it is a path
    # without its leading slash - and nothing else. The launcher is at "/",
    # so "/" is not a name: it is the app itself.
    check("a name is kept as it was given",
          entries.clean_name("mango") == "mango" and
          entries.clean_name("/mango") == "mango" and
          entries.clean_name("  mango/  ") == "mango")
    check("a deeper name is still one name",
          entries.clean_name("/summer/sale") == "summer/sale")
    check("...and a whole address is read for its path",
          entries.clean_name("https://your-domain.example/mango") == "mango" and
          entries.clean_name("https://your-domain.example/summer/sale?x=1")
          == "summer/sale")
    check("a name that ends in .html is a name",
          entries.clean_name("mango.html") == "mango.html")

    # The app's own rooms belong to the app: a name there would be a link
    # that is a 404.
    for bad in ("src", "src/9", "admin", "admin/api", "challenge", "r",
                "fonts", "start", "ws"):
        how, said = refuses(bad)
        check(f"/{bad} is the app's own, so it is not a name",
              how == "said" and "own" in said, said)
    # A name that ends like a file is a file somebody asked for.
    for bad in ("app.js", "style.css", "logo.png", "a/b.woff2", "x.json"):
        how, said = refuses(bad)
        check(f"/{bad} ends like a file, so it is not a name",
              how == "said" and "like a file" in said, said)

    # Nothing walks upwards, nothing has a space in it, and nothing is long
    # enough to be a paste of something else.
    for bad in ("", "   ", "/", "//", "a b", "a\tb", "../etc/passwd",
                "a/../../etc/passwd", "x" * 200):
        how, said = refuses(bad)
        check(f"{bad!r} is refused", how == "said", said)

    # ---- the list --------------------------------------------------------
    check("nothing is written down yet", entries.listed(store) == [],
          entries.listed(store))

    row = entries.make(store, "/mango", "the summer campaign")
    check("a name is written down",
          row["name"] == "mango" and row["path"] == "/mango" and
          row["open"] is True and row["label"] == "the summer campaign", row)
    check("...and is on the list", [one["path"] for one in entries.listed(store)]
          == ["/mango"], entries.listed(store))
    check("...and can be looked for by its path or its name",
          entries.get(store, "/mango")["name"] == "mango" and
          entries.get(store, "MANGO")["name"] == "mango")

    # The address on the internet is one address, whatever its capitals.
    entries.make(store, "Mango", "")
    check("a name is not doubled by its capitals",
          len(entries.listed(store)) == 1, entries.listed(store))
    check("...and the newer way of writing it is the one kept",
          entries.get(store, "mango")["name"] == "Mango",
          entries.get(store, "mango"))

    second = entries.make(store, "summer/sale", "")
    check("a second name is listed before the first",
          [one["path"] for one in entries.listed(store)] ==
          ["/summer/sale", "/Mango"], entries.listed(store))
    check("...and it is a deeper path", second["path"] == "/summer/sale", second)

    # The list outlives the process: it is in the panel's store, beside its
    # other settings.
    again = admin.Store(scratch / "panel.json")
    check("the names are still there after a restart",
          [one["path"] for one in entries.listed(again)] ==
          ["/summer/sale", "/Mango"], entries.listed(again))

    # ---- the one switch --------------------------------------------------
    stopped = entries.stop(store, "mango")
    check("a name can be stopped", stopped["open"] is False, stopped)
    check("...and a stopped name says so on the list",
          entries.get(store, "mango")["open"] is False)
    check("...and it is the path the server asks about",
          entries.stopped(store) == {"mango"}, entries.stopped(store))
    check("...and the others are not stopped",
          entries.key_for("/summer/sale") not in entries.stopped(store))
    resumed = entries.resume(store, "mango")
    check("a name can be let open again", resumed["open"] is True, resumed)
    check("...and then nothing is stopped", entries.stopped(store) == set(),
          entries.stopped(store))

    # ---- and forgetting is not stopping ---------------------------------
    # A name that is forgotten is a plain path again - which opens the app,
    # like any other path. That is the one thing that surprises, so it is
    # the thing the panel says out loud.
    entries.stop(store, "summer/sale")
    check("forgetting a name takes it off the list",
          entries.forget(store, "summer/sale") is True)
    check("...and a forgotten name is not stopped any more",
          entries.stopped(store) == set(), entries.stopped(store))
    check("...and there is nothing to find", entries.get(store, "summer/sale")
          is None)
    check("forgetting nothing is not a change",
          entries.forget(store, "never-made") is False)

    # A list nobody can read is a list nobody looks after.
    already = len(entries.listed(store))
    for i in range(entries.MAX_NAMES - already):
        entries.make(store, f"bulk{i}", "")
    check("the list has a size", len(entries.listed(store)) == entries.MAX_NAMES,
          len(entries.listed(store)))
    try:
        entries.make(store, "one-too-many", "")
        check("a full list refuses one more", False)
    except ValueError as exc:
        check("a full list refuses one more", "forget one first" in str(exc), exc)

    # Start again with a store of the tests' own, so the rest is readable.
    store = admin.Store(scratch / "panel2.json")
    admin.STORE = store

    # ---- the panel's routes ---------------------------------------------
    store.set_token("the-secret")
    links_list = endpoint("/admin/api/links")
    links_make = endpoint("/admin/api/links", "POST")
    links_switch = endpoint("/admin/api/links/switch", "POST")
    links_forget = endpoint("/admin/api/links/forget", "POST")
    check("the panel has a room for the names", True)

    answer = await links_list(make_request())
    check("the names are for the admin only", status_of(answer) == 403,
          status_of(answer))
    answer = await links_make(make_request("POST", body={"name": "mango"}))
    check("...and so is writing one down", status_of(answer) == 403,
          status_of(answer))

    answer = await links_make(make_request(
        "POST", body={"name": "src/9.html"}, token="the-secret"))
    check("a name the server would not open is refused",
          status_of(answer) == 400 and "error" in as_json(answer),
          (status_of(answer), as_json(answer)))

    answer = await links_make(make_request(
        "POST", body={"name": "mango", "label": "the campaign"},
        token="the-secret"))
    made = as_json(answer)
    check("a name is written down from the panel",
          status_of(answer) == 200 and made.get("ok") and
          made["link"]["path"] == "/mango", made)

    answer = await links_list(make_request(token="the-secret"))
    listed = as_json(answer)
    check("...and the room lists it",
          [one["path"] for one in listed.get("links", [])] == ["/mango"], listed)
    check("...with nothing come in through it yet",
          listed["links"][0]["people"] == 0, listed["links"][0])

    # Who came in through a name is read from the sessions and the records
    # the server already keeps - not from a second list.
    admin.MANAGER.gone["a-client-of-mango"] = {
        "entry": "/mango", "seen": 1700000000, "stage": "Signed in"}
    admin.MANAGER.gone["a-client-of-nothing"] = {"entry": "", "seen": 1700000001}
    answer = await links_list(make_request(token="the-secret"))
    listed = as_json(answer)
    check("the room counts who came in through a name",
          listed["links"][0]["people"] == 1 and
          listed["links"][0]["last"] == 1700000000, listed["links"][0])
    check("...and a name nobody wrote down is shown as one",
          [one["path"] for one in listed.get("strays", [])] == [], listed)

    admin.MANAGER.gone["a-client-of-promo"] = {
        "entry": "/promo", "seen": 1700000002}
    answer = await links_list(make_request(token="the-secret"))
    listed = as_json(answer)
    check("a name people used but nobody wrote down is still shown",
          [one["path"] for one in listed.get("strays", [])] == ["/promo"],
          listed.get("strays"))

    answer = await links_switch(make_request(
        "POST", body={"name": "mango", "open": False}, token="the-secret"))
    check("the panel can stop a name",
          status_of(answer) == 200 and as_json(answer)["link"]["open"] is False,
          as_json(answer))
    check("...and the server is told so", entries.stopped(store) == {"mango"},
          entries.stopped(store))

    answer = await links_switch(make_request(
        "POST", body={"name": "never-made", "open": False}, token="the-secret"))
    check("a name that is not there cannot be stopped",
          status_of(answer) == 404, status_of(answer))

    answer = await links_forget(make_request(
        "POST", body={"name": "mango"}, token="the-secret"))
    check("the panel can forget a name", status_of(answer) == 200,
          as_json(answer))
    check("...and it is gone from the list",
          as_json(await links_list(make_request(token="the-secret")))
          .get("links") == [])
    answer = await links_forget(make_request(
        "POST", body={"name": "mango"}, token="the-secret"))
    check("...and forgetting it twice is a 404", status_of(answer) == 404,
          status_of(answer))

    admin.MANAGER.gone.pop("a-client-of-mango", None)
    admin.MANAGER.gone.pop("a-client-of-promo", None)
    admin.MANAGER.gone.pop("a-client-of-nothing", None)

    print(f"\n{passed} passed, {failed} failed")
    return 1 if failed else 0


sys.exit(asyncio.run(main()))
