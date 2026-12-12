-- Run with: luajit tests/test_html.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local mod = dir .. "/../games/smolrunner/mods/smolrunner/"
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
print("html: ok")
