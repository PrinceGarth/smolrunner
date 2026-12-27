-- Run with: luajit tests/test_web.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local mod = dir .. "/../mods/smolrunner/"

local function same(got, want)
	assert(got == want, ("got  %s\nwant %s"):format(tostring(got), tostring(want)))
end

local singleplayer, allowed = true, false
core = {
	log = function() end,
	urlencode = function(s) return (s:gsub("[^%w]", function(c) return ("%%%02X"):format(c:byte()) end)) end,
	is_singleplayer = function() return singleplayer end,
	settings = {get_bool = function(_, name, default)
		assert(name == "smolrunner_web_without_helper" and default == false)
		return allowed
	end},
	handle_async = function(f, callback, ...)
		-- The real one runs f somewhere else, without its upvalues.
		for i = 1, 20 do
			assert(not debug.getupvalue(f, i), "the function for handle_async has upvalues")
		end
		callback(f(...))
	end,
}
dofile(mod .. "url.lua")
dofile(mod .. "html.lua")

local site, requested = {}, {}
local http = {fetch = function(request, callback)
	requested[#requested + 1] = (request.method == "HEAD" and "HEAD " or "") .. request.url
	local answer = site[request.url] or {0, "", "Could not resolve host"}
	callback({code = answer[1], data = answer[2], succeeded = not answer[3], timeout = answer[3] == "timeout",
		error = answer[3], completed = true})
end}
local web = assert(loadfile(mod .. "web.lua"))(http, nil)
local function open(address)
	local page
	web.open(address, function(p) page = p end)
	return assert(page, "no answer")
end

same(web.sniff("\n <!DOCTYPE html>"), "html")
same(web.sniff("<p>x"), "html")
same(web.sniff("\239\187\191<!-- x --><HTML>"), "html")
same(web.sniff("\255\254<\0h\0t\0m\0l\0>\0"), "html")
same(web.sniff("<HTML>a</HTML>\0"), "html")
same(web.sniff("Hi! <a href=x>x</a>"), "html")
same(web.sniff("Write <p> here", "http://h/how.txt"), "text")
same(web.sniff("a <- b"), "text")
same(web.sniff("1 < 2, 3 > 2"), "text")
same(web.sniff("<3 this"), "text")
same(web.sniff(""), "text")
same(web.sniff("caf\233"), "text")
for _, magic in ipairs({"\137PNG\r\n", "\255\216\255", "GIF89a", "%PDF-", "PK\3\4", "\31\139", "a\0b", "RIFF1234WEBP", "OggS", "ID3"}) do
	same(web.sniff(magic), "other")
end

site["http://h/"] = {200, "<title>T</title><p>x <a href=y>y</a>"}
local page = open("http://h/")
assert(page.kind == "page" and page.format == "html" and page.title == "T" and page.url == "http://h/" and page.up == nil)
same(page.lines[1].spans[2].url, "http://h/y")
same(page.source, nil)
site["http://h/a.txt"] = {200, "x\r\ncaf\233"}
page = open("http://h/a.txt")
assert(page.kind == "page" and page.lines[2].s == "caf\195\169" and page.up == "http://h/" and page.title == "a.txt")
site["http://h/b/"] = {200, "<p>no title"}
same(open("http://h/b/").title, "b")
-- Luanti does not tell where a redirect led, but many pages name their address.
for _, case in ipairs({
	{"http://h/random", "/wiki/Cat", "http://h/wiki/Cat"}, {"http://www.h/r", "https://h/Cat", "https://h/Cat"},
	{"http://h/r", "http://evil/Cat", "http://h/r"}, {"http://h/r", "javascript:x", "http://h/r"},
	-- Not if it seems to say less than the one that was asked for.
	{"http://h/a/b.html", "http://h/", "http://h/a/b.html"}, {"http://h/s?q=x", "/s", "http://h/s?q=x"},
	{"http://m/", "/Main", "http://m/Main"},
}) do
	site[case[1]] = {200, "<link rel='canonical' href='" .. case[2] .. "'><p>x"}
	same(open(case[1]).url, case[3])
end
site["http://h/a.gif"] = {200, "GIF89a"}
page = open("http://h/a.gif")
assert(page.kind == "external" and page.url == "http://h/a.gif" and page.title == "a.gif" and page.picture)
assert(not open("http://h/a.zip").picture)
-- Luanti would load a file of any size into memory, so known downloads are not even tried.
requested = {}
for _, name in ipairs({"film.MP4", "disc.iso", "a/song.mp3", "a.zip", "photo.jpg"}) do
	page = open("http://h/" .. name)
	assert(page.kind == "external" and page.url == "http://h/" .. name and page.title == name:match("[^/]+$"), name)
end
same(#requested, 0)
for _, address in ipairs({"http://h.zip/", "http://h/get.exe?page=1"}) do
	site[address] = {200, "<p>x"}
	same(open(address).kind, "page")
end
site["http://h/gone"] = {404, "<p>no"}
assert(open("http://h/gone").kind == "error" and open("http://h/gone").message:find("404"))
site["http://h/big"] = {200, ("x"):rep(4 * 1024 * 1024 + 1)}
assert(open("http://h/big").message:find("4 MB"))
assert(open("http://nowhere/").message:find("Could not resolve host"))
site["http://h/late"] = {0, "", "timeout"}
assert(open("http://h/late").message:find("too long"))

-- Forwarding pages: the last address counts, a loop ends, a slow one stays.
local function refresh(content)
	return {200, ('x<meta http-equiv=refresh content="%s">'):format(content)}
end
site["http://h/go"] = refresh("0;url=http://h/")
same(open("http://h/go").url, "http://h/")
site["http://h/1.html"], site["http://h/2.html"] = refresh("0;url=2.html"), refresh("0;url=1.html")
requested = {}
assert(open("http://h/1.html").message:find("too many"))
same(#requested, 6)
site["http://h/slow.html"] = refresh("9;url=http://h/")
same(open("http://h/slow.html").url, "http://h/slow.html")
site["http://h/self.html"] = refresh("5;url=self.html")
same(open("http://h/self.html").kind, "page")
site["http://h/moved.html"] = refresh("0;url=gopher://g/1/x")
page = open("http://h/moved.html")
assert(page.kind == "page" and #page.lines == 1 and page.lines[1].t == "link" and page.lines[1].url == "gopher://g/1/x")

-- Is "/note" a file, or was it forwarded to the folder "/note/"? Luanti does not
-- tell, so the first thing on the page whose address depends on it is looked up.
local body = "<a href='/abs'>a</a> <a href='mailto:x@y'>m</a> <a href='?q'>q</a> <img src=pic.gif alt=P> <a href=b>b</a>"
local function links_of(address)
	requested = {}
	local out = {}
	for _, line in ipairs(open(address).lines) do
		out[#out + 1] = line.url
		for _, span in ipairs(line.spans or {}) do
			out[#out + 1] = span.url
		end
	end
	return table.concat(out, " "), table.concat(requested, " ")
end
local links, asked_for
local function check_links(address, folder, requests)
	links, asked_for = links_of(address)
	assert(links:find(folder .. "pic.gif", 1, true) and links:find(folder .. "b", 1, true), links)
	same(asked_for, requests)
end
site["http://n/note"], site["http://n/pic.gif"] = {200, body}, {200, ""}
check_links("http://n/note", "http://n/", "http://n/note HEAD http://n/note/pic.gif HEAD http://n/pic.gif")
site["http://n/dir"], site["http://n/dir/pic.gif"] = {200, body}, {200, ""}
check_links("http://n/dir", "http://n/dir/", "http://n/dir HEAD http://n/dir/pic.gif")
-- If neither is there, or the server does not like the question, it stays a folder.
site["http://m/note"], site["http://m/note/pic.gif"], site["http://m/pic.gif"] = {200, body}, {405, ""}, {405, ""}
check_links("http://m/note", "http://m/note/", "http://m/note HEAD http://m/note/pic.gif HEAD http://m/pic.gif")
-- No question if the answer is known or does not matter.
site["http://n/note.html"], site["http://n/d/"] = {200, body}, {200, body}
check_links("http://n/note.html", "http://n/", "http://n/note.html")
check_links("http://n/d/", "http://n/d/", "http://n/d/")
site["http://n/based"], site["http://n/named"] = {200, "<base href='/x/'>" .. body}, {200, "<link rel=canonical href='/y/'>" .. body}
check_links("http://n/based", "http://n/x/", "http://n/based")
check_links("http://n/named", "http://n/y/", "http://n/named")
site["http://n/flat"] = {200, "<a href='/abs'>a</a> <a href='?q'>q</a> <a href='http://o/'>o</a> <a href='#x'>x</a>"}
links, asked_for = links_of("http://n/flat")
same(asked_for, "http://n/flat")
-- The address that a page forwards to can depend on it too.
site["http://n/old"], site["http://n/new.html"] = refresh("0;url=new.html"), {200, "<p>x"}
same(open("http://n/old").url, "http://n/new.html")

-- Nothing readable
site["http://h/js"] = {200, "<title>App</title><script>app()</script><div id=root></div>"}
assert(open("http://h/js").kind == "error" and open("http://h/js").message:find("JavaScript"))
same(open("http://h/js").url, "http://h/js")
site["http://h/empty"] = {200, ""}
assert(open("http://h/empty").kind == "error" and open("http://h/empty").message:find("empty"))

-- A shared server without the helper does not fetch unless its owner allows it.
singleplayer = false
requested = {}
assert(open("http://h/").message:find("smolrunner_web_without_helper") and #requested == 0)
allowed = true
same(open("http://h/").kind, "page")

-- An error in the reader must not reach Luanti, which would stop the game.
local parse = smolrunner.html.parse
smolrunner.html.parse = function() error("a bug") end
assert(open("http://h/").kind == "error" and open("http://h/").message:find("could not be read"))
smolrunner.html.parse = parse

-- With the helper, it fetches everything and knows the final address.
allowed = false
requested = {}
local answers, asked = {}, {}
web = assert(loadfile(mod .. "web.lua"))(http, function(path, address, callback)
	asked[#asked + 1] = path
	callback(answers[address])
end)
answers["http://h/~me"] = {url = "http://h/me", type = "text/html", text = "<a href=x>x</a> \195\169"}
page = open("http://h/~me")
assert(page.kind == "page" and page.url == "http://h/me" and page.lines[1].spans[1].url == "http://h/x")
same(page.lines[1].s, "x \195\169")
same(asked[1], "/web?url=http%3A%2F%2Fh%2F%7Eme")
answers["http://h/t"] = {url = "http://h/t", type = "text/plain", text = "<b>"}
same(open("http://h/t").lines[1].s, "<b>")
for _, kind in ipairs({"image", "external", "error"}) do
	answers["http://h/k"] = {kind = kind, url = "http://h/k", message = "m"}
	same(open("http://h/k"), answers["http://h/k"])
end
answers["http://h/go"] = {url = "http://h/go", type = "text/html", text = refresh("0;url=/~me")[2]}
same(open("http://h/go").url, "http://h/me")
same(#requested, 0)

-- With a helper that is not running, web pages are fetched as if there were none.
local helper_answer = {kind = "error", url = "http://h/", message = "not running", unreachable = true}
singleplayer = true
web = assert(loadfile(mod .. "web.lua"))(http, function(_, _, callback) callback(helper_answer) end)
requested = {}
same(open("HTTP://H/a b").url, "http://h/a%20b")
same(requested[1], "http://h/a%20b")
-- A shared server still needs its owner's permission for that.
singleplayer, requested = false, {}
same(open("http://h/"), helper_answer)
same(#requested, 0)
allowed = true
same(open("http://h/").kind, "page")
-- Any other trouble with the helper is reported, not worked around.
allowed, singleplayer, requested = false, true, {}
helper_answer = {kind = "error", url = "http://h/", message = "wrong token"}
same(open("http://h/"), helper_answer)
same(#requested, 0)

-- What people type is not always a proper address.
allowed, singleplayer, web = false, true, assert(loadfile(mod .. "web.lua"))(http, nil)
site["http://h/a%20b"] = {200, "<p>x"}
same(open("HTTP://H/a b").url, "http://h/a%20b")

-- HTML that came over another protocol
local gopher = {kind = "page", format = "html", url = "gopher://g/h/a/b.html", title = "b.html", up = "gopher://g/1/a/",
	source = "<p>x <a href='http://h/'>y</a>"}
web.render(gopher, true, function(p) page = p end)
assert(page.format == "html" and page.title == "b.html" and page.up == "gopher://g/1/a/" and not page.source)
same(page.lines[1].spans[2].url, "http://h/")
web.render({kind = "page", url = "gopher://g/h/b.html", source = "<script>x</script>"}, true, function(p) page = p end)
assert(page.kind == "error" and not page.message:find("browser"), "web browsers cannot open Gopher")
print("web: ok")
