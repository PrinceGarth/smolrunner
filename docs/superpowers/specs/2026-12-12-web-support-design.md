# Web support for smolrunner, with and without the helper

> Written before the game moved to the top of the repository: `games/smolrunner/` below is now the top folder.

Status: draft, waiting for approval. Nothing here has been built.

Decisions marked **(my call)** were made by Claude while writing this, not by the
project owner. Please check those first.

## Intent

smolrunner should also open ordinary web pages: small, hand-written sites of the
kind found on [Wiby](https://wiby.me). It should work as a plain Luanti game,
without Python, bubblewrap or the launcher. The helper stays a separate, optional
part that adds the protocols Luanti cannot speak.

### Goals

- Open `http://` and `https://` pages as places, and read them in the reader.
- Work without the helper once the player has allowed the game to use HTTP.
- Search Wiby and open a random site from it.
- Use one HTML parser, whichever program fetched the page.
- Make the game ready to be published on [ContentDB](https://content.luanti.org), Luanti's
  content browser, so that people can install it from within Luanti.

### Non-goals

- CSS, JavaScript, cookies, logins, and forms other than simple searches.
- Finding the main content of big modern sites by guessing, as Trafilatura does.
  Only what a page marks itself (`main`, `nav`, `footer`, roles, the portlets of
  MediaWiki) is used: big menus go behind the content, and nothing is dropped.
- FTP. It was considered and dropped.
- Finger and Spartan. They are planned for the helper, do not depend on this
  work, and get their own design.

### This would be a failure if

- Gopher, Gemini or Nex got worse or harder to maintain.
- A web page could create buttons, pictures or colours of its own in the game's
  windows.
- A public server could be used to reach its owner's local network by default.
- A large page froze the game.

## Approaches considered

| Approach | Trade-off |
|---|---|
| **HTML parser in Lua, used with and without the helper (chosen)** | About 450 more lines of Lua, and two ways to fetch. Works without Python. |
| The helper does all web work | About 100 lines of Lua and 100 of Python. The web needs the launcher. |
| Pass HTML to `hypertext[]` with unsupported tags removed | Does not work. `hypertext[]` is its own markup language, shows unknown tags as text, and would let pages insert `<action>` and `<img>`. |
| Convert Gopher and Gemini to HTML first | An extra conversion with no benefit. The line format is already shared. |

## Overview

    gopher/gemini/nex → helper /page ──────────────────→ lines ─┐
                                                                ├→ place / reader
    http/https → helper /web, or Luanti itself → html.lua → lines ┘

Pages keep the format they have now. Only where web pages come from, and one
addition to the line format, are new.

## Line format: several links in one line

A `text`, `list`, `quote` or heading line may carry `spans`:

    {t = "text", s = "See my page & more", spans = {
        {s = "See "},
        {s = "my page", url = "https://…", icon = "web", b = true},
        {s = " & more"},
    }}

- `s` always holds the whole line as plain text, so code that only needs text
  does not have to know about spans.
- A span may have `url` with `icon`, and the styles `b`, `i` and `mono`.
- A block that contains nothing but one link becomes a normal `link` line.
- `pre` lines may have spans too, because old sites often put links in `<pre>`.
- The helper's Gopher, Gemini and Nex lines do not change.

What has to understand spans:

- `layout.lua`: `exhibits()` and `count_links()`. A line with spans first adds its
  text to the current info sign, then adds one exhibit per link, in order.
  Links to the same address within one page appear once **(my call)**.
- `reader.lua`: spans are drawn as inline `<action>` elements named
  `l<line>_<span>`. The existing `l<line>` names stay for `link` lines.
- `nav.lua`: `text_size()` should not count the text of links.

## New Lua files

### `html.lua`: HTML to lines

Pure functions without engine calls, like `layout.lua`, so plain LuaJIT can test
them. `html.parse(source, url)` returns `{title, lines, refresh}`.

- **Blocks:** headings (`h4` to `h6` become `h3`), paragraphs, `div`, `br`, `hr`,
  lists, `blockquote` and `pre`. Whitespace collapses everywhere except in `pre`.
- **Tables:** cells are read in source order, each starting a new line. Old sites
  mostly use tables for layout, so no attempt is made to align columns **(my call)**.
- **Inline:** `a`, `b`/`strong`, `i`/`em`, `code`/`tt`/`kbd`.
- **Images:** a link with the `image` icon, named by its `alt` text or else its file
  name. Images that are 1 or 2 pixels wide or high are skipped. An image
  inside a link supplies the link's name and is also a link of its own, in a line
  after it, unless it is a button (at most 40 pixels) or a thumbnail.
- **Frames:** `frame` and `iframe` become links, as do `area` elements of image maps.
- **Forms:** see "Simple search forms" below.
- **Left out entirely:** comments, `script`, `style`, `template`, other form fields, and
  elements with `hidden` or an inline `display:none`. `noscript` content is kept.
- **Other tags:** the tag is dropped and its text is kept.
- **Entities:** numeric ones, and the named ones of HTML 4. Unknown ones stay as written.
- **Links:** resolved against `<base href>`, else the page address. Fragments are
  removed, and links within the same page become plain text, as do
  `javascript:`, `data:` and the like. `mailto:` and all other schemes that smolrunner
  does not know open a window with the address to copy.
- Broken HTML must never raise an error. At worst it gives ugly lines.
- The result is cut at 20,000 lines, the same limit as in the helper.

### `web.lua`: from an address to a page

- Fetches through the helper if there is one, otherwise through Luanti.
- Decides what the answer is. The helper passes on the content type. Without it, the
  first bytes are checked: known picture, PDF and archive signatures or NUL
  bytes mean "cannot be shown", something that looks like a tag near the start means
  HTML, and anything else is plain text.
- Parses HTML with `core.handle_async`, so big pages do not freeze the game.
  Anything above 4 MB is refused.
- Follows `<meta http-equiv="refresh">` up to 5 times if its delay is at most
  5 seconds and it names a different address. Wiby's random page works this way.
- Sets `up`, so that the "up" control works on web pages.
- Reports status codes of 400 and above as an error page.

`fetcher.page` sends `http` and `https` addresses here and everything else to the helper.

### Simple search forms

Any website's search form works if it is simple enough. No site, Wiby included, gets
special code.

- A form counts as simple if it uses `GET` and has exactly one text or search field. Hidden
  fields are allowed, and their values are sent along. All other forms are left out.
- It becomes one `link` line with the `search` icon, the form's address, and an `ask` table
  with the field name, the hidden values and the prompt. Opening it shows the existing
  input window, and the answer opens the form's address with the values added.
- A page opened this way gets `search = true`, so its links stand in the search spiral.

### Wiby on the home island

The home island gets a group "The small web" with two ordinary links, like the existing
ones for Gopher and Gemini: "Wiby: search the small web" (`https://wiby.me/`) and
"Surprise me" (`https://wiby.me/surprise/`). The second uses the normal refresh rule. It has to
lead to a new site each time, so an address that only forwards is never cached.

## Without the helper

There is no helper if `smolrunner_token` is not set. `secure.http_mods` must contain
`smolrunner`; otherwise the existing message explains how to allow it. That cannot be
automated, because Luanti does not let a game grant itself network access.

- Gopher, Gemini and Nex addresses open a message saying that they need the helper and
  where to get it. Their home island entries stay visible **(my call)**, because they show
  what the helper adds.
- An address typed without a scheme means `https://` instead of `gopher://` **(my call)**.
- Pictures are not shown. Opening one gives the existing "cannot be shown here" window
  with its address.

### What Luanti does not tell us

`http.fetch` returns only the status code and the body. Therefore:

- **Encoding:** taken from a byte order mark or `<meta charset>`. UTF-8, ISO-8859-1 and
  Windows-1252 are supported. If nothing is declared, valid UTF-8 is read as such and
  anything else as Windows-1252. Other encodings will look wrong without the helper.
- **Redirects:** Luanti follows them without giving the final address, so relative links
  could be resolved wrongly. `<base href>` wins, then a `<link rel="canonical">` on
  the same host. Otherwise, an address whose last part has no dot and no final slash is
  treated as a folder, because servers usually redirect those to the version with a
  slash **(my call)**. This can be wrong.

## With the helper

A new request, `GET /web?url=…`, needs the token like the others and returns JSON:

    {"url": "final address", "type": "text/html", "text": "decoded source"}

Pictures return the existing `image` page with a blob, GIFs included. Other file types
return the existing `external` page, and problems return the existing `error` page.

- It uses Python's standard library on top of the existing `connect()`, so the block on
  local addresses applies to every redirect as well. The existing limits for size,
  time and number of redirects apply.
- Web certificates are checked against the system's certificate store. The "trust on first
  visit" rule of Gemini must not apply to them, and errors cannot be skipped.
- **The sandbox must change for this:** on Fedora, the certificates in `/etc/pki/tls/certs`
  are links into `/etc/pki/ca-trust`, which the launcher does not make visible to the helper. It
  has to be added, read-only. `tests/test_sandbox.py` should cover it.
- Gopher items of type `h` and Gemini pages of type `text/html` return their source with
  `format = "html"`, and `html.lua` parses it. The HTML parser in `parse.py`, which loses
  links, is removed.

## In the game

- Web pages behave like Gemini pages: links become things, and a page with much text
  also opens in the reader. A page without links opens only in the reader.
- The reader keeps an "Open in web browser" button for web pages, because some pages will
  not be readable here. The error window gets one too.
- All text from a page is escaped before it goes into `hypertext[]`. Pages cannot choose
  colours, sizes or texture names.
- Bookmarked web pages use the `web` icon.

## Shared servers

Without the helper nothing stops a player from opening addresses in the server's own network.
On a multiplayer server without the helper, web pages are therefore off and explained by a
message. The owner can enable them with the setting `smolrunner_web_without_helper`
(default `false`), whose description names this risk. With the helper, the existing
`--allow-private` rule applies.

## ContentDB

ContentDB distributes only the game. The helper and the launcher stay in the repository and
are installed separately. This work prepares the package; the owner submits it.

### What the package needs

- **A licence: MIT**, chosen by the owner, in a `LICENSE` file in both the repository and the
  game folder. The file also credits Cousine Bold (Apache License 2.0), from which the letter
  pictures are drawn, and the AI tools that made significant parts.
- **An AI disclosure:** `"ai_disclosure": "GENERATED"` in `.cdb.json`, chosen by the owner.
- **A screenshot** of the real game. One with a web page fits best, because that is what
  people get without the helper.
- **`.cdb.json`** in the game folder with type, title, licences, tags, development state and
  long description.
- **`game.conf`:** `min_minetest_version = 5.12`, and a description that no longer says the
  launcher is needed.
- **A README in the game folder** that covers only the game.

### What new players see

The ContentDB description must say plainly that:

1. the game needs network access, which the player gives it by adding `smolrunner` to the
   setting `secure.http_mods`;
2. this version opens web pages, while Gopher, Gemini and Nex need the separate helper;
3. the player's computer contacts the sites they open directly.

If network access is missing, a sign on the home island explains the first point, not just an
error after a click. The game never asks players to turn off mod security, which ContentDB
forbids and which is not needed.

### Making a release

ContentDB expects `game.conf` at the top of a package, but the game is in `games/smolrunner`.
A small script therefore makes a zip of only that folder with
`git archive HEAD:games/smolrunner`, and the owner uploads it **(my call)**. The repository
does not have to be rearranged.

### Two copies on one computer

Luanti uses the first game it finds with a given ID, and it looks in the player's own games
folder before `LUANTI_GAME_PATH`, which the launcher uses. If the ContentDB version is
installed in the profile Luanti uses, `./smolrunner` would silently start that copy, which may not
match the helper. The launcher must therefore start its own copy under a different game ID,
and carry over worlds that were made with the old ID.

## Tests

- The release zip has `game.conf`, `LICENSE` and `.cdb.json` at its top and nothing from the
  helper.
- The unpacked zip in a fresh Luanti profile: without network permission the sign explains the
  setting, and with it a web page opens.
- With a second copy in the player's games folder, the launcher still starts its own.
- `tests/test_html.lua`, run with LuaJIT: blocks, inline links, nested and broken tags,
  entities, encodings, frames, link resolution, hidden elements, refresh, search forms, and markup
  injection attempts.
- `tests/test_layout.lua`: lines with spans, and repeated links.
- `tests/test_helper.py`: `/web` with redirects, encodings, the size limit, blocked local
  addresses on the first request and after a redirect, and an invalid certificate.
- `tests/ingame/`: the same page opened with and without the helper, followed by a click on an
  inline link.

Tests use local servers and saved samples, never live websites.

## Order of work

1. Spans in the layout and the reader.
2. `html.lua`.
3. `web.lua` without the helper, then search forms and the home island.
4. `/web` in the helper, the sandbox change, and removal of the Python HTML parser.
5. README and `settingtypes.txt`.
6. The launcher's own game ID, then the package itself as described under "ContentDB".

## Left to the builder

Function names inside the files, the exact wording of messages, the look of list bullets and
quotes, and how the async call is divided up.
