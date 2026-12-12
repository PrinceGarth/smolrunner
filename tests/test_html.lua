-- Run with: luajit tests/test_html.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local mod = dir .. "/../mods/smolrunner/"
dofile(mod .. "url.lua")
local html = dofile(mod .. "html.lua")

local function same(got, want)
	assert(got == want, ("got  %s\nwant %s"):format(tostring(got), tostring(want)))
end
local function show(source)
	local out = {}
	for i, line in ipairs(html.parse(source, "http://h/").lines) do
		out[i] = line.t .. ":" .. line.s
	end
	return table.concat(out, "|")
end

-- Blocks and whitespace
same(show("<h1>Hi</h1><p>a\n  b</p><p>c<br>d"), "h1:Hi|text:a b|text:c|text:d")
same(show("<h5>x</h5><ul><li>a<li>b</ul><blockquote>q</blockquote>"), "h3:x|list:a|list:b|quote:q")
same(show("<pre>a  b\n c</pre>"), "pre:a  b|pre: c")
same(show("<table><tr><td>a<td>b<tr><td>c</table>"), "text:a|text:b|text:c")
same(show("a<!-- x --><script>if (a<b) {}</script><style>p{}</style>b"), "text:ab")
same(show("<noscript>n</noscript><blink>k</blink><P>U"), "text:nk|text:U")
same(show("<p hidden>x</p><div style='display: none'>y<p>z</p></div>a"), "text:a")
same(html.parse("<title>A &amp;\n B</title>x", "http://h/").title, "A & B")
-- Hidden elements without an end tag end where a browser ends them.
same(show("<ul><li hidden>x<li>a</ul>b"), "list:a|text:b")
same(show("<ul><li hidden>x</ul>b"), "text:b")
same(show("<ul><li hidden>x<ul><li>y</ul>z<li>a</ul>"), "list:a")
same(show("<p hidden>x<div>a</div>"), "text:a")
same(show("<div><p hidden>x</div>a"), "text:a")
same(show("<p hidden>x <b>y</b> z</p>a"), "text:a")
same(show("<table><tr><td hidden>x<td>a<tr hidden><td>y<td>z<tr><td>b</table>c"), "text:a|text:b|text:c")
same(show("<table><tr><td hidden>x<table><tr><td>y</table>z</td><td>a</table>"), "text:a")
same(show("<dl><dt hidden>x<dd>a</dl>b"), "text:a|text:b")
same(show("<div hidden>x<p>y</div>a"), "text:a")
-- Numbered lists
same(show("<ol><li>a<li>b <b>c</b></ol><ul><li>d</ul>"), "text:1. a|text:2. b c|list:d")
same(show("<ol start=5><li>a<ul><li>x</ul><li>b<li value=9>c<li>d</ol><li>e"), "text:5. a|list:x|text:6. b|text:9. c|text:10. d|list:e")
same(show("<ol><li><p>a<p>b<li>c</ol>"), "text:1. a|text:b|text:2. c")
same(show("<ol><li><a href=/x>a</a><li>b</ol>"), "link:a|text:2. b")
local numbered = html.parse("<ol><li>a <a href=/x>b</a></ol>", "http://h/").lines[1]
assert(numbered.s == "1. a b" and numbered.spans[1].s == "1. a " and numbered.spans[2].url == "http://h/x")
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
same(html.decode('<meta charset=utf-8>\195\169\233'), '<meta charset=utf-8>\195\169\239\191\189')
-- Some pages say UTF-8 but have never been.
same(html.decode('<meta charset=utf-8>caf\233'), '<meta charset=utf-8>caf\195\169')
-- Microsoft Word likes to write UTF-16.
same(html.decode("\255\254a\0\233\0\61\216\0\222\61\216b\0\0\0\1"), "aé😀\239\191\189b\239\191\189")
same(html.decode("\254\255\0a\32\172"), "a€")
-- Other languages
same(html.decode('<meta charset=iso-8859-2>polsk\177 wersj\234'), '<meta charset=iso-8859-2>polską wersję')
same(html.decode('<meta charset=windows-1250>\185\156 \147'), '<meta charset=windows-1250>ąś “')
same(html.decode('<meta charset=windows-1251>\204\232\240'), '<meta charset=windows-1251>Мир')
same(html.decode('<meta charset=KOI8-R>\237\201\210'), '<meta charset=KOI8-R>Мир')
same(html.decode('<meta charset=iso-8859-7>\225\226'), '<meta charset=iso-8859-7>αβ')
same(html.decode('<meta charset=iso-8859-9>\240\254'), '<meta charset=iso-8859-9>ğş')
same(html.decode('<meta charset=iso-8859-15>\164'), '<meta charset=iso-8859-15>€')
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

-- Menus of bigger sites come after the content
do
	local function arranged(source)
		local page, out = html.parse(source, "http://h/"), {}
		for i, line in ipairs(page.lines) do
			out[i] = (i == page.menu_line and "#" or "") .. line.s
		end
		return table.concat(out, "|")
	end
	local menu = ""
	for i = 1, 15 do
		menu = menu .. "<li><a href=/" .. i .. ">m</a>"
	end
	local m = ("|m"):rep(15)
	local text = "<p>" .. ("Text "):rep(50) .. "</p>"
	local t = ("Text "):rep(50):sub(1, -2)
	same(arranged("<nav>" .. menu .. "</nav>" .. text), t .. "|#Menus of this site" .. m)
	same(arranged("<div role=navigation><div>" .. menu .. "</div></div>" .. text), t .. "|#Menus of this site" .. m)
	same(arranged("Top<main>" .. text .. "<nav>" .. menu .. "</nav>End</main>Foot"), t .. "|End|#Menus of this site|Top" .. m .. "|Foot")
	same(arranged("<main><nav>" .. menu .. "</nav>" .. text), t .. "|#Menus of this site" .. m)
	-- Side columns of small sites are worth seeing; the languages of Wikipedia are a menu.
	same(arranged("<main>" .. text .. "</main><aside>" .. menu .. "</aside>"), t .. m)
	same(arranged("<main><div class='x mw-portlet'>" .. menu .. "</div>" .. text .. "</main>"), t .. "|#Menus of this site" .. m)
	-- Small menus are how one gets around a small site. Old pages have no such marks at all.
	same(arranged("<nav><a href=/1>m</a></nav>" .. text), "m|" .. t)
	same(arranged(menu .. text), m:sub(2) .. "|" .. t)
	-- Nothing but menus, for example because an end tag is missing
	same(arranged("<nav>" .. menu .. text), m:sub(2) .. "|" .. t)
	same(show('<h2>A</h2><span class="mw-editsection">[<a href=/e>edit</a>]</span>b'), "h2:A|text:b")
end

-- Links, pictures, frames and forms
local B = "http://h/a/b.html"
local function links(source, address, final)
	local out = {}
	for _, line in ipairs(html.parse(source, address or B, final).lines) do
		for _, link in ipairs(line.t == "link" and {line} or line.spans or {}) do
			if link.url then
				out[#out + 1] = link.s .. ">" .. link.url .. ">" .. tostring(link.icon)
			end
		end
	end
	return table.concat(out, "|")
end
same(links('<p>See <a href="x">my <b>page</b></a> now'), "my page>http://h/a/x>web")      -- base: http://h/a/b.html
same(html.parse('<p><a href="x">only</a>', B).lines[1].t, "link")
same(html.parse('<pre>1 <a href="x">x</a>\n2</pre>', B).lines[1].t, "pre")
same(links('<a href="#top">t</a><a href="javascript:x">j</a><a name="n">n</a>'), "")
same(links('<a href="x"></a>'), "")
same(links('<p>a<a href="x"> </a>b<a href="y">&nbsp;</a>c'), "")
same(links('<a href="a.png">p</a> <a href="a.txt">t</a> <a href="a.zip">z</a> <a href="gemini://g/">g</a>'),
	"p>http://h/a/a.png>image|t>http://h/a/a.txt>text|z>http://h/a/a.zip>binary|g>gemini://g/>capsule")
same(links('<a href="mailto:a@b.c">Mail</a> <a href="irc://h/x">Chat</a> <a href="telnet://h">T</a> <a href="mailto:a@b.c"></a>'),
	"Mail>mailto:a@b.c>mail|Chat>irc://h/x>other|T>telnet://h>telnet")
-- Names that the page did not give are marked, so that a better one can replace them.
local made_up = html.parse('<p><a href=x><img src=c.gif></a> a <a href=x>X</a><p><img src=d.gif>', B).lines
assert(made_up[1].spans[1].made_up and not made_up[1].spans[3].made_up, "link of a picture")
assert(made_up[#made_up].made_up, "picture")
same(links('<img src="mailto:a@b.c"><iframe src="foo:x"></iframe><base href="mailto:x"><a href="y">y</a>'), "y>http://h/a/y>web")
-- Pictures
same(links('<img src="cat.gif" alt="A cat"><img src="dog.gif"><img src="dot.gif" width=1 height=1>'),
	"A cat>http://h/a/cat.gif>image|dog.gif>http://h/a/dog.gif>image")
-- One without a name is not part of the sentence, and the same one again is only decoration.
same(show('<p><img src="/a.gif" alt="."> Who <b>is</b><img src="/b.gif"> it<img src="/a.gif"><p>B<img src="/b.gif" alt="b">'),
	"link:a.gif|text:Who is it|link:b.gif|text:B")
same(show('<li><img src="/a.gif">One'), "link:a.gif|list:One")
-- A link over several lines is one link, unless it never ends.
same(links('<a href="x"><b>Politicians<br>and UFOs</b></a>'), "Politicians and UFOs>http://h/a/x>web")
assert(#html.parse('<a href="x">' .. ("one line of the page<br>"):rep(30), B).lines > 10)
-- A picture that is also a link is two things: where it leads, and the picture itself.
same(links('<a href="x"><img src="cat.gif" alt="A cat"></a>'),
	"A cat>http://h/a/x>web|Picture: A cat>http://h/a/cat.gif>image")
same(links('<a href="http://wiby.me/"><img src="/about/wiby.gif"></a>'),
	"wiby.me (picture: wiby.gif)>http://wiby.me/>web|Picture: wiby.gif>http://h/about/wiby.gif>image")
same(links('<a href="x"><img src="cat.gif"> My cat</a>'), "My cat>http://h/a/x>web|Picture: cat.gif>http://h/a/cat.gif>image")
same(show('<p>See <a href="/x"><img src="/cat.gif" alt="it"></a> now'), "text:See it now|link:Picture: it")
-- ... but not buttons, thumbnails of the picture it leads to, or the same one again.
same(links('<a href="x"><img src="b.gif" width=88 height=31></a>'), "x (picture: b.gif)>http://h/a/x>web")
same(links('<a href="big.jpg"><img src="small.jpg" alt="Cat"></a>'), "Cat>http://h/a/big.jpg>image")
same(links('<a href="x"><img src="c.gif" width="20%" alt=1></a><a href="y"><img src="c.gif" alt=2></a>'),
	"1 >http://h/a/x>web|2>http://h/a/y>web|Picture: 1>http://h/a/c.gif>image")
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

-- More that old pages do
same(links('<a href="x">a<p>b</a> c'), "a>http://h/a/x>web|b>http://h/a/x>web")
same(links('<a href="x">a <a href="y">b</a>'), "a >http://h/a/x>web|b>http://h/a/y>web")
same(links('<a href="?a=1&amp;b=2&copy=3">x</a>'), "x>http://h/a/b.html?a=1&b=2&copy=3>web")
same(links('<a href="b.html#top">x</a>'), "")
same(links('<a href="gopher://g/0/x">t</a> <a href="gopher://g/7/s">s</a> <a href="nex://n/">n</a> <a href="telnet://t">u</a>'),
	"t>gopher://g/0/x>text|s>gopher://g/7/s>search|n>nex://n/>menu|u>telnet://t>telnet")
same(links('<a href="x" hidden>x</a><img hidden src="a.gif"><img src="data:image/gif;base64,x">'), "")
same(links('<form><input name=q><p><a href="x">x</a></form>'), "Search h>http://h/a/b.html>search|x>http://h/a/x>web")
same(links('<form action=x><input name=q>'), "Search h>http://h/a/x>search")
same(links('<form action="gopher://g/7/x"><input name=q></form><form action="https://w/"><input name=q></form>'),
	"Search w>https://w/>search")
same(html.parse('<h2><a href="x">a</a> b</h2>', B).lines[1].t, "h2")

-- Hidden elements leave the styles around them alone, and a page that hides
-- itself until its script has run is shown.
local bold = html.parse("<b>a <b hidden>x</b> b</b> c", "http://h/").lines[1].spans
assert(bold[1].s == "a b" and bold[1].b and bold[2].s == " c" and not bold[2].b)
same(show("<body style='display:none'>a"), "text:a")

-- Whatever the bytes, the result is valid UTF-8 without control characters.
local function is_valid(s)
	s = s:gsub("[\194-\223][\128-\191]", ""):gsub("\224[\160-\191][\128-\191]", "")
		:gsub("[\225-\239][\128-\191][\128-\191]", ""):gsub("\240[\144-\191][\128-\191][\128-\191]", "")
		:gsub("[\241-\243][\128-\191][\128-\191][\128-\191]", ""):gsub("\244[\128-\143][\128-\191][\128-\191]", "")
	return not s:find("[\128-\255]")
end
math.randomseed(1)
for _ = 1, 300 do
	local bytes = {}
	for i = 1, 60 do
		bytes[i] = string.char(math.random(0, 255))
	end
	local junk = table.concat(bytes)
	for _, start in ipairs({"", "<meta charset=utf-8>", "\239\187\191"}) do
		local text = html.decode(start .. junk)
		assert(is_valid(text))
		for _, line in ipairs(html.parse(text, "http://h/").lines) do
			assert(not line.s:find("%c") and is_valid(line.s))
		end
	end
end
same(html.plain("a\tb\r\nc\27[31md\n\n")[1].s, "a       b")
same(html.plain("a\tb\r\nc\27[31md\n\n")[2].s, "cd")
same(#html.plain("a\tb\r\nc\27[31md\n\n"), 2)

-- Addresses with schemes that the game cannot open are no links, and no errors.
same(links('<img src="chrome-extension://abc/x.png"><iframe src="ms-app://x/y"></iframe>'
	.. '<a href="x"><img src="svn+ssh://h/a"></a><a href="javascript://%0ax()">j</a>'), "")
-- Indented links are still nothing but links.
same(links("<h1>Hi</h1>&nbsp;&nbsp;<a href=a>Home</a><br>&nbsp;<b>&nbsp;</b> <a href=b>&nbsp;News</a>"),
	"Home>http://h/a/a>web|News>http://h/a/b>web")
same(html.parse("&nbsp;&nbsp;<a href=a>Home</a>", B).lines[1].t, "link")
-- A link to the page itself leads nowhere, whichever way the address is written.
same(html.parse("<p><a href='/a/'>Here</a>", "http://h/a").lines[1].t, "text")
same(html.parse("<link rel=canonical href='https://h/'><p><a href='https://h/'>Here</a>", "http://h/").lines[1].t, "text")
same(html.parse("<p><a href='/a/'>There</a>", "http://h/a", true).lines[1].t, "link")
-- Some sites name their front page as the address of every page. That is no help.
local front = html.parse("<link rel=canonical href='http://h/'><p><a href=c.html>C</a><p><a href='/'>Home</a>", "http://h/a/b.html")
same(front.canonical, nil)
same(front.lines[1].url, "http://h/a/c.html")
same(front.lines[2].url, "http://h/")
same(show("<p>&nbsp;<b> a</b>"), "text:a")
same(show("<pre>  <b>a</b></pre>"), "pre:  a")
-- Links that are only a query belong to the page itself, whatever its folder is.
same(links('<a href="?page=2">n</a>', "http://h/search?q=a"), "n>http://h/search?page=2>web")
same(links('<base href="/z/"><a href="?page=2">n</a>', "http://h/search?q=a"), "n>http://h/z/?page=2>web")
-- Entities without a semicolon
same(show("&copy1998 caf&eacute b&nbspx it&#8217s &#xE9; &notin; &notit; &AMP &alpha x"),
	"text:\194\1691998 caf\195\169 b x it\226\128\153s \195\169 \226\136\137 \194\172it; &AMP &alpha x")
same(links('<a href="?a=1&copy1=2&eacute=3">x</a>'), "x>http://h/a/b.html?a=1&copy1=2&eacute=3>web")
-- What stands in for a plugin is there to be read.
same(links('<object data="a.swf"><param name=x><p>No Flash: <a href=m.html>menu</a></object>'), "menu>http://h/a/m.html>web")

-- Crafted pages that are small, or at least within the size limit
local spaces, letters = (" "):rep(200000), ("a"):rep(200000)
local folder = ("a"):rep(3900)
local many = {}
for i = 1, 200000 do
	many[i] = "<a href=" .. i .. ">x</a>"
end
many = table.concat(many)
for name, source in pairs({
	["spaces in an address"] = '<a href="a' .. spaces .. 'b">x</a>',
	["spaces in a refresh"] = '<meta http-equiv=refresh content="0' .. spaces .. '">',
	["a long picture address"] = '<img src="/' .. letters .. '/b">',
	["a long base"] = '<base href="/' .. letters .. '/">' .. many,
	["a folder with a long name"] = '<base href="/' .. folder .. '/">' .. many,
	["many canonical addresses"] = ('<link rel=canonical href="/' .. folder .. '/">' .. "<a href=x>x</a>"):rep(1000),
	["the same long picture"] = '<base href="/' .. folder .. '"><img src="b/' .. folder .. '">' .. ('<img src="">'):rep(200000),
	["many forms"] = '<base href="/' .. folder .. '/">' .. ("<form action=x>"):rep(200000),
	["tabs"] = ("\t"):rep(1000000) .. "x",
	["tabs in pre"] = "<pre>" .. ("\t"):rep(1000000) .. "x",
}) do
	collectgarbage()
	local start = os.clock()
	local page = html.parse(source, "http://h/")
	assert(os.clock() - start < 5, name .. " is too slow")
	for _, line in ipairs(page.lines) do
		assert(#line.s < 20000000, name .. " grows too much")
	end
end
assert(#html.plain(("\t"):rep(1000000) .. "x")[1].s < 1200000, "tabs grow too much")
print("html: ok")
