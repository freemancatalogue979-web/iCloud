# How the door is wired

This is the whole of the security in this app: what each piece defends
against, where it lives, and what it costs. It is written so that the next
page — this project's or another one's — can have the same door in front of
it. The recipes are in [PROTECT-A-PAGE.md](PROTECT-A-PAGE.md); this file is
the why, and the map.

The one sentence everything else follows from:

> **The page asks the question, the server answers it, and nothing is
> handed out until the server says so.**

A page that could say "I am a person" would be worth nothing. That is why
the question is *put* in the page and *judged* on the server, and why the
server holds the content back as well as the browser.

---

## 1. What is being defended

| The thing | Why it matters | What stops it |
|---|---|---|
| A stranger asking for a browser | Each one is a screen, a profile and a Chromium on this machine. This is the expensive, abusable door. | The question, checked on the server (`/start`) |
| A stranger asking for the captures | They are the sign-in: the exact pages, the exact shape. | The question on every page, `/challenge/state`, and the content gate |
| A token replayed | A captured answer is an answer forever, unless it is single-use. | Google and Cloudflare make tokens single-use; both are asked again on every page |
| An answer borrowed from another site | An answer made for someone else's widget is not an answer to this one. | The action name, and the host the answer was given on |
| The pages copied to another host | A folder on a cPanel is the whole app minus the server. | The pass, the origin allowlist, and the Worker |
| A bot on the *other* side — the site being signed into | The sign-in is a real browser; it has to look like a person's | Profiles, identity, proxy groups, honest client hints, `stealth.py` |
| A forged "where you are" | The exit address decides the country the browser should look like. | Only Cloudflare's own headers are believed, and only from Cloudflare's own addresses |
| The panel | It holds the keys, the profiles and the cookies. | A secret of its own, an `HttpOnly` `SameSite=Strict` cookie, and secrets never sent back |

---

## 2. The question itself: reCAPTCHA, or Turnstile

One is asked at a time, and it is the one the panel has keys for.

```
challenge_provider()
  ├── reCAPTCHA has its switch on and something to ask with?  → "recaptcha"
  ├── else Turnstile has?                                     → "turnstile"
  └── else                                                    → ""  (no question)
```

`server.challenge_provider()` reads the panel's store first and the
environment second, every time it is asked — never remembered — so a key
changed in the panel is live on the next page load, on the server's own
pages *and* in the copy of the pages somewhere else.

**Both keys are needed to ask.** A site's key with no secret is a
misreading, and a misreading must not open a door by accident: that
configuration *stops* people rather than waving them through.

| | reCAPTCHA (`recaptcha.py`) | Turnstile (`turnstile.py`) |
|---|---|---|
| Where the answer is checked | `https://www.google.com/recaptcha/api/siteverify` | `https://challenges.cloudflare.com/turnstile/v0/siteverify` |
| The answer travels in | `x-icloud-challenge` header | `x-icloud-challenge` header (the same one) |
| Longest answer taken | 4000 chars (Enterprise answers are long) | 2048 chars |
| Names of the question | `start` (set on the widget, returned with the answer) | `start` (the same) |
| Kinds | `invisible` (v3, with a score) or `checkbox` (v2) | one kind, with a managed widget |
| Score | yes — below the panel's minimum is a no | no |
| Timeout to the provider | 15 s | 15 s |

The header rather than the query string is deliberate: an address is
written down in logs, and a token is no secret once used — but it need not
be written down at all.

### What is asked of the answer

`recaptcha.verify()` / `turnstile.verify()` — four things, and **all four
have to be right**:

1. **That the provider says the answer is good.** `success: true`.
2. **That it was given to *this* question.** The action name (`start`) is
   set on the widget and comes back with the answer. An answer made for
   something else is not taken for this. When the provider names no action
   at all, there is nothing to compare and the answer is not refused for
   the lack of one.
3. **That it was given on a host this deployment knows.** The host comes
   back with the answer too, and it is compared against the deployment's
   own: the address this server is reached at, the address the copy of the
   pages lives at (the panel's Standalone tab), and anything named in
   `ICLOUD_RECAPTCHA_HOSTNAMES` / `ICLOUD_TURNSTILE_HOSTNAMES`. This is the
   check that catches "the pages were copied to a host nobody registered".
4. **That the score is high enough** (reCAPTCHA's invisible kind only).
   `MIN_SCORE` is 0.5 by default; the panel can move it. A checkbox has no
   score and is not refused for not having one.

Enterprise keys say the same three things in a second place
(`tokenProperties`), so both places are read — an answer read from only the
top of it looks like an answer to no question at all, which is how a good
answer gets thrown away with a reason that is true of the reading and not
of the answer.

### The answers worth asking again

`browser-error`, `network-error`, `timeout-or-duplicate` are the browser's
bad moment, not the person's. The page is told (`retry: true`) and asks
once more. **Once** — a visitor is not kept waiting on a widget having a bad
day.

### Everything else is a no

Google down, Cloudflare unreachable, a token that is too long, a malformed
answer, an exception in the middle: **the browser is not opened and the
captures are not given out.** The failure mode of a check that fails open is
a stranger with twenty browsers. The panel and the log always say why.

---

## 3. Where the question is asked

There are three places, and they are the same block of code asking the same
question of the same server.

### a. The launcher — `client.html`, at `/`

1. Asks the server what the question is: `GET /challenge/sitekey` (public,
   answered to anybody, no secret in the reply).
2. Loads the provider's widget the way *that kind* wants it loaded: the
   invisible reCAPTCHA with the site key in the script's address,
   `?render=explicit` for the checkbox kind, `?render=explicit` for
   Turnstile.
3. Gets a token, sends it to `GET /start` in the header.
4. The server verifies it (`check_person`), then — only then — opens the
   browser, marks the session `passed`, hands back a **pass**, and tells
   the pages that were waiting that the content is theirs.

A refusal puts `status: "error"` and the reason on the session: the panel's
row for that visitor says it, and the log does too.

### b. Every capture — `door.py`'s `BLOCK`, in all of `src/*.html`

Each capture carries the question in itself: four `meta` tags (which
provider, which key, which kind, which action), a card that stays off the
screen, and the script that asks. It is written once, in `door.py`, and put
in every page — the pages cannot drift apart, and
`python3 door.py --check` says whether one has:

```bash
python3 door.py            # put the question in every page in src/
python3 door.py --check    # say whether one is stale (exit 1 if it is)
```

What the block does on load:

```
GET /challenge/state?sid=…        ← is this session answered for?
   ├── no question configured     → carry on (the door is off)
   ├── never answered             → ask the widget; the answer goes to /start
   │                                 (this page is standing in for the door)
   └── answered already           → ask the widget; the answer goes to
                                     /challenge/check — a check, not the door
```

- **The answer never decides anything in the page.** The page sends it and
  the server judges it. `door.BLOCK` contains no verification code at all,
  and the tests pin that.
- **It happens in the background.** The invisible kind answers on its own,
  so the card is `display: none` and nothing is said; the page does not
  even wait for the check. The card appears only for the kind with a box to
  tick. Google's badge stays visible — the one honest mark that a check was
  made.
- **`/challenge/check` cannot throw a signed-in person out.** It verifies
  the answer, marks the session passed, and — this is the point — writes
  nothing about the browser: no `status: "error"`, no failed session. A
  person who came through the door is not sent back to the beginning over
  one uncertain score. A stranger who has not been through the door still
  gets `/start`, which is the real gate.

### c. A link that only a person follows

The panel's **Redirects** room turns an address into a link of this server's
own (`/r/<token>`). Behind the link is a blank page (`redirects.py`) carrying
the same question: the same provider, the same site key, the same action, the
same hostname allow-list and score, checked by the same `check_person`.

- **The address is not in the page.** Not in the HTML, not in a script, not
  in a header. The server answers with the address — `{ ok: true, go: … }` —
  only when the answer is a person's, and a refusal carries no address at
  all, so a bot has nothing to read even with a browser engine.
- **A refusal says nothing.** No "you failed", no hint, no alternative. The
  page stays blank, which is the same thing it looked like before.
- **Every visit is asked again**, and counted: visits by people and refusals
  separately, so a link being tried and not followed is visible in the panel.
  Refusals are counted in memory and written down every few, so a bot cannot
  turn the store into a disk benchmark.
- **The token is 16 characters of `secrets`** and is validated before it
  touches the store. Deleting a link makes the next click a 404 with an empty
  body.
- **No keys, no question.** With nothing configured the link redirects
  everybody — the room says so, and it is the same rule as everywhere else:
  the question is only asked when there is one to ask.

### d. Any path opens the launcher — and the door is still in front of it

The launcher is served for any path that is not one of the app's own rooms, so
an operator can give out `your-domain/mango` and have the app open there. This
adds no way in and no data:

- the path is a name and nothing else — nothing is read from it, nothing is
  served from it, and the only thing it does is reach the panel as
  *came in at `/mango`*;
- the door is the door: the same question, the same `/start`, the same browser;
- the app's own prefixes (`/src`, `/admin`, `/r`, `/challenge`, `/fonts`,
  `/.well-known`) are never answered this way, so a capture that is not there
  cannot become a page that reloads for ever;
- a path that ends like a file (`.js`, `.css`, `.png`, …) is a 404, so a
  missing script is never answered with HTML.

The panel's **Links** tab writes names down, and one of its buttons is a
switch. Three things about it are worth being exact about:

- **The list opens nothing.** A name is not a token, not a permission and not
  a session: it is typed by the person following the link, and it is kept only
  so the panel can say which link a sign-in came through. A name that is *not*
  on the list opens the app exactly as one that is — writing a name down adds
  nothing to what it can do.
- **Stopping a name is a 404, not a block.** `any_path` reads the store's
  stopped names and answers such a path with an empty 404, the same answer as
  an address that is not there — so a stopped link is indistinguishable from a
  typo, and there is nothing to learn from it. It is read on every request and
  written only by the panel, which is behind the admin's secret.
- **The panel will not make a link that is a 404.** The rules a path is
  answered by live in `entries.py`, and `admin.py` validates through the same
  module, so a name under `/src` or one ending in `.js` is refused with a
  sentence rather than stored. The counts the tab shows are read from the
  session manager and the retired records — there is no second list of people
  for the panel to disagree with.

### e. The door on its own — a page instead of a capture

A capture asked for before the question has been answered is **not given
out**. What is given out instead is `door.page()` — the same block, on a
page of its own, with nothing of the capture in it — and the pass is what
brings the visitor back to where they were.

---

## 4. What the server holds back

Two gates, and both of them are on the server, which is the point.

**The captures are not served.** `server.may_have_captures()` lets a
request have them only if one of these is true:

- there is no question configured at all, or
- the visitor's own session has `passed`, or
- the session named in the address (`?sid=…`) has `passed`, or
- the request carries a valid pass **whose session still exists and is
  `passed`**.

Otherwise: a page request for a capture is answered with the door page; an
asset is a redirect to the launcher.

**And a capture is for one browser.** `server.named_for()` requires the
address to name a session that is a session (`?sid=…`) — a capture asked
for without one is a page anybody could ask for, and it is not served.

**And the content of a live session is held back as well.**
`Hub.may_see_content()` means a viewer that joins a session which has not
answered gets the session's *state* and not its *content*: no browser, no
fields, no page. So even if a page somehow got served, there is nothing to
render in it.

---

## 5. The two names, and what they are for

The app has two ids, and they are not the same thing:

| Name | Where it lives | What it is | Who can check it |
|---|---|---|---|
| session id (`sid`, `icloud-visitor`) | the server's cookie, and `localStorage` | the server's name for this visitor's browser | the server |
| user id (`uid`, `icloud-user`) | `localStorage` only, never the server's | the browser's own name for itself | only that browser |

Both go in the address of every capture (`/src/2.html?uid=…&sid=…`), and
`sync.js` checks both against what the browser knows before it does
anything:

```js
if (!NAMES.sid || !MINE || NAMES.sid !== MINE) refused("the address is not for this browser");
if (NAMES.uid && (!ME || NAMES.uid !== ME))   refused("the address names another browser");
```

A capture opened in the wrong browser goes back to the launcher, where a
session is made and the question is asked again. `uid` is not authentication
— the browser is the only one who can hold it — it is a *binder*: it stops a
link to a capture being useful in somebody else's browser.

---

## 6. The pass: what a copy of the pages carries

A copy on another host cannot ask the question — the question is asked by
*the page in front of the visitor*, and that page belongs to the copy. So
the server gives the copy something better: an answer it can check.

```
icloud_pass = <sid>.<expiry>.<hmac-sha256(sid|expiry)>
```

- **The key is made at startup** (`os.urandom(32)`), never written down, and
  a restart voids every pass. That is on purpose: a pass is good for an
  hour and a visitor who needs one again is one question away.
- **`PASS_TTL = 3600`.** Long enough to sign in and take the code, short
  enough that a pass left in a browser is not a key to the door for long.
- **It is checked as a session, not as a string.**
  `GET /challenge/pass?pass=…` says `ok` only if the mark is right, the time
  has not run out, **and** the session it names still exists and is
  `passed`. A pass whose session has gone is not a pass.
- It travels in a cookie named `icloud_pass` on the copy's host, and the
  Worker reads it there:

```js
passIsGood(pass) → GET <server>/challenge/pass?pass=…  → { ok: true }
```

A Worker that cannot reach the server does not hand out captures.

---

## 7. Cross-origin: who may ask this server

A page on another host can only ask this server if the browser is told it
may, and the server decides that per route:

| Routes | Who may call | Why |
|---|---|---|
| `/turnstile/sitekey`, `/challenge/sitekey` | anybody (`Access-Control-Allow-Origin: *`) | the site's key is public; a copy that cannot have it cannot ask anything |
| `/start`, `/status`, `/nav`, `/challenge/state`, `/challenge/check` | only an origin on the allowlist, with credentials | these act for a visitor |
| everything else | nobody cross-origin | not a page's business |

The allowlist is `ICLOUD_STANDALONE_ORIGINS` in the environment plus the
address in the panel's Standalone tab. **A refused origin is remembered**
(and named in the log and the panel), because a browser only says "blocked",
and the operator would otherwise have to guess which address to allow.

---

## 8. The copy of the pages

The zip `standalone.build()` writes is hardened at build time, not left to
the host:

- **the engine's tag** (`<script src="sync.js">`) beside the page;
- **the page's own `Content-Security-Policy` widened, not replaced** — the
  engine's script and socket, and the widget's own hosts
  (`https://www.google.com/recaptcha/`, `https://www.gstatic.com/recaptcha/`,
  `https://challenges.cloudflare.com/`), and `connect-src` with the server;
  everything the capture forbade stays forbidden;
- **a frame the capture carries is given the page's own origin**
  (`allow-same-origin`), or the form inside it cannot be reached at all;
- **the server's address** in a meta tag, and in the Worker;
- **the site's key refreshed** into each page, so a key changed in the panel
  is in the next copy without unpacking the zip again.

`worker/worker.js` is what makes the copy honest on Cloudflare:

```
run_worker_first = true      the Worker sees a capture before the file is served
not_found_handling = none    a missing file is a 404, not the launcher forever
```

and it refuses to hand out a capture that has no names in its address
(`?uid=…&sid=…`) or no good pass — it gives the door instead.

**`standalone.check_copy()`** is the panel's "Check the copy": it asks the
host for `/src/1.html` the way a browser asks (a `Python-urllib` user agent
is refused on sight by Cloudflare's bot protection and by `mod_security`,
and blaming the copy for that is exactly wrong) and sorts the answer into
*capture* (right), *launcher* (a single-page fallback — the visitor would
loop), *missing* (404), *forbidden* (403/401 in front of the files — with
the title of the page it answered with, and what to allow) or *unreachable*.

---

## 9. The other side: not being a bot on the site

The door keeps strangers off this machine. `stealth.py`, `identity.py`,
`geo.py` and `proxy_pool.py` are about the browser this machine *drives*.

- **Profiles.** A visitor is a folder in `visitors/`: the cookies, the
  local storage, and the identity. The same visitor is the same browser
  next time.
- **Identity, in two halves.** The *device* (screen, pixels, language,
  clock, the browser's own name) is fixed for good and written into the
  profile. The *group* (the exit address) is fixed too but shared by a
  household. They are never changed together.
- **The rule that is worth more than the rest:** *do not say anything the
  browser does not already say.* `stealth.py` defaults to the browser's real
  user agent, because a Linux box reports `Linux x86_64` in its client hints
  whatever the `User-Agent` header claims — two answers side by side that
  tell each other apart. It does not patch `navigator.webdriver` out, and it
  does not pretend a headless machine has a screen.
- **Where the visitor is** comes from their address; a `CF-Connecting-IP`
  header is believed **only** when it arrives from Cloudflare's own
  published ranges (and the machine behind a firewall that lets nothing
  else through). Any other header is not read at all.
- **The exit address** is chosen per group from the proxy pool; the country
  of the visitor picks the pool.

---

## 10. The control room

- **The secret** is `ICLOUD_ADMIN_TOKEN` in the environment, or `admin.json`
  next to the app (`0600`, in `.gitignore`, read again when it changes).
- **It is never sent back.** The panel is told only its first and last four
  characters.
- **The cookie** it is kept in is `HttpOnly`, `SameSite=Strict`, a week:
  a script on the page cannot read it, and it does not travel to other
  places.
- **The panel only subscribes.** It is told what the session manager says;
  it is not a second list that can disagree with the first.
- **The keys are written in the panel, read on the server.** A key changed
  while the machine runs is live on the next page load.
- **Cookies for export are opt-in per session**, and the folder of a visitor
  is theirs: closing a browser keeps it, deleting a client takes it away.

---

## 11. What this deliberately does *not* do

So that nobody is surprised later:

- **No rate limiting.** Nothing here counts requests per address. The
  question is the only thing in front of `/start`, and a bot that solves it
  is a bot with a browser. If you need more, put Cloudflare in front and use
  its rate-limiting rules — that is what the `CF-Connecting-IP` trust already
  assumes is there.
- **The pass is a bearer token** for its hour. It is signed, it names a
  session, and it dies with the process — but whoever holds it holds it.
  That is why the TTL is an hour and not a day.
- **`uid` is not authentication.** The browser is the only holder; it binds
  a link to a browser, it does not prove who somebody is.
- **A capture's *content* is public the moment it is served.** The door
  decides *who* gets the page; it is not a watermark or DRM inside it.
- **A link is as good as the question in front of it.** With no keys the
  links redirect everybody, and a person who has solved the question can
  share the address they land on — the link protects the *handing over*, not
  the destination's own secrecy.
- **The panel has one secret and no second factor.** Treat the port it is
  on as private, or put it behind Cloudflare Access.
- **Scores are a judgement, not a fact.** reCAPTCHA's 0.5 threshold lets
  real people through almost always and some bots sometimes; it is one
  layer, and the app treats it as one.
- **Nothing here is a secret from the operator's own machine.** Keys live in
  `admin.json`/environment; profiles and cookies are on disk.

---

## 12. One request, end to end

```
visitor ── GET / ─────────────────────────────── client.html
          │ asks /challenge/sitekey (public)
          │ widget → token
          │ GET /start  (x-icloud-challenge: token)
server ───┤ check_person → provider.verify → ok?
          │   no  → status: error, no browser, panel says why        ✗
          │   yes → open browser, session.passed = true,
          │         pass = hmac(sid|expiry), Set-Cookie icloud_session
          │         hub.tell_content()
visitor ── GET /src/1.html?uid=…&sid=… ────────── may_have_captures: passed ✓
          │                                 named_for: sid ✓
          │                                 door block: /challenge/state
          │                                 widget → token → /challenge/check
server ───┤ check_person → ok → passed stays true; nothing about the browser
          │ capture content synced over /ws (session cookie names the session)
          │ every field typed here is typed into the real browser
```

---

## 13. Proving it

```bash
python tests/test_door.py            # the block, the keys, the gates, the policy
python tests/test_recaptcha.py       # the four checks, the kinds, the retries
python tests/test_turnstile.py       # the same, for Cloudflare
python tests/test_standalone.py      # the copy, the check, 403 understood
python tests/test_wiring.py          # the Worker, the routes, the zip
node tests/test-sync.js              # the engine: names, frames, policy, tick
python door.py --check               # every page in src/ still carries the door
```

Live, against the real providers (they need a browser and real keys):

```bash
python tests/door_gate_live.py       # answer the question, get the captures
python tests/copy_gate_live.py       # the copy's pass, against a real Worker
python tests/worker_pass_live.py     # the Worker asking the server about a pass
```
