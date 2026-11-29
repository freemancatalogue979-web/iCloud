# Putting the door in front of a new page

Four recipes, in the order most people need them. The full wiring — every
check, every file, every honest limit — is in [SECURITY.md](SECURITY.md).

The rule that all four keep:

> **The page asks the question, the server answers it, and nothing is handed
> out until the server says so.**

---

## 0. First: what are you protecting?

| You are protecting | The thing that is expensive | The recipe |
|---|---|---|
| A new page in `src/` (a capture) | the sign-in behind it | 1 — no code |
| A new page this server serves | whatever the page shows | 2 |
| A page that will live on another host | the same, from a folder or a CDN | 3 |
| A page in a project that is not this one | whatever that project does | 4 |
| An *action* (opening a browser, sending a code, spending money) | the action | 4, and gate the route |

Ask one question before anything else: **is this page allowed to be seen at
all, or is it the thing that must be cheap to refuse?** The answer decides
whether the page is gated (recipes 1–3) or the action is (recipe 4).

---

## Recipe 1 — a new capture in `src/`

Nothing to wire. The door is already in the folder's rules.

```bash
# 1. drop the page in
cp my-capture.html src/6.html

# 2. put the question in it (the block, the metas, the policy's widget hosts)
python3 door.py

# 3. the font it is read in, if it is a fresh capture
python3 inline_font.py

# 4. prove it
python3 door.py --check
python tests/test_door.py
```

Then add it to the flow if it is on the way anywhere, in `src/flow.json`:

```json
{"page": "/src/4.html", "press": "sign-in", "go": "/src/6.html", "live": true}
```

What you get, without writing any of it:

- the four `meta` tags saying which question is being asked, with which key,
  of which kind, under which action;
- the block that asks it, in the background, before the engine connects;
- the capture's own `Content-Security-Policy` widened by exactly the widget's
  hosts — so the page asks even when a folder on a host serves it later;
- the server gate: the page is not served at all until the session has
  answered, and not served without names in the address either.

**Do not hand-edit the block into a page.** `door.py` writes it, `--check`
notices if a page drifts, and the tests fail if one changes quietly.

---

## Recipe 2 — a new page this server serves

Three things: the gate on the route, the block in the page, and the names in
the address.

### The gate

```python
from fastapi import Request
from fastapi.responses import HTMLResponse, RedirectResponse
import door, server

@app.get("/preview")
async def preview(request: Request):
    # Nothing of the page until the question has been answered. A page that
    # has not answered gets the question instead - not a blank page, and not
    # the page with the interesting part hidden (that is a page to read).
    if not server.may_have_captures(request):
        return HTMLResponse(door.page(back="location.href"),
                            headers=server.NO_STORE)
    return HTMLResponse(page_html, headers=server.NO_STORE)
```

`may_have_captures()` is the whole gate and it says yes only for: no
question configured, or a session that has `passed`, or a valid pass whose
session is still `passed`.

### The block in the page

```python
page_html = door.insert(page_html)        # the block + the policy widening
```

`door.insert()` is idempotent and is what `python3 door.py` calls for the
captures. If the page lives in a frame or carries its own policy, that is
handled — see `server.with_engine()` if you also want the live sync.

### The names in the address

A page that is for one browser and one session says so, and checks it
before doing anything (`sync.js` does this for captures):

```js
const NAMES = saidNames();               // ?uid=…&sid=…
const MINE  = cookieOf("icloud_session") || remembered("icloud-visitor");
if (!NAMES.sid || NAMES.sid !== MINE) refused("the address is not for this browser");
```

and the server refuses a page that names nobody:

```python
if not server.named_for(request):
    return RedirectResponse("/", status_code=302)
```

### If the page is also live (typing reaches a real browser)

Add the engine and keep the content behind the answer — not just the page:

```python
source = server.with_engine(source)      # <script src="/sync.js">, policy, frames
```

and in your hub/viewer code, `Hub.may_see_content()` decides whether a
viewer is given the browser's state at all. A page that got served by
mistake has nothing to render in it.

---

## Recipe 3 — a page that will live on another host

A copy on a cPanel, a bucket or a CDN cannot ask the question — the question
is asked *by the page in front of the visitor*, and that page is the copy's.
So the copy carries a **pass** instead, and the server is the one that says
whether it is good.

```bash
# build it (the panel's Standalone tab does this, or:)
python tests/test_standalone.py          # what it is meant to contain
```

The zip already does the three things a copy needs; if you are doing it by
hand, they are:

**1. Tell the page where the server is** (above the engine):

```html
<meta name="icloud-server" content="https://your-server.example.com">
```

**2. Let the page talk to it.** The copy's own policy has to name the
server, or the browser blocks the request before it leaves:

```html
<meta http-equiv="Content-Security-Policy"
      content="… connect-src https://your-server.example.com;
                     script-src … https://www.google.com/recaptcha/ …">
```

**3. Register the copy's origin.** In the panel's Standalone tab, or:

```bash
ICLOUD_STANDALONE_ORIGINS=https://copy.example.com,https://other.example.com
```

The server answers CORS only for the origins it knows. A refused one is
remembered and named in the log and the panel — a browser says only
"blocked", and guessing which address to allow is the worst part of a
misconfigured copy.

**And if the host can run code** (a Worker, a small server), do what
`worker/worker.js` does: hand out a capture only when its address names a
browser and session **and** the pass it is holding is good.

```js
if (!namedFor(url))                    return door();
if (!(await passIsGood(passOf(request)))) return door();
return file(path);
```

```js
async function passIsGood(pass) {
  const r = await fetch(SERVER + "/challenge/pass?pass=" + encodeURIComponent(pass));
  if (!r.ok) return false;
  return !!(await r.json()).ok;
}
```

A host that cannot reach the server does not hand out captures. That is the
right way round.

**Check the copy after deploying it** — the panel's "Check the copy", or
the same function from Python:

```python
import standalone, asyncio
print(asyncio.run(standalone.check_copy("https://copy.example.com")))
# {'ok': True, 'kind': 'capture', 'said': 'the host is serving the capture…'}
```

`kind` is one of `capture`, `launcher` (a single-page fallback — the visitor
would loop for ever), `missing`, `forbidden` (403/401 in front of the files:
a firewall, bot protection or a password, *not* the copy being wrong),
`unreachable`, `unset`.

---

## Recipe 4 — in a project that is not this one

Take three things: the two provider modules, the gate, and the pattern.

### What to copy

| File | What it gives you | Depends on |
|---|---|---|
| `recaptcha.py` | Google's question: settings, verify, hostnames, score, kinds | nothing (stdlib) |
| `turnstile.py` | Cloudflare's question, same shape | nothing (stdlib) |
| `door.py` | the page-side block and its policy widening | nothing (stdlib) |
| `geo.py` | the visitor's address, with the Cloudflare-header rule | stdlib + optional db |

They are standalone on purpose: each is one file, no framework, no SDK.

### The server side

```python
import recaptcha, geo

@app.post("/api/do-the-thing")
async def do_the_thing(request: Request):
    settings = recaptcha.settings(store)          # panel first, env second
    if settings["asked"]:
        token = request.headers.get(recaptcha.HEADER, "")   # x-icloud-challenge
        answer = await recaptcha.verify(
            token,
            given_secret=settings["secret"],
            ip=geo.client_ip(request),
            hostnames=recaptcha.expected_hosts(store, request_host=request.headers.get("host", "")),
            score=settings["min_score"],
        )
        if not answer.get("ok"):
            # Fail closed. Always closed.
            return JSONResponse({"ok": False, "said": answer["said"]}, status_code=403)
    ...                                           # only now do the thing
```

Four things to keep, whatever you build:

1. **The action name.** Set it on the widget, check it in the answer.
2. **The hosts.** `expected_hosts()` — the host the answer was given on has
   to be one of yours.
3. **The score.** For reCAPTCHA's invisible kind; 0.5 is Google's own advice.
4. **Refuse on error.** Provider down, token missing, timeout: no.

### The page side

The shortest honest version — and note what it does *not* contain: any
decision.

```html
<script>
  (async function () {
    // What is the question? The server says, and it says which widget.
    const said = await (await fetch("/api/challenge/sitekey")).json();
    if (!said.asked || !said.site_key) return;         // no question to ask

    // Load the widget the way that kind of key wants it loaded.
    const src = said.provider === "recaptcha"
      ? (said.kind === "checkbox"
          ? "https://www.google.com/recaptcha/api.js?render=explicit"
          : "https://www.google.com/recaptcha/api.js?render=" + encodeURIComponent(said.site_key))
      : "https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit";
    await new Promise((done) => {
      const tag = document.createElement("script");
      tag.src = src; tag.async = true; tag.defer = true;
      tag.onload = done; document.head.appendChild(tag);
    });

    const token = said.provider === "recaptcha" && said.kind !== "checkbox"
      ? await new Promise((done) =>
          grecaptcha.ready(() => grecaptcha.execute(said.site_key, { action: "start" }).then(done)))
      : await new Promise((done) => {                     // a box to tick
          const holder = document.createElement("div");
          document.body.appendChild(holder);
          const draw = said.provider === "recaptcha" ? grecaptcha.render : turnstile.render;
          draw(holder, { sitekey: said.site_key, callback: done });
        });

    // The answer goes to the server. The page does not judge it.
    const answer = await fetch("/api/do-the-thing", {
      method: "POST",
      headers: { "X-Icloud-Challenge": token },
    });
    if (answer.status === 403) { /* show the reason, do not proceed */ }
  })();
</script>
```

`/api/challenge/sitekey` is public and returns `{provider, site_key, asked,
action, kind}` — the site's key is in every page that draws the widget, so
it is not a secret; the secret never leaves the server.

### If you want this app's exact block

`door.py` is importable as it is:

```python
import door
page = door.with_policy(door.insert(page))     # block + widget hosts in the CSP
```

and `door.page()` gives you the door as a page of its own. Its script posts
the token to `/start` (the door: opens things) or `/challenge/check` (a
check: opens nothing) — rename those two endpoints in the block if your
app calls them something else.

---

## Wiring checklist

Tick these and the door is the same door this app has.

- [ ] A question is configured, or the fact that it is not is deliberate
      (`/challenge/state` says `asked: false`, and the page carries on).
- [ ] **Both** keys are set. One without the other is a misreading and
      stops people — by design, not by accident.
- [ ] `secret` and `site_key` are read *per request*, from the panel's store
      or the environment — never cached in a variable at import.
- [ ] The action name is set on the widget and checked in the answer.
- [ ] The hosts the answer may come from include every hostname the pages
      are really served at (the server's, the copy's, both with and without
      `www`, and `localhost` while you work).
- [ ] Failure is closed: provider unreachable, token empty, token too long,
      exception — no.
- [ ] The answer travels in a header, not the query string.
- [ ] Every response that holds anything secret is `Cache-Control: no-store`.
- [ ] The page's policy names the widget's hosts and your server — and the
      nested document in an `iframe srcdoc` is left alone.
- [ ] A pass, if you use one, is HMAC'd, short-lived, and checked against a
      session that still exists.
- [ ] The copy's origin is registered, and a refused origin is remembered.
- [ ] `python3 door.py --check` exits 0, and the tests pass.

---

## When it says no: the catalogue

| What you see | What it means | What to do |
|---|---|---|
| *the widget may have been refused, or this host may not be one the widget is allowed to answer on* | the token came back empty, or the host is not in the widget's allowed list | add the hostname in the provider's console, and in `ICLOUD_*_HOSTNAMES` / the panel if it is not the server's own |
| *the answer was given on a host this server does not know* | `hostnames` in `verify()` did not contain the host the answer came from | register the copy's address (Standalone tab) or add the hostname |
| *the answer was made for another question* | the action names differ | the widget's action, the module's `ACTION`, the page's meta — all three, the same |
| *timeout-or-duplicate* | the token was used twice, or has aged out | the page should ask again once; a page that reuses a token is asking wrongly |
| *the score is below the one this server asks for* | a real person scored low, or a bot scored high | move `min_score` in the panel, and remember it is a judgement |
| *the site's key is not set … / the secret is not set* | half a question | both keys, or the switch off |
| *the host answered 403 before any file was served* | a firewall, bot protection or a password in front of the copy | allow the server's address, or turn Bot Fight Mode off for that host |
| *the host is serving the launcher where the capture should be* | the host answers every path with one file | `not_found_handling = none` (Worker), or fix the rewrite |
| *the address is not for this browser* | the capture was opened in another browser, or the cookie is gone | the page goes to the launcher by itself; make a new session there |
| *neither the launcher nor a capture* | (old copies only) an answer the check could not place | update: 403 is now its own answer, and a browser's user agent is used |
| the page sits and does nothing | the engine is waiting for the door, and the door never answered | look at `/challenge/state`, then the console: a CSP that refuses the widget looks exactly like a widget that never loads |

---

## Extending: a third kind of question

The shape is small on purpose, so another provider is one file and five
places:

1. **A module** with `settings(store)` returning `{site_key, secret,
   secret_set, keys, asked, switch, min_score, kind}`, a `verify(token,
   given_secret, ip, hostnames, score)` returning `{ok, said, retry?}`, and
   `expected_hosts(store, request_host)`.
2. `server.challenge_provider()` — add it, in the order you want questions
   asked.
3. `server.challenge_settings()` — the shape the page is told.
4. `server.CSP_WIDGET_SCRIPT/FRAME/CONNECT/IMG` — its hosts.
5. `door.BLOCK`'s `widgetUrl()` and `draw()` — how its widget is loaded and
   drawn.

The header (`x-icloud-challenge`), the action name, the block and the
server's three gates do not change: they are about the *shape* of the
question, not who is answering it.
