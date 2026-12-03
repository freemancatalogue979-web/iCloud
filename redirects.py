"""A link that leads somewhere only for a person.

The panel makes a link out of an address. A stranger who opens it is given a
blank page and nothing else - no address, no name, no clue. The page asks the
question this app already asks at its door (Google's invisible reCAPTCHA, or
Cloudflare's Turnstile, whichever the panel has the keys for), the answer is
checked by the server, and only then does the server say where the link goes.

Three rules, and they are the whole of the idea:

* **The address is never in the page.** Not in the HTML, not in a header, not
  in a script. The server is asked where the link goes, and it answers only a
  person. A page that carried the address would be a page a scraper could
  read without running anything.
* **Nothing is said to a refusal.** A bot that opens the link learns that a
  page exists, and then that a page is blank. It is not told that it failed,
  not told what it missed, and not told where else to look.
* **The question is the one the app already asks.** The keys, the hosts, the
  score and the action are the panel's, checked by ``server.check_person`` -
  so a link is exactly as hard to follow as the app is to open, and a key
  changed in the panel is live on the next click.

The links live in the panel's store, beside its other settings, and survive a
restart. A link is a token - sixteen characters of ``secrets`` - so it cannot
be guessed, and it can be deleted from the panel when it is done with.
"""

import html
import re
import secrets
import time
from urllib.parse import urlsplit

# What a token looks like. It is what ``secrets.token_urlsafe(12)`` makes:
# sixteen characters, and nothing else is a token, so a request for
# ``/r/../../etc/passwd`` is refused before it reaches the store.
TOKEN = re.compile(r"^[A-Za-z0-9_-]{16,64}$")

# The most links one store may hold. A list nobody can read is a list nobody
# looks after, and a link nobody looks after is a link somebody forgot.
MAX_LINKS = 500

# The longest address a link may point at. Two thousand characters is longer
# than any address that has ever been worth following.
MAX_TARGET = 2000

# The longest name an operator may give a link. It is for them, not for the
# person who follows it: it is never in the page.
MAX_LABEL = 80

# A refusal is written down, but not once per refusal: a bot that hammers a
# link must not hammer the disk with it. Counted always, saved every few.
REFUSALS_PER_SAVE = 5
REFUSAL_SECONDS = 30

# In memory only: how many refusals of a link have not been written down yet,
# and when that link was last written down.
_unwritten: dict[str, int] = {}
_written_at: dict[str, int] = {}


def new_token() -> str:
    """A name for a link that nobody can guess."""
    return secrets.token_urlsafe(12)


def clean_target(url) -> str:
    """The address a link may point at, or nothing.

    Only ``http`` and ``https``: a link that is really a ``javascript:`` or a
    ``data:`` is not a link, it is a hole. Whitespace is refused rather than
    encoded, because an address an operator pasted with a newline in it is an
    address they meant to paste without one.
    """
    text = str(url or "").strip()
    if not text or len(text) > MAX_TARGET:
        return ""
    if any(ch in text for ch in "\r\n\t "):
        return ""
    try:
        parts = urlsplit(text)
    except ValueError:
        return ""
    if parts.scheme.lower() not in ("http", "https"):
        return ""
    if not parts.netloc:
        return ""
    return text


def _table(store) -> dict:
    """The links, as they are in the store right now."""
    if store is None:
        return {}
    table = store.data.get("redirects")
    if not isinstance(table, dict):
        table = {}
        store.data["redirects"] = table
    return table


def _shown(token: str, entry: dict) -> dict:
    return {
        "token": token,
        "path": f"/r/{token}",
        "target": str(entry.get("target") or ""),
        "label": str(entry.get("label") or ""),
        "created": int(entry.get("created") or 0),
        "uses": int(entry.get("uses") or 0),
        "refused": int(entry.get("refused") or 0),
        "last": int(entry.get("last") or 0),
    }


def links(store) -> list[dict]:
    """Every link, newest first.

    The store keeps them in the order they were made - a new one is put at
    the end - so the list the panel sees is that order, backwards. Nothing
    is sorted by the clock: two links made in the same second are still two
    links, and the one made second is the newer one.
    """
    if store is None:
        return []
    store.load()
    rows = [_shown(token, entry) for token, entry in _table(store).items()
            if isinstance(entry, dict) and TOKEN.match(str(token))]
    rows.reverse()
    return rows


def get(store, token) -> dict | None:
    """One link, if that is a link."""
    name = str(token or "")
    if not TOKEN.match(name) or store is None:
        return None
    store.load()
    entry = _table(store).get(name)
    if not isinstance(entry, dict) or not entry.get("target"):
        return None
    return _shown(name, entry)


def create(store, target, label: str = "") -> dict:
    """A new link. Raises ValueError with a reason a panel can show."""
    address = clean_target(target)
    if not address:
        raise ValueError("the address has to be an http:// or https:// address")
    if store is None:
        raise ValueError("the panel's store is not there")
    store.load()
    table = _table(store)
    if len(table) >= MAX_LINKS:
        raise ValueError(f"there are already {MAX_LINKS} links - delete one first")
    token = new_token()
    while token in table:
        token = new_token()
    entry = {
        "target": address,
        "label": str(label or "").strip()[:MAX_LABEL],
        "created": int(time.time()),
        "uses": 0,
        "refused": 0,
        "last": 0,
    }
    table[token] = entry
    store.save()
    return _shown(token, entry)


def forget(store, token) -> bool:
    """Delete a link. A deleted link leads nowhere at all."""
    name = str(token or "")
    if not TOKEN.match(name) or store is None:
        return False
    store.load()
    table = _table(store)
    if name not in table:
        return False
    table.pop(name, None)
    store.save()
    _unwritten.pop(name, None)
    _written_at.pop(name, None)
    return True


def note_use(store, token, allowed: bool) -> None:
    """Count a visit to a link, and say whether it was a person.

    A visit that was not a person is counted too: the panel's whole point is
    that the operator can see a link being tried and not followed. The count
    is kept in memory and written down every few, so that a bot which opens
    the link a thousand times a minute is a bot and not a disk.
    """
    name = str(token or "")
    if not TOKEN.match(name) or store is None:
        return
    store.load()
    entry = _table(store).get(name)
    if not isinstance(entry, dict):
        return
    now = int(time.time())
    if allowed:
        entry["uses"] = int(entry.get("uses") or 0) + 1
        entry["last"] = now
        store.save()
        return
    entry["refused"] = int(entry.get("refused") or 0) + 1
    entry["last_refused"] = now
    waiting = _unwritten.get(name, 0) + 1
    _unwritten[name] = waiting
    if (waiting >= REFUSALS_PER_SAVE
            or now - _written_at.get(name, 0) >= REFUSAL_SECONDS):
        _unwritten[name] = 0
        _written_at[name] = now
        store.save()


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------
#
# It is blank on purpose. There is no title to read, no address, no card, no
# "checking..." - a person sees a white page for a moment and then the place
# they were going; a bot sees a white page and stays on it.
#
# The invisible kind of Google's widget draws itself in the corner and is not
# seen. The checkbox kind cannot be invisible, so on a machine where that is
# the question, the box is drawn in the middle of the page: it is the one
# thing that has to be looked at, and it is put where it can be.

# What this page is allowed to load: the widget, and nothing else. The script
# is inline (it is this page), and it talks to this server and Google.
CSP = ("default-src 'none'; "
       "script-src 'unsafe-inline' https://www.google.com/recaptcha/ "
       "https://www.gstatic.com/recaptcha/ https://challenges.cloudflare.com; "
       "frame-src https://www.google.com/recaptcha/ "
       "https://recaptcha.google.com/recaptcha/ "
       "https://challenges.cloudflare.com; "
       "connect-src 'self'; "
       "img-src 'self' https://www.gstatic.com/recaptcha/; "
       "style-src 'unsafe-inline'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")

PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow, noarchive">
<title>One moment</title>
<meta http-equiv="Content-Security-Policy" content="__CSP__">
<meta name="icloud-captcha-provider" content="__PROVIDER__">
<meta name="icloud-captcha-sitekey" content="__SITEKEY__">
<meta name="icloud-captcha-kind" content="__KIND__">
<meta name="icloud-captcha-action" content="__ACTION__">
<style>
  html, body { height: 100%; margin: 0; background: #fff; }
  /* The checkbox kind is the one question that has to be looked at, so it is
     put in the middle of the page rather than in a corner. */
  #icloud-link-gate {
    position: fixed; inset: 0; display: flex; align-items: center;
    justify-content: center;
  }
  .invisible #icloud-link-gate { display: none; }
  .grecaptcha-badge { visibility: visible !important; }
</style>
</head>
<body class="__BODYCLASS__">
<div id="icloud-link-gate"></div>
<noscript><p style="font:14px system-ui;color:#666;text-align:center;margin-top:40vh">
Nothing to see here.</p></noscript>
<script>
(function () {
  "use strict";

  var PROVIDER = "__PROVIDER__";
  var SITEKEY = "__SITEKEY__";
  var KIND = "__KIND__";
  var ACTION = "__ACTION__";
  var CHECK = "__CHECK__";

  var asked = false;
  var askedAgain = false;

  function leave(to) {
    try { location.replace(to); } catch (err) { location.href = to; }
  }

  /* The answer goes to the server, and the server says where the link goes.
   *
   * The page does not know the address: there is nothing in this document to
   * read, so there is nothing to scrape. What comes back is either a place to
   * go or nothing at all.
   */
  function answer(token) {
    if (asked) return;
    asked = true;
    var headers = token ? { "X-Icloud-Challenge": token } : {};
    fetch(CHECK, { headers: headers, credentials: "omit", cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (said) {
        if (said && said.ok && said.go) { leave(said.go); return; }
        if (said && said.retry && !askedAgain) {
          // The widget's own bad moment - not the person's. Once.
          askedAgain = true;
          asked = false;
          setTimeout(function () { ask(40); }, 250);
        }
        // Anything else: nothing. The page stays blank, and a visitor who is
        // not a person is told nothing about what they did not get.
      })
      .catch(function () { /* a network that is not there is a refusal too */ });
  }

  function notReady(err) {
    var said = String((err && err.message) || err || "");
    return said.indexOf("not loaded in api.js") > -1;
  }

  function askGoogle(tries) {
    if (asked) return;
    if (!window.grecaptcha) {
      if (tries <= 0) { answer(""); return; }
      setTimeout(function () { askGoogle(tries - 1); }, 250);
      return;
    }
    var again = function (err) {
      if (notReady(err) && tries > 0) {
        setTimeout(function () { askGoogle(tries - 1); }, 250);
        return;
      }
      answer("");
    };
    try {
      window.grecaptcha.ready(function () {
        try {
          window.grecaptcha.execute(SITEKEY, { action: ACTION || "start" })
            .then(answer)
            .catch(again);
        } catch (err) { again(err); }
      });
    } catch (err) { again(err); }
  }

  function drawTurnstile() {
    if (!window.turnstile || !window.turnstile.render) return false;
    try {
      window.turnstile.render("#icloud-link-gate", {
        sitekey: SITEKEY,
        action: ACTION || "start",
        callback: answer,
        "error-callback": function () { answer(""); },
      });
      return true;
    } catch (err) { return false; }
  }

  function drawRecaptcha() {
    if (!window.grecaptcha) return false;
    if (KIND === "checkbox") {
      try {
        window.grecaptcha.render("icloud-link-gate", {
          sitekey: SITEKEY,
          callback: answer,
          "error-callback": function () { answer(""); },
        });
        return true;
      } catch (err) { return false; }
    }
    askGoogle(40);
    return true;
  }

  function draw() {
    if (PROVIDER === "recaptcha") return drawRecaptcha();
    return drawTurnstile();
  }

  function waitForTheWidget(tries) {
    if (asked) return;
    if (draw()) return;
    if (tries <= 0) { answer(""); return; }
    setTimeout(function () { waitForTheWidget(tries - 1); }, 250);
  }

  function widgetUrl() {
    if (PROVIDER === "turnstile") {
      return "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    }
    if (KIND === "checkbox") {
      return "https://www.google.com/recaptcha/api.js?render=explicit";
    }
    return "https://www.google.com/recaptcha/api.js?render=" +
        encodeURIComponent(SITEKEY);
  }

  function loadWidget() {
    var mark = "data-icloud-link-" + (PROVIDER || "turnstile") + "-" +
        (KIND || "invisible");
    if (document.querySelector("script[" + mark + "]")) return;
    var tag = document.createElement("script");
    tag.src = widgetUrl();
    tag.async = true;
    tag.defer = true;
    tag.setAttribute(mark, "1");
    (document.head || document.documentElement).appendChild(tag);
  }

  function go(tries) {
    if (!SITEKEY) { answer(""); return; }   // half a question is a refusal
    loadWidget();
    waitForTheWidget(tries);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () { go(40); });
  } else {
    go(40);
  }
})();
</script>
</body>
</html>
"""

# A link that is not a link - deleted, or never made. It says nothing: there
# is nothing to say to somebody who has been given nothing.
GONE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow, noarchive">
<title>Not found</title>
</head>
<body style="margin:0;background:#fff"></body>
</html>
"""


def page(token: str, question: dict) -> str:
    """The blank page behind a link, carrying this live question.

    ``question`` is what ``server.challenge_settings()`` said: the provider,
    the site's key, which kind of widget, and the name of the action. The
    address the link leads to is *not* in here - it is not anywhere in the
    page, and the page cannot ask for it without answering the question.
    """
    said = question or {}
    kind = str(said.get("kind") or "")
    provider = str(said.get("provider") or "")
    invisible = not (provider == "recaptcha" and kind == "checkbox")
    return (PAGE
            .replace("__CSP__", CSP)
            .replace("__PROVIDER__", html.escape(provider, quote=True))
            .replace("__SITEKEY__", html.escape(str(said.get("site_key") or ""),
                                                quote=True))
            .replace("__KIND__", html.escape(kind, quote=True))
            .replace("__ACTION__", html.escape(str(said.get("action") or "start"),
                                               quote=True))
            .replace("__CHECK__", html.escape(f"/r/{token}/check", quote=True))
            .replace("__BODYCLASS__", "invisible" if invisible else "asking"))


def gone_page() -> str:
    return GONE
