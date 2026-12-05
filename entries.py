"""A name in your address that opens the app, and the panel's list of them.

The launcher is a page, not a route, so *any* path on the operator's address
opens it: ``your-domain/mango``, ``your-domain/summer/sale``, and
``your-domain/mango.html`` all serve ``client.html`` at that address, with the
question at the door in front of it. The name in the address is a name and
nothing else - nothing is read from it, nothing is served from it, and the one
thing it does is reach the panel as *came in at /mango*.

That is the whole of it, so this module is small. It holds two things:

* **What a name may be.** The rules the server answers a path by are here, in
  one place, so the panel refuses a name the server would not open rather than
  making a link that is a 404. A name is never one of the app's own rooms
  (``/src/…``, ``/admin/…``), and never looks like a file (``.js``, ``.css``):
  those are answered by their own routes, or with nothing at all.
* **The operator's list of names.** ``/mango`` opens the app whether or not it
  is written down - writing it down is what gives it a label, a count of who
  came in through it, and a switch to stop it. A stopped name is the one path
  on the address that does *not* open the app; any other is a plain path
  again the moment it is forgotten.

Nothing here can open anything. A name is not a permission, not a token, and
not a session: it is written in the address bar by the person following it.
"""

import re
import time
from urllib.parse import urlsplit

# The app's own rooms. A path under one of these that is not one of them is a
# mistake rather than a link - ``/src/9.html`` is a capture that is not there,
# and answering it with the launcher is how a visitor ends up in a page that
# reloads for ever.
RESERVED_PATHS = ("src", "admin", "challenge", "r", "fonts", ".well-known",
                  "ws", "start", "status", "nav", "sync.js")

# A path that ends in one of these is somebody asking for a file, not for the
# app. It is answered with nothing rather than with a page: a missing script
# that is answered with HTML is a page that breaks in a way nobody can read.
ASSET_ENDINGS = (".js", ".mjs", ".css", ".map", ".json", ".txt", ".xml",
                 ".png", ".jpg", ".jpeg", ".gif", ".svg", ".webp", ".ico",
                 ".woff", ".woff2", ".ttf", ".otf", ".mp4", ".webm", ".pdf",
                 ".zip")

# What a path may be: one leading slash, then at most a hundred and nineteen
# characters of an address. No query, no fragment, no control characters, and
# nothing that walks upwards.
ENTRY = re.compile(r"^/[A-Za-z0-9._~%/+-]{0,119}$")

# The most names one store may hold. A list nobody can read is a list nobody
# looks after.
MAX_NAMES = 200

# The longest name an operator may put in the address, in characters.
MAX_NAME = 120

# The longest label an operator may give a name. It is for them, not for the
# person following the link: it is never in any page.
MAX_LABEL = 80

# The store's table. It lives beside the panel's other settings, so a name
# outlives a restart.
TABLE = "entry_links"


def clean_entry(said) -> str:
    """A path a visitor came in at, or nothing.

    The launcher at "your-domain/mango" says "/mango" when it starts, and the
    panel shows it beside the client: which of the operator's links a sign-in
    came through. Nothing is done with it beyond that - it opens nothing, and
    it is not part of any name.
    """
    text = str(said or "").strip()
    if not text or text == "/":
        return ""
    text = text.split("?", 1)[0].split("#", 1)[0]
    if ".." in text or not ENTRY.match(text):
        return ""
    return text


def clean_name(name) -> str:
    """A name an operator wants to give out, without its leading slash.

    Raises ``ValueError`` with something the panel can print, because a name
    that does not open the app is the operator's mistake and is better said
    than stored. A whole address is accepted as well as a name: an operator
    who pastes ``https://your-domain/mango`` means ``mango``.
    """
    text = str(name or "").strip()
    if not text:
        raise ValueError("a name is needed - mango, or summer/sale")
    if "://" in text:
        try:
            text = urlsplit(text).path
        except ValueError:
            raise ValueError("that is not an address") from None
    text = text.split("?", 1)[0].split("#", 1)[0].strip()
    text = text.lstrip("/").rstrip("/")
    if not text:
        raise ValueError("a name is needed - mango, or summer/sale")
    if len(text) >= MAX_NAME:
        raise ValueError("that name is too long")
    if any(ch in text for ch in "\r\n\t ") or ".." in text:
        raise ValueError("a name cannot have spaces or dots that lead upwards")
    if not ENTRY.match("/" + text):
        raise ValueError("letters, numbers, dots, dashes, underscores and "
                         "slashes only")
    first = text.split("/", 1)[0].lower()
    if first in RESERVED_PATHS:
        raise ValueError(f"/{first} is the app's own - pick another name")
    if text.lower().endswith(ASSET_ENDINGS):
        raise ValueError("a name cannot end like a file - .js, .css and the "
                         "rest are answered as files")
    return text


def key_for(path) -> str:
    """The name a path is known by: what is left of it, folded.

    Two names that differ only in their capitals are one name, because the
    address on the internet is one address.
    """
    return str(path or "").strip().strip("/").lower()


def _table(store) -> dict:
    """The names, as they are in the store right now."""
    if store is None:
        return {}
    store.load()
    table = store.data.get(TABLE)
    if not isinstance(table, dict):
        table = {}
        store.data[TABLE] = table
    return table


def _shown(key: str, entry: dict) -> dict:
    return {
        "name": str(entry.get("name") or key.lstrip("/")),
        "path": "/" + str(entry.get("name") or key.lstrip("/")),
        "label": str(entry.get("label") or ""),
        "created": int(entry.get("created") or 0),
        "open": bool(entry.get("open", True)),
    }


def listed(store) -> list[dict]:
    """Every name the operator has written down, newest first."""
    if store is None:
        return []
    rows = [_shown(key, entry) for key, entry in _table(store).items()
            if isinstance(entry, dict)]
    rows.reverse()
    return rows


def get(store, name) -> dict | None:
    """One name, if it is one of the operator's."""
    key = key_for(name)
    if not key or store is None:
        return None
    entry = _table(store).get(key)
    if not isinstance(entry, dict):
        return None
    return _shown(key, entry)


def make(store, name, label: str = "") -> dict:
    """Write a name down. Raises ValueError with a reason a panel can show."""
    cleaned = clean_name(name)
    key = key_for(cleaned)
    if store is None:
        raise ValueError("the panel's store is not there")
    table = _table(store)
    if key not in table and len(table) >= MAX_NAMES:
        raise ValueError(f"there are already {MAX_NAMES} names - forget one first")
    entry = {
        "name": cleaned,
        "label": str(label or "").strip()[:MAX_LABEL],
        "created": int(time.time()),
        "open": True,
    }
    table[key] = entry
    store.save()
    return _shown(key, entry)


def set_open(store, name, open_it: bool) -> dict | None:
    """Stop a name opening the app, or let it again.

    A stopped name is the only kind of path on the address that does not open
    the launcher. Stopping it does not touch a session that came in through it
    - a name is not a session - and it does not delete anything: it is a
    switch, and it goes back the other way.
    """
    key = key_for(name)
    if not key or store is None:
        return None
    table = _table(store)
    entry = table.get(key)
    if not isinstance(entry, dict):
        return None
    entry["open"] = bool(open_it)
    store.save()
    return _shown(key, entry)


def stop(store, name) -> dict | None:
    return set_open(store, name, False)


def resume(store, name) -> dict | None:
    return set_open(store, name, True)


def forget(store, name) -> bool:
    """Forget a name. The path opens the app again, like any other path.

    That is said plainly in the panel, because it is the one thing that
    surprises: forgetting a name is not stopping it. A name that is stopped
    and then forgotten is a name that is open again.
    """
    key = key_for(name)
    if not key or store is None:
        return False
    table = _table(store)
    if key not in table:
        return False
    table.pop(key, None)
    store.save()
    return True


def stopped(store) -> set[str]:
    """The names that do not open the app, as keys a path is known by."""
    if store is None:
        return set()
    return {key for key, entry in _table(store).items()
            if isinstance(entry, dict) and not bool(entry.get("open", True))}
