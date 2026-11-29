# Captured pages

Put the HTML files you captured in this folder. Once the browser is open and
Sign In has been clicked, the app opens `src/1.html` as its own document; every
page here is reachable at `/src/<name>.html`.

`5.html` is the page Apple shows when it locks an account instead of asking for
the code. It is not on the way anywhere: the flow sends a person there when the
browser says those words, and they stay there. Which words, and which page, is
said in `flow.json` (`"blocked": {"says": …, "go": "/src/5.html"}`).

What the server does with them: **three things, and all three are so that the
page can be used.**

```html
<script src="/sync.js"></script>
```

The tag is how typing, clicks and navigation reach the server. It goes in
before `</head>` (or after `<body>` when the page has no head), and the file
on disk is never written to.

The other two are needed because a capture is a copy of a page that had its
own restrictions, and those restrictions were written for a page with no
engine in it:

- **The page's own `Content-Security-Policy` is extended, not edited.** A
  SingleFile capture carries `default-src 'none'`, which refuses the engine
  and its socket. `script-src` gains `'self'` and `connect-src` is added;
  everything the capture forbade stays forbidden, so the page still renders
  exactly as it was captured. The policy of the nested document inside an
  `<iframe srcdoc>` is left alone. The same policy, in the file, already names
  Google's widget (`https://www.google.com/recaptcha/`,
  `https://www.gstatic.com/recaptcha/`, `https://challenges.cloudflare.com/`)
  — see *The question at the door*, below.
- **A frame the capture carries is given the page's own origin**
  (`allow-same-origin` is added to its sandbox). The sign-in form in a
  SingleFile export lives in such a frame, and without this the page cannot
  reach it at all — not its fields, not its buttons, nothing.

No meta is rewritten by the server, no script is stripped, and nothing is
written to these files while the app runs. What these files carry that the
capture did not is written here once, by a script, before the app starts: the
font (see below) — and the question at the door.

## The question at the door

Every page here carries Google's reCAPTCHA in the page itself: four `meta`
tags saying which question is being asked and with which key, a card that is
kept off the screen, and the script that asks it. It is written by `door.py`
in the repository root, once, and put into every capture — the five pages
cannot drift apart, and the tests say so. Refresh a capture and it needs the
same put back:

    python3 door.py            # (only the tests do this; see below)

The block goes before the page's own `<body>`, so the question is read and
asked before the engine that waits for it. **It happens in the background.**
The invisible kind of reCAPTCHA answers on its own and shows nothing, so the
card stays off the screen and the person on the page sees the page: the check
is made, the answer is sent, and nobody is told about it. The one thing left on
the screen is Google's own badge, kept visible, which is what says a check was
made.

The card comes out only when there is something to do: the checkbox kind of
key draws a box that a person has to tick, and then the card appears with
"Confirm that you are a person." on it. When the answer is good the card goes
away — and a page whose session has already been let in does not wait for the
answer at all: it connects and behaves at once, with the check running
alongside it.

**Every page asks.** The question is not asked once at the launcher and then
forgotten: each page here puts it to the person looking at it, and each answer
is checked on the server. What changes after the launcher is what the answer
is *for*. At the door it opens the browser and hands out the captures
(`/start`); on a page of the sign-in it is a check (`/challenge/check`), which
opens nothing, closes nothing, and does not write the browser down as failed —
a person who has already been let in is not thrown back to the beginning
because Google was unsure of one answer on one page.

**The page never decides.** It asks the question and sends the answer to the
server, which asks Google about it and says whether the session may have the
captures. A page that could say "I am a person" would be worth nothing. And
because the answer is checked on the server, the page has to be allowed to
reach it: the capture's own policy names Google's hosts (it is widened by
`door.py` when the block goes in, and again by the server on the way out), so
a capture served by a folder on a host, a bucket or a CDN still asks — and is
still refused when the answer is not good.

The reCAPTCHA key in the `meta` tags is the public half of the question; the
key that is live is put in afresh by the server every time a page is served, so
a key changed in the panel is in the next page load.

The engine also puts things right at run time, all of them for the screen the
page is shown on rather than for the file: it takes the
`@media (prefers-color-scheme: dark)` rules out of the page's stylesheet (a
capture is a light page, and a phone is usually in dark mode), it reads the
page in Montserrat, and it
sizes the frame the sign-in form sits in to the form inside it — that frame was
captured at a fixed 209px and told not to scroll, which is what cuts off
*Resend code to iPhone* on a narrow screen. It also tells each sign-in field
what it is (`autocomplete`, `inputmode`, `spellcheck`), so the browser can
offer an address it has kept and so does the app's own list of addresses typed
here, and it writes the browser's value into a field that has only just been
focused — the address step, when the person comes back to it with the address
edited on the password step. And it **draws the tick in *Keep me signed in***:
Apple asks for that tick as private-use glyph `\uf30b` from *SF Pro Icons*, a
font only Apple ships, so in a capture the box filled blue and the tick came
out as nothing. The engine draws the stroke itself, in the indicator's own box
and in per cent so it keeps its shape at any size. None of them touches these
files.

The font is the exception, and it is written into these files on purpose: it
travels inside the page as a `data:` URL, so there is nothing to fetch and
nothing to arrive late — a page that draws itself in a fallback and then swaps
Montserrat in is a page that flashes. It is put there by `inline_font.py` in the
repository root, not by hand, so **a refreshed capture needs one command**:

    python3 inline_font.py          # every file here
    python3 inline_font.py --check  # say whether one still needs it

The engine still hands the same face to any page that did not bring its own
copy (served from `/fonts/`), so a capture is never left reading in a font
nobody chose.

The tag only ever lands in the page's own markup. Markup that sits inside a
quoted attribute value is not a place to put it, and a SingleFile export is
full of that: it keeps a whole nested document in `<iframe srcdoc="…">`. That
inner document is left exactly as captured, so the frame still has everything
in it.

**Everything else is served as-is**, so keep stylesheets, scripts, images and
fonts next to the page that references them (relative URLs resolve against
`/src/…`, the same shape the capture had).

## Capturing a file that renders

A page saved with **"Webpage, HTML only"** is one file and nothing else: its
CSS, fonts and images were never downloaded, so on the server it shows up
unstyled with broken spacing. Save with **"Webpage, Complete"** instead and the
stylesheet and images land in a `1_files/` folder beside the HTML; copy both
into `src/` and the relative URLs line up again.

The other half is the page's own JavaScript. A snapshot of a live page keeps the
scripts that built it, and when the snapshot is served those scripts run a
second time against a copy with no Apple backend behind it — which is how a
form that was in the file gets replaced or removed on screen. Fix that at
capture time, not on the server:

1. Load the page in Chrome and let it finish rendering.
2. DevTools → Console, on that page:

   ```js
   document.querySelectorAll("script").forEach((s) => s.remove());
   ```

3. Elements → right-click `<html>` → **Copy → Copy outerHTML**, paste it into
   `1.html` under `<!DOCTYPE html>`.
4. Copy in the `1_files/` folder from a "Webpage, Complete" save.

What is left is the markup exactly as the browser had rendered it, with nothing
in it that can re-run and disturb it. `/sync.js` is then the only script on the
page, and nothing is blocked from loading it.

There is no need to remove the `Content-Security-Policy` meta any more: the
server extends that policy for the engine and leaves the rest of it alone.

`/src/` (no file name) lists what is here, and a missing page says so instead
of showing a bare 404, so a fresh clone with an empty `src/` still explains
itself.

## What stays in sync

| In the page | On the server |
|---|---|
| what you type into a field | the value, kept for the next viewer and the next reload |
| a checkbox, radio or select | its state, same as above |
| a click | relayed to the other viewers as a marker (not replayed) |
| following a link to another `/src/*.html` page | the shared page, so every viewer follows |

The state is in memory: restarting the server clears it. It is deliberately
not written back into these files — these are the captures.

## And the browser behind the page

The page is also wired to the browser the server opened, by id: the field with
the id `account_name_text_field` here is the field with that id there.

| In the page | In the browser |
|---|---|
| a value typed into a field | typed into the field with the same id |
| a value typed into a field with no id | typed into the same place — the third input is the third input |
| a button pressed | pressed in the browser too |
| what the browser is showing | put back into the page's fields |

The value is typed, key by key, not assigned: the widget watches for keys,
and a page nobody has touched does not move on. The letters that arrive
while you are still typing are held back a moment and typed as one, with
the cursor at the end of what is already there.

And what the browser says, the capture says: when the details are wrong,
the complaint — *"Check the account information you entered and try
again."* — shows in the capture too, in the browser's own words, with the
browser's own link and colours. And the capture does not move on to the
next step until the browser has taken the details: a wrong password leaves
you where you are, to be told what is wrong.

So a capture is not a copy you work in — it is the controls for the session
the browser holds. What it cannot do is show a page it has no capture of.

## The flow between the captures

`flow.json` in this folder says which capture leads to which:

```json
{
  "steps": [
    {"page": "/src/1.html", "press": "sign-in", "go": "/src/4.html"},
    {"page": "/src/4.html", "press": "sign-in", "go": "/src/2.html",
     "live": true}
  ]
}
```

`page` is the capture, `press` is the id of the control that was pressed
(`"*"` for any), `go` is the capture the app moves to, and `live` says
whether the press also happens in the browser. A step without `live` leaves
the browser alone — pressing Continue before the form is filled in would
submit an empty form to the site.

Edit it to change the order. A press it does not mention still happens in
the browser, as it always did.
