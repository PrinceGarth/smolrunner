# Web Support Implementation Plan

> Written before the game moved to the top of the repository: `games/smolrunner/` below is now the top folder.

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** smolrunner opens simple web pages with or without its helper, and the game is ready for ContentDB.

**Architecture:** `html.lua` turns HTML into the line format that Gopher and Gemini pages already use, extended with `spans` for several links in one line. `web.lua` gets the HTML from the helper's new `/web` request, or straight from Luanti when there is no helper. Places, history and the reader stay as they are, apart from understanding spans.

**Tech Stack:** Lua 5.1/LuaJIT (Luanti 5.12 or newer), Python 3.10 or newer (standard library only), bubblewrap.

**Spec:** `docs/superpowers/specs/2026-12-12-web-support-design.md`. Read it together with this plan.

## Global Constraints

- All paths are relative to the repository root. `MOD` stands for `games/smolrunner/mods/smolrunner`.
- Luanti 5.12 is the oldest supported version. No new dependencies in Lua or Python.
- No site gets special code. Wiby is two ordinary links on the home island.
- The HTTP table from `core.request_http_api()` must never reach a global or another mod.
- Text from a page is always escaped before it goes into `hypertext[]`. Pages cannot choose colours, sizes or texture names.
- Gopher, Gemini and Nex lines from the helper do not change, except that HTML served over them arrives as `source`.
- Limits: 4 MB per page, 20,000 lines, 5 redirects or refreshes, refresh delay of at most 5 seconds.
- Web certificates are always checked. There is no way to skip an error.
- Tests use local servers and saved samples, never live websites.
- Licence: MIT. `ai_disclosure`: `GENERATED`. Player-facing text is plain English in the style of the existing messages.
- Work on a new branch `web-support`, made from the current branch. Commit after each task. Do not push.
- `tests/test_sandbox.py` and `tests/ingame/` cannot run inside another sandbox.

## Review Focus

1. **Addresses with spaces, line breaks or non-ASCII letters** (`href="my page.html"`), common on old sites: the link works, percent-encoded. Pinned in Task 1.
2. **Broken markup** such as `a < b`, an unclosed comment or an unclosed `<script>`: nothing hangs or raises, and text before the mistake survives. Pinned in Task 4.
3. **Very deep or very large markup** (200,000 unclosed `<b>` or `<div>` tags): finishes within 2 seconds without a stack overflow. Pinned in Task 4.
4. **A page with nothing readable**, because it needs JavaScript or is empty: the player is told so and can open it in the web browser, instead of seeing an empty window. Pinned in Task 6.
5. **A server that compresses although it was not asked to**: the helper unpacks gzip and deflate, and the 4 MB limit applies to the unpacked size. Pinned in Task 8.

## Files

| File | Responsibility |
|---|---|
| `MOD/url.lua` (new) | Pure address functions: resolve, parent, folder guess, form query |
| `MOD/html.lua` (new) | Pure: bytes to UTF-8, HTML to lines |
| `MOD/web.lua` (new) | Fetch a web address and make a page of it |
| `MOD/layout.lua`, `reader.lua`, `nav.lua` | Understand spans and search forms |
| `MOD/fetcher.lua`, `init.lua`, `home.lua` | Connect the new parts; behaviour without the helper |
| `helper/smolhelper/web.py` (new) | HTTP and HTTPS for the helper |
| `helper/smolhelper/fetch.py`, `server.py`, `parse.py` | `/web`, and HTML passed on as source |
| `smolrunner` | Certificates in the sandbox; own game ID |
| `tools/make_release.py` (new) | ContentDB zip |
| `tests/test_url.lua`, `test_html.lua`, `test_web.lua`, `test_reader.lua`, `test_release.py`, `tests/ingame/test_web.py` (new) | Tests |

Lua tests follow `tests/test_layout.lua`: plain `assert`, run with `luajit tests/<name>.lua`, and print `<name>: ok` at the end.

---

### Task 1: Addresses (`url.lua`)

**Files:** Create `MOD/url.lua`, `tests/test_url.lua`

**Interfaces — Produces** (module table, also stored as `smolrunner.url`):
- `url.join(base, ref) -> string|nil`: absolute address without fragment. `nil` if `ref` is only a fragment, has the scheme `javascript`, `data` or `mailto`, or is relative to a `gopher:` base (the item type makes normal joining wrong there).
- `url.parent(address) -> string|nil`: one level up; `nil` at the root of a site.
- `url.folder_guess(address) -> string`: adds `/` to the path if its last part has no dot and no final slash; drops the query.
- `url.with_query(address, pairs) -> string`: replaces the query; `pairs` is a list of `{name, value}`. Spaces become `+`.

The file has to load in three places: the game, Luanti's async environment and plain LuaJIT. It therefore ends with:

```lua
smolrunner = rawget(_G, "smolrunner") or {}
smolrunner.url = url
return url
```

- [ ] **Step 1: Write the failing test**

```lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local url = dofile(dir .. "/../games/smolrunner/mods/smolrunner/url.lua")
local function same(got, want) assert(got == want, ("got %s, want %s"):format(tostring(got), tostring(want))) end

local base = "http://h.org/a/b.html?q=1"
for ref, want in pairs({
	["c.html"] = "http://h.org/a/c.html", ["../c"] = "http://h.org/c", ["../../../c"] = "http://h.org/c",
	["/c"] = "http://h.org/c", ["//x.org"] = "http://x.org/", ["?p=2"] = "http://h.org/a/b.html?p=2",
	["./"] = "http://h.org/a/", ["c.html#top"] = "http://h.org/a/c.html", ["HTTPS://X.org/Y"] = "https://x.org/Y",
	["gopher://g.org/1/x"] = "gopher://g.org/1/x", [""] = "http://h.org/a/b.html?q=1",
	-- Review Focus 1
	["my page.html"] = "http://h.org/a/my%20page.html", ["  c.html \n"] = "http://h.org/a/c.html",
	["a\nb.html"] = "http://h.org/a/ab.html", ["\195\169.html"] = "http://h.org/a/%C3%A9.html",
	["a%20b"] = "http://h.org/a/a%20b", ["100%.html"] = "http://h.org/a/100%25.html",
}) do same(url.join(base, ref), want) end
for _, ref in ipairs({"#top", "javascript:x()", "JavaScript:x()", "mailto:a@b.c", "data:text/html,x"}) do
	same(url.join(base, ref), nil)
end
same(url.join("http://h.org", "x"), "http://h.org/x")
same(url.join("gopher://h.org/h/a/b.html", "c.html"), nil)
same(url.join("gopher://h.org/h/a/b.html", "http://x.org/"), "http://x.org/")

same(url.parent("http://h.org/a/b.html"), "http://h.org/a/")
same(url.parent("http://h.org/a/"), "http://h.org/")
same(url.parent("http://h.org/?q=1"), nil)
same(url.parent("http://h.org"), nil)

same(url.folder_guess("http://h.org/~me"), "http://h.org/~me/")
same(url.folder_guess("http://h.org/a.html?x=1"), "http://h.org/a.html")
same(url.folder_guess("http://h.org"), "http://h.org/")

same(url.with_query("http://h.org/s?old=1", {{"lang", "en"}, {"q", "a b&c\195\169"}}), "http://h.org/s?lang=en&q=a+b%26c%C3%A9")
print("url: ok")
```

- [ ] **Step 2:** Run `luajit tests/test_url.lua`. Expected: fails, `url.lua` cannot be opened.
- [ ] **Step 3:** Implement the four functions with RFC 3986 dot-segment removal. Scheme and host become lower case.
- [ ] **Step 4:** Run it again. Expected: `url: ok`.
- [ ] **Step 5:** Commit `Add address functions for web pages`.

---

### Task 2: Several links in one line, in the layout

**Files:** Modify `MOD/layout.lua` (`exhibits`, `count_links`), `MOD/nav.lua` (`text_size`); test `tests/test_layout.lua`

**Interfaces — Produces:**
- A line may have `spans = {{s, url?, icon?, b?, i?, mono?}, …}`. `line.s` is then the whole text.
- A `link` line or exhibit may have `ask = {field, hidden = {{name, value}, …}, prompt}` (a search form).
- `layout.text_size(page) -> number`: bytes of text that are not part of a link. Replaces the local function in `nav.lua`, so that it can be tested.

- [ ] **Step 1: Add failing tests** before the first `print` in `tests/test_layout.lua`

```lua
-- A web paragraph: its text becomes a sign, then every link in it a thing.
local function span(s, to) return {s = s, url = to, icon = to and "web"} end
local web = {format = "html", url = "http://h/", lines = {
	link("first"),
	{t = "text", s = "See one and two", spans = {span("See "), span("one", "http://h/1"), span(" and "), span("two", "http://h/2")}},
	{t = "link", s = "one again", url = "http://h/1", icon = "web"},
	{t = "link", s = "Search", url = "http://h/1", icon = "search", ask = {field = "q", hidden = {}, prompt = "Search"}},
}}
local e = layout.exhibits(web)
assert(#e == 5)
assert(e[2].icon == "info" and e[2].name == "See one and two" and e[2].line == 2)
assert(e[3].name == "one" and e[3].url == "http://h/1" and e[3].number == 2)
assert(e[4].name == "two")
assert(e[5].ask.field == "q", "a search form is not a repeated link")
assert(layout.count_links(web) == 5)
assert(layout.text_size(web) == #"See " + #" and ")

-- Only web pages drop repeated links; menus stay exactly as they were served.
local twice = {format = "menu", url = "gopher://h/", lines = {link("a"), link("a")}}
assert(#layout.exhibits(twice) == 2)
```

- [ ] **Step 2:** Run `luajit tests/test_layout.lua`. Expected: an assertion fails.
- [ ] **Step 3:** Implement. On `format == "html"` pages, a link whose address already has an exhibit is skipped, unless it has `ask`. Repeats are tracked over the whole page before it is split into parts.
- [ ] **Step 4:** Run it again. Expected: all three `ok` lines.
- [ ] **Step 5:** Commit `Let one line hold several links`.

---

### Task 3: Inline links and search forms in the reader

**Files:** Modify `MOD/reader.lua`, `MOD/nav.lua`; create `tests/test_reader.lua`

**Interfaces:**
- Consumes: spans and `ask` from Task 2; `url.with_query` from Task 1.
- Produces:
  - `reader.line_markup(line, number, size, next_pre) -> string`: markup for one line. `reader.page` uses it for every line.
  - `reader.picked(page, action) -> link|nil`: turns `"action:l3"` or `"action:l3_2"` into that line or span, or `nil` if it has no `url`.
  - `nav.follow(player, link, title)`: opens `link.url`; if `link.ask` exists, it first asks with `reader.input`.
  - `nav.open` accepts `opts.search`, which sets `page.search = true` on the page that arrives.

- [ ] **Step 1: Write the failing test.** Stub `core` with `formspec_escape`, `register_on_leaveplayer` and `register_on_player_receive_fields`, and `smolrunner` with an empty `home`, then load `reader.lua`.

```lua
local line = {t = "text", s = "See <b>one</b> & two", spans = {
	{s = "See "}, {s = "<b>one</b>", url = "http://h/1", b = true}, {s = " & "}, {s = "two", url = "http://h/2"}}}
local out = reader.line_markup(line, 7, 16)
assert(out:find("<action name=l7_2><b>\\<b\\>one\\</b\\></b></action>", 1, true), out)
assert(out:find("<action name=l7_4>two</action>", 1, true))

-- A page cannot add markup of its own, in any kind of line.
for _, t in ipairs({"text", "pre", "h1", "h2", "h3", "quote", "list", "link"}) do
	local evil = "<action name=l1>x</action><img name=y.png>\\"
	for _, l in ipairs({{t = t, s = evil, url = "http://h/"}, {t = t, s = evil, spans = {{s = evil}}}}) do
		local text = reader.line_markup(l, 1, 16)
		assert(not text:find("[^\\]<img") and not text:find("^<img"), t .. ": " .. text)
	end
end

local page = {lines = {{t = "link", s = "a", url = "http://h/a"}, line, {t = "text", s = "no link"}}}
assert(reader.picked(page, "action:l1").url == "http://h/a")
assert(reader.picked(page, "action:l2_4").url == "http://h/2")
for _, bad in ipairs({"action:l2", "action:l2_1", "action:l3", "action:l9", "action:l2_99", "x"}) do
	assert(reader.picked(page, bad) == nil, bad)
end
print("reader: ok")
```

- [ ] **Step 2:** Run `luajit tests/test_reader.lua`. Expected: fails, `line_markup` is nil.
- [ ] **Step 3:** Implement `line_markup` and `picked`, and use them in `reader.page` and the form handler. `pre` lines keep the padding of `mono()`; for spans, the padding goes after the last one.
- [ ] **Step 4:** Implement `nav.follow`. Use it in `nav.activate` and the reader's link handling. The input window of an `ask` link opens `url.with_query(link.url, pairs)` with `opts.search = true`, where `pairs` is `ask.hidden` followed by `{ask.field, answer}`.
- [ ] **Step 5:** In `reader.page`, web pages (`^https?://`) get `button_url[14,12.5;4,0.8;web;Open in web browser;<url>]`. `reader.error` gets the same button for web addresses, at `[4,4.2;4.5,0.8]`. In `nav.receive`, `html` pages keep their own title, as `gemtext` pages do. In `nav.enter`, long `html` pages also open in the reader, as `gemtext` pages do.
- [ ] **Step 6:** Run `luajit tests/test_reader.lua && luajit tests/test_layout.lua`. Expected: all `ok`.
- [ ] **Step 7:** Commit `Show inline links and ask for search words`.

---

### Task 4: HTML text (`html.lua`, first half)

**Files:** Create `MOD/html.lua`, `tests/test_html.lua`

**Interfaces — Produces** (module table, also stored as `smolrunner.html`, with the same ending as `url.lua`; it finds `smolrunner.url` the same way, so `url.lua` has to be loaded first):
- `html.decode(bytes) -> string`: valid UTF-8, always.
- `html.parse(source, address, final) -> {title, lines, refresh}`: `source` is UTF-8. `final` is true if `address` is known to be the final one after redirects. `title` may be nil.
- `html.plain(text) -> lines`: plain text as `pre` lines.

**Approach:** one forward scan with `string.find`, never recursion. Open elements are counted, not nested: one counter each for bold, italic, mono, `pre`, quote and skipped elements. Work must stay linear in the input size.

- [ ] **Step 1: Write the failing test** with a helper `show(source)` that returns the lines as `"t:s"`, joined by `|`.

```lua
-- Blocks and whitespace
same(show("<h1>Hi</h1><p>a\n  b</p><p>c<br>d"), "h1:Hi|text:a b|text:c|text:d")
same(show("<h5>x</h5><ul><li>a<li>b</ul><blockquote>q</blockquote>"), "h3:x|list:a|list:b|quote:q")
same(show("<pre>a  b\n c</pre>"), "pre:a  b|pre: c")
same(show("<table><tr><td>a<td>b<tr><td>c</table>"), "text:a|text:b|text:c")
same(show("a<!-- x --><script>if (a<b) {}</script><style>p{}</style>b"), "text:ab")
same(show("<noscript>n</noscript><blink>k</blink><P>U"), "text:nk|text:U")
same(show("<p hidden>x</p><div style='display: none'>y<p>z</p></div>a"), "text:a")
same(html.parse("<title>A &amp;\n B</title>x", "http://h/").title, "A & B")
-- Entities
same(show("&amp; &lt;p&gt; &eacute; &#233; &#xE9; &#150; &nope; AT&T &#0; &#x110000;"),
	"text:& <p> \195\169 \195\169 \195\169 \226\128\147 &nope; AT&T \239\191\189 \239\191\189")
-- Styles
local spans = html.parse("a <b>b <i>c</i></b> <tt>d</tt>", "http://h/").lines[1].spans
assert(spans[2].b and not spans[2].i and spans[3].b and spans[3].i)
-- Encodings
same(html.decode("\239\187\191x"), "x")
same(html.decode("caf\233 \147x\148"), "caf\195\169 \226\128\156x\226\128\157")
same(html.decode("caf\195\169"), "caf\195\169")
same(html.decode('<meta charset="iso-8859-1">\195\169'), '<meta charset="iso-8859-1">\195\131\194\169')
same(html.decode('<meta charset=utf-8>\233'), '<meta charset=utf-8>\239\191\189')
-- Review Focus 2: broken markup
same(show("a < b <p>c"), "text:a < b|text:c")
same(show("a<!-- never closed"), "text:a")
same(show("a<script>never closed"), "text:a")
same(show("a<p class='never closed"), "text:a")
same(show("</b></div></pre>a"), "text:a")
-- Review Focus 3: size
for _, tag in ipairs({"<b>", "<div>", "<", "<a href=x>", "&", "<!--", "<p ", "<pre>", "<li>"}) do
	local start = os.clock()
	html.parse(tag:rep(200000), "http://h/")
	assert(os.clock() - start < 2, tag .. " is too slow")
end
assert(#html.parse(("<p>x"):rep(30000), "http://h/").lines == 20001)
```

- [ ] **Step 2:** Run `luajit tests/test_html.lua`. Expected: fails, `html.lua` cannot be opened.
- [ ] **Step 3:** Implement `decode`, `plain` and the text part of `parse`. Entities are the 252 of HTML 4. Codes 128 to 159 are read as Windows-1252, as browsers do. A page that is cut ends with the helper's line `[Page cut off here: too long]`. Control characters are dropped.
- [ ] **Step 4:** Run it again. Expected: `html: ok`.
- [ ] **Step 5:** Commit `Read the text of HTML pages`.

---

### Task 5: HTML links, pictures, frames and forms (`html.lua`, second half)

**Files:** Modify `MOD/html.lua`, `tests/test_html.lua`

**Interfaces:**
- Consumes: `url.join`, `url.folder_guess`.
- Produces: spans and `link` lines with `icon`; `ask` as defined in Task 2; `refresh = {url, delay}`.

- [ ] **Step 1: Add failing tests.** `links(source, address, final)` lists every link of a page as `"name>url>icon"`, joined by `|`.

```lua
same(links('<p>See <a href="x">my <b>page</b></a> now'), "my page>http://h/a/x>web")      -- base: http://h/a/b.html
same(html.parse('<p><a href="x">only</a>', B).lines[1].t, "link")
same(html.parse('<pre>1 <a href="x">x</a>\n2</pre>', B).lines[1].t, "pre")
same(links('<a href="#top">t</a><a href="javascript:x">j</a><a name="n">n</a>'), "")
same(links('<a href="x"></a>'), "")
same(links('<a href="a.png">p</a> <a href="a.txt">t</a> <a href="a.zip">z</a> <a href="gemini://g/">g</a>'),
	"p>http://h/a/a.png>image|t>http://h/a/a.txt>text|z>http://h/a/a.zip>binary|g>gemini://g/>capsule")
-- Pictures
same(links('<img src="cat.gif" alt="A cat"><img src="dog.gif"><img src="dot.gif" width=1 height=1>'),
	"A cat>http://h/a/cat.gif>image|dog.gif>http://h/a/dog.gif>image")
same(links('<a href="x"><img src="cat.gif" alt="A cat"></a>'), "A cat>http://h/a/x>web")
-- Frames and image maps
same(links('<frameset><frame src="menu.html" name="Menu"><frame src="main.html"></frameset>'),
	"Menu>http://h/a/menu.html>web|main.html>http://h/a/main.html>web")
same(links('<map><area href="n.html" alt="North"></map>'), "North>http://h/a/n.html>web")
-- Where relative links start
same(links('<base href="/z/"><a href="x">x</a>'), "x>http://h/z/x>web")
same(links('<a href="x">x</a>', "http://h/~me"), "x>http://h/~me/x>web")
same(links('<a href="x">x</a>', "http://h/~me", true), "x>http://h/x>web")
same(links('<link rel=canonical href="http://h/c/"><a href="x">x</a>', "http://h/q"), "x>http://h/c/x>web")
same(links('<link rel=canonical href="http://evil/"><a href="x">x</a>', "http://h/q/"), "x>http://h/q/x>web")
-- Search forms
local form = html.parse([[<form action="/s"><input type=hidden name=l value=en><input name=q placeholder="Words">
	<input type=submit></form>]], B).lines[1]
assert(form.t == "link" and form.icon == "search" and form.url == "http://h/s" and form.ask.field == "q")
assert(form.ask.hidden[1][1] == "l" and form.ask.hidden[1][2] == "en" and form.ask.prompt == "Words")
for _, other in ipairs({'<form method=post><input name=q></form>', '<form><input name=a><input name=b></form>',
	'<form><input type=password name=p></form>', '<form><input name=q><textarea name=t></textarea></form>',
	'<form><input name=q><select name=s></select></form>'}) do
	same(links(other), "")
end
-- Refresh
local r = html.parse([[<meta http-equiv="Refresh" content="0; URL='/n'">]], B).refresh
assert(r.url == "http://h/n" and r.delay == 0)
assert(html.parse('<meta http-equiv=refresh content=30>', B).refresh == nil)
```

- [ ] **Step 2:** Run `luajit tests/test_html.lua`. Expected: a link test fails.
- [ ] **Step 3:** Implement. The icon for an address follows `icon_for_url` in `helper/smolhelper/parse.py`, including its `EXTENSIONS`; web addresses without a known ending get `web`. The prompt is the placeholder, else `Search <host>`. A form without `action` uses the page address. An unclosed form ends with the page.
- [ ] **Step 4:** Run it again. Expected: `html: ok`.
- [ ] **Step 5:** Commit `Read links, pictures, frames and search forms from HTML`.

---

### Task 6: From an address to a page (`web.lua`)

**Files:** Create `MOD/web.lua`, `tests/test_web.lua`

**Interfaces:**
- Consumes: `html.*`, `url.parent`.
- Produces: the file is loaded as `loadfile("web.lua")(http, helper_get)` and returns `web`. `helper_get(path, callback)` is nil without the helper; its callback gets Luanti's HTTP result.
  - `web.open(address, callback)`: calls back with a page of kind `page`, `image`, `external` or `error`.
  - `web.render(page, final, callback)`: parses `page.source`, then sets `lines`, `title`, `up` and `format = "html"`, and removes `source`.
  - `web.sniff(data) -> "html"|"text"|"other"`.

- [ ] **Step 1: Write the failing test.** Stub `core`: `urlencode`, `parse_json` (a table lookup), `settings` (`get_bool`), `is_singleplayer`, and `handle_async(f, cb, ...)` that runs `cb(f(...))` at once. The fake `http.fetch` answers from a table `site[url] = {code, data}` and records what was requested.

```lua
same(web.sniff("\n <!DOCTYPE html>"), "html") same(web.sniff("<p>x"), "html") same(web.sniff("a <- b"), "text")
for _, magic in ipairs({"\137PNG\r\n", "\255\216\255", "GIF89a", "%PDF-", "PK\3\4", "\31\139", "a\0b"}) do
	same(web.sniff(magic), "other")
end

site["http://h/"] = {200, "<title>T</title><p>x <a href=y>y</a>"}
local page = open("http://h/")
assert(page.kind == "page" and page.format == "html" and page.title == "T" and page.url == "http://h/" and page.up == nil)
site["http://h/a.txt"] = {200, "x\ny"}
assert(open("http://h/a.txt").lines[2].s == "y" and open("http://h/a.txt").up == "http://h/")
site["http://h/a.gif"] = {200, "GIF89a"}
assert(open("http://h/a.gif").kind == "external")
site["http://h/gone"] = {404, "<p>no"}
assert(open("http://h/gone").kind == "error" and open("http://h/gone").message:find("404"))
site["http://h/big"] = {200, ("x"):rep(4 * 1024 * 1024 + 1)}
assert(open("http://h/big").message:find("4 MB"))

-- Forwarding pages: the last address counts, a loop ends, a slow one stays.
site["http://h/go"] = {200, '<meta http-equiv=refresh content="0;url=http://h/">'}
assert(open("http://h/go").url == "http://h/")
site["http://h/l1"] = {200, '<meta http-equiv=refresh content="0;url=l2">'}
site["http://h/l2"] = {200, '<meta http-equiv=refresh content="0;url=l1">'}
assert(open("http://h/l1").message:find("too many"))
site["http://h/slow"] = {200, 'x<meta http-equiv=refresh content="9;url=http://h/">'}
assert(open("http://h/slow").url == "http://h/slow")

-- Review Focus 4: nothing readable
site["http://h/js"] = {200, "<script>app()</script><div id=root></div>"}
assert(open("http://h/js").kind == "error" and open("http://h/js").message:find("JavaScript"))

-- A shared server without the helper does not fetch unless its owner allows it.
singleplayer = false
requested = {}
assert(open("http://h/").message:find("smolrunner_web_without_helper") and #requested == 0)
allowed = true
assert(open("http://h/").kind == "page")
```

Then load `web.lua` again with a fake `helper_get` and check that `/web?url=…` is requested; that `{url, type = "text/html", text}` becomes a page resolved against the returned `url` without a folder guess; that `image`, `external` and `error` answers are passed through unchanged; and that the shared server rule does not apply.

- [ ] **Step 2:** Run `luajit tests/test_web.lua`. Expected: fails, `web.lua` cannot be opened.
- [ ] **Step 3:** Implement. `http.fetch` gets `timeout = 30`. A refresh is only followed to `http` and `https` addresses; one to another protocol becomes a page with a single link. The function given to `core.handle_async` must not use upvalues: it takes `(source, address, final, decode)` and uses the global `smolrunner.html`. The message for an empty page is: `There is no readable text on this page. It may need JavaScript. You can open it in your web browser.`
- [ ] **Step 4:** Run it again. Expected: `web: ok`.
- [ ] **Step 5:** Commit `Fetch web pages with or without the helper`.

---

### Task 7: The game without its helper

**Files:** Modify `MOD/init.lua`, `MOD/fetcher.lua`, `MOD/nav.lua`, `MOD/home.lua`, `MOD/reader.lua`; create `games/smolrunner/settingtypes.txt`, `tests/ingame/test_web.py`; modify `tests/ingame/rig.py`

**Interfaces:**
- Consumes: `web.open`, `web.render`, `nav.follow`.
- Produces: `fetcher.has_helper` and `fetcher.can_fetch` (booleans); `Rig.start_server(helper=True, http=True)`; `Client.click_at(x, y)` if clicking an inline link needs it.

- [ ] **Step 1: Extend the rig.** With `helper=False`, `start_server` writes its own configuration and starts the engine directly on the repository's game: `LUANTI_GAME_PATH=<root>/games`, `--server`, `--gameid smolrunner`, with `smolrunner_web_without_helper = true`. `secure.http_mods = smolrunner` is only written if `http=True`. Add a `serve_http(pages)` helper based on `http.server`, where `pages` maps a path to `(status, headers, body)`.
- [ ] **Step 2: Write the failing in-game test**, class `WithoutHelper`:
  - `test_page`: open a local page with a paragraph holding two links. The address is right, `STANDS_AS % "places"` gives the number of exhibits, and `click_link(2)` opens the linked page.
  - `test_inline_link`: `N.read(p)` shows a window containing `<action name=l`. Then send the fields `{body = "action:l1_2"}` through the registered `on_player_receive_fields` handlers, and expect the second link's address.
  - `test_search_form`: open the form's exhibit, type `gopher holes`, and expect `/s?q=gopher+holes` and the `spiral` layout.
  - `test_needs_helper`: opening `gopher://x/` shows a window with `needs the smolrunner helper`.
  - `test_default_scheme`: opening `127.0.0.1:<port>/` reports a failure for `https://127.0.0.1:<port>/`.
  - Class `WithoutNetwork` (`http=False`): the home page's `sign` contains `secure.http_mods`.
- [ ] **Step 3:** Run `python3 tests/ingame/test_web.py`. Expected: FAIL, the web page opens as "external".
- [ ] **Step 4: Implement.**
  - `init.lua`: load `url.lua` and `html.lua`, and register both with `core.register_async_dofile`, in this order. `fetcher.lua` loads `web.lua`, so that the HTTP table stays inside.
  - `fetcher.lua`: `has_helper` means that `smolrunner_token` is not empty. `fetcher.page` sends `^https?://` to `web.open`, and an answer with `source` to `web.render(page, true, callback)`. Without the helper, other schemes give this error: `This address needs the smolrunner helper, a small program that is installed separately. You can get it at https://github.com/PrinceGarth/smolrunner`.
  - `nav.open`: without the helper, an address without `://` that does not start with `about:` gets `https://` in front.
  - The message for missing network permission becomes: `This game may not use the network yet. In Luanti's settings, turn on "Show advanced settings", search for "http" and add smolrunner to "HTTP mods". Then start the game again. The setting is called secure.http_mods.` It is also the sign on the home island if `can_fetch` is false.
  - `home.lua`: a group `{"The small web"}` after the greeting, with `{"Wiby: search the small web", "https://wiby.me/", "web"}` and `{"Surprise me: a random small site", "https://wiby.me/surprise/", "web"}`. `icon_for` returns `web` for web addresses.
  - `reader.external`: for web addresses the text is `This cannot be shown here. You can open it in your web browser.` `reader.address` is labelled `Web, Gopher, Gemini or Nex address`.
  - `settingtypes.txt`: `smolrunner_web_without_helper (Web pages on shared servers without the helper) bool false`, with a comment that says players could then open addresses in the server's own network.
- [ ] **Step 5:** Run `python3 tests/ingame/test_web.py`, `python3 tests/ingame/test_protocols.py` and all Lua tests. Expected: PASS. Check the setting's real title in Luanti's `builtin/settingtypes.txt` and correct the message if it differs.
- [ ] **Step 6:** Commit `Open web pages in the game without the helper`.

---

### Task 8: Web pages through the helper

**Files:** Create `helper/smolhelper/web.py`; modify `helper/smolhelper/fetch.py`, `server.py`, `parse.py`, `smolrunner` (`sandbox_command`); test `tests/test_helper.py`, `tests/test_sandbox.py`, `tests/ingame/test_web.py`

**Interfaces:**
- Consumes: `Fetcher.connect(host, port, deadline)`, `Fetcher.image_page`, `MAX_BYTES`, `MAX_REDIRECTS`, `TIMEOUT`.
- Produces:
  - `Fetcher.web(url) -> (page, blob)`, where `page` is `{"url", "type": "text/html"|"text/plain", "text"}` or a page of kind `image`, `external` or `error`.
  - `Fetcher.web_tls`: an `ssl.create_default_context()`, which tests can replace.
  - `GET /web?url=…` on the server, with the same token check and blob handling as `/page`.
  - Gopher `h` items and Gemini `text/html` return `{"kind": "page", "format": "html", "url", "title", "source"}`.

- [ ] **Step 1: Write failing tests**, class `Web` in `tests/test_helper.py`, against a local `http.server`:
  - `test_redirect`: `/old` answers 302 to `/new/`; the result is `url == base + "/new/"`, `type == "text/html"`.
  - `test_redirect_loop`: `"too many" in page["message"]`.
  - `test_encodings`: `charset=koi8-r` in the header, `<meta charset=shift_jis>`, and undeclared Windows-1252 all decode to the right text. The header wins over the meta element.
  - `test_types`: PNG gives kind `image`, `application/zip` gives `external`, `application/json` gives `text/plain`, and status 404 gives an error containing `404`.
  - `test_limit`: a body of 4 MB + 1 gives an error containing `larger than 4 MB`.
  - `test_compressed` (Review Focus 5): a gzip body that was not asked for is unpacked; one that unpacks to 5 MB gives the same error, without unpacking it completely.
  - `test_private_blocked`: with `allow_private=False`, a request for the local server is refused before connecting. For redirects, replace `socket.getaddrinfo` so that `public.test` counts as public and is connected to the local server, which redirects to `127.0.0.1`: refused, and the second address is never requested.
  - `test_certificate`: a self-signed server gives an error containing `certificate`, and no `code` key, so the game offers no "trust" button. With that certificate loaded into `web_tls`, the page opens.
  - `test_html_over_gopher`: an `h` item returns `format == "html"` and the unchanged `source`.
  - `test_http_api` also covers `/web` without a token (403) and with one.
- [ ] **Step 2:** Run `python3 tests/test_helper.py`. Expected: the new tests fail.
- [ ] **Step 3:** Implement `web.py` on `http.client`, with `HTTPConnection.connect` replaced so that it uses `Fetcher.connect`. Every redirect goes through it again. Send `Accept-Encoding: identity` and `User-Agent: smolrunner`. Keep the deadline across redirects. Remove `parse.html`, `_HTML` and `test_html`.
- [ ] **Step 4: Sandbox.** Add `"pki/ca-trust"` and `"ca-certificates"` to the names in `sandbox_command`. In `tests/test_sandbox.py`, add `test_certificates`: inside the sandbox, at least one file from `ssl.get_default_verify_paths()` (`cafile`, or a file in `capath`) can be opened and contains `BEGIN`.
- [ ] **Step 5:** Add the class `WithHelper` to `tests/ingame/test_web.py`. It shares `test_page`, `test_inline_link` and `test_search_form` with `WithoutHelper` through a common base class, and adds `test_gif`: opening a GIF shows a window with `image[`.
- [ ] **Step 6:** Run `python3 tests/test_helper.py`, `python3 tests/test_sandbox.py` and `python3 tests/ingame/test_web.py`. Expected: PASS.
- [ ] **Step 7:** Commit `Fetch web pages through the helper`.

---

### Task 9: The launcher always starts its own copy

**Files:** Modify `smolrunner`, `tests/ingame/rig.py`; test `tests/test_launcher.py`

**Interfaces — Produces:** `GAME_ID = "smolrunner_launcher"`; `prepare_game(data: Path) -> None`; `engine_command` sets `LUANTI_GAME_PATH` to `data/games`.

`prepare_game` makes `data/games/smolrunner_launcher` a symbolic link to `ROOT/games/smolrunner`, replacing a link that points elsewhere, and changes the line `gameid = smolrunner` in an existing `world.mt` to the new ID. Luanti follows links when it lists games, and the Flatpak already gets access to both folders.

- [ ] **Step 1: Write failing tests**, class `OwnGame`:
  - `test_new`: after `prepare_game(data)`, the link's `resolve()` equals `ROOT / "games/smolrunner"`.
  - `test_moved_repository`: an old, broken link is replaced.
  - `test_old_world`: `gameid = smolrunner\nworld_name = smolrunner\nbackend = dummy\n` becomes `gameid = smolrunner_launcher\nworld_name = smolrunner\nbackend = dummy\n`, and a second run changes nothing.
  - `test_real_folder_kept`: if `data/games/smolrunner_launcher` is a real folder, the launcher exits with a message and deletes nothing.
- [ ] **Step 2:** Run `python3 tests/test_launcher.py`. Expected: FAIL, `prepare_game` is missing.
- [ ] **Step 3:** Implement. `WORLD_MT` and `--gameid` use `GAME_ID`. `prepare_game` runs after `carry_over`, whose result stays unchanged.
- [ ] **Step 4:** Add an in-game check to `tests/ingame/test_web.py`: before the start, put a decoy game `smolrunner` whose `init.lua` calls `error("decoy")` into the engine's user folder. The launcher still reaches the home island.
- [ ] **Step 5:** Run `python3 tests/test_launcher.py`, `python3 tests/ingame/test_web.py` and `python3 tests/ingame/test_two_players.py`. Expected: PASS.
- [ ] **Step 6:** Commit `Start the launcher's own copy of the game`.

---

### Task 10: The ContentDB package

**Files:** Create `LICENSE`, `games/smolrunner/LICENSE`, `games/smolrunner/README.md`, `games/smolrunner/.cdb.json`, `games/smolrunner/screenshot.png`, `tools/make_release.py`, `tests/test_release.py`; modify `games/smolrunner/game.conf`, `README.md`, `.gitignore`

**Interfaces — Produces:** `tools/make_release.py [--output dist/smolrunner.zip]`, which runs `git archive --format=zip HEAD:games/smolrunner`. It refuses to run if `games/smolrunner` has uncommitted changes.

- [ ] **Step 1: Write the failing test.** Build the zip in a temporary folder and check:

```python
names = set(zipped.namelist())
self.assertLessEqual({"game.conf", "LICENSE", "README.md", ".cdb.json", "screenshot.png", "settingtypes.txt"}, names)
self.assertFalse([n for n in names if "helper" in n or n.endswith((".py", ".pyc"))])
meta = json.loads(zipped.read(".cdb.json"))
self.assertEqual((meta["type"], meta["name"], meta["licenses"], meta["ai_disclosure"]),
                 ("GAME", "smolrunner", ["MIT", "Apache-2.0"], "GENERATED"))
self.assertIn("secure.http_mods", meta["long_description"])
self.assertIn("min_minetest_version = 5.12", zipped.read("game.conf").decode())
self.assertEqual(Path(ROOT, "LICENSE").read_text(), Path(ROOT, "games/smolrunner/LICENSE").read_text())
```

- [ ] **Step 2:** Run `python3 tests/test_release.py`. Expected: FAIL, `make_release.py` is missing.
- [ ] **Step 3: Write the files.**
  - `LICENSE`: the MIT text with `Copyright (c) 2026 PrinceGarth`, followed by the credits: the `smolrunner_u*.png` letter pictures are drawn from Cousine Bold, Apache License 2.0 (with its full text or a copy next to it), and code and textures were made with Claude (Anthropic) through Claude Code.
  - `game.conf`: the description `Walk the small web in 3D. With a separate helper program, also Gopher, Gemini and Nex.`
  - `.cdb.json`: the keys from the test, plus `title`, `short_description`, `dev_state: "BETA"`, `tags` and `long_description` with the three points under "What new players see" in the spec. Use only tags that exist at `https://content.luanti.org/api/tags/`, and check the licence names at `https://content.luanti.org/api/licenses/`.
  - `screenshot.png`: taken with `Client.screenshot` from a made-up local web page, so that nobody's website is pictured.
  - Both READMEs: web pages, what does not work without the helper, and the network setting. The main one also lists the new tests and `tools/make_release.py`.
  - `.gitignore`: `dist/`.
- [ ] **Step 4:** Commit `Prepare the game for ContentDB`, because the test reads the commit. Run `python3 tests/test_release.py`. Expected: PASS; otherwise fix and amend.
- [ ] **Step 5: Final check.** Unpack the zip into the rig's games folder and run the `WithoutHelper` and `WithoutNetwork` tests against it. Then run every test in the repository once more. Expected: PASS.

Submitting the package to ContentDB, pushing and merging are left to the owner.
