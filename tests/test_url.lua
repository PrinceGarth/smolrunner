-- Run with: luajit tests/test_url.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local url = dofile(dir .. "/../mods/smolrunner/url.lua")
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
	["pics\\cat.gif"] = "http://h.org/a/pics/cat.gif",
	["a%20b"] = "http://h.org/a/a%20b", ["100%.html"] = "http://h.org/a/100%25.html",
}) do same(url.join(base, ref), want) end
for _, ref in ipairs({"#top", "javascript:x()", "JavaScript:x()", "java\nscript:x()", "vbscript:x", "blob:x", "data:text/html,x", "javascript://%0aalert(1)",
	"chrome-extension://abc/x.png", "about:home", "about://home", "http://", "http:///x", "http:x", "mailto:", "irc://",
	"C:\\a.html", "www.h.org:80/a"}) do
	same(url.join(base, ref), nil)
end
-- Addresses for other programs stay as they are.
for ref, want in pairs({
	["mailto:a@b.c"] = "mailto:a@b.c", ["MAILTO:A@b.c?subject=a b"] = "mailto:A@b.c?subject=a%20b", ["tel:+1#2"] = "tel:+1#2",
	["magnet:?xt=urn:x"] = "magnet:?xt=urn:x", ["svn+ssh://h/a"] = "svn+ssh://h/a", ["irc://h/#room"] = "irc://h/#room",
}) do
	same(url.join(base, ref), want)
	assert(url.is_foreign(want), want)
end
for _, address in ipairs({"http://h/", "https://h/", "gopher://h/", "gemini://h/", "nex://h/", "about:home", "h.org", "/x"}) do
	assert(not url.is_foreign(address), address)
end
same(url.join("http://h.org", "x"), "http://h.org/x")
same(url.join("gopher://h.org/h/a/b.html", "c.html"), nil)
same(url.join("gopher://h.org/h/a/b.html", "http://x.org/"), "http://x.org/")

same(url.join("", "HTTP://Me:PassWord@H.org/A b"), "http://Me:PassWord@h.org/A%20b")
same(url.join("http://Me:Pass@h.org/a", "b"), "http://Me:Pass@h.org/b")

same(url.parent("http://h.org/a/b.html"), "http://h.org/a/")
same(url.parent("http://h.org/a/"), "http://h.org/")
same(url.parent("http://h.org/?q=1"), nil)
same(url.parent("http://h.org"), nil)

same(url.folder_guess("http://h.org/~me"), "http://h.org/~me/")
same(url.folder_guess("http://h.org/a.html?x=1"), "http://h.org/a.html")
same(url.folder_guess("http://h.org"), "http://h.org/")

same(url.with_query("http://h.org/s?old=1", {{"lang", "en"}, {"q", "a b&c\195\169"}}), "http://h.org/s?lang=en&q=a+b%26c%C3%A9")
same(url.last_part("http://h.org/a/b.html?x/y"), "b.html")
same(url.last_part("http://h.org/a/b//"), "b")
same(url.last_part("http://h.org/"), "h.org")
same(url.last_part("http://h.org"), "h.org")

-- Long addresses take time in proportion to their length, and absurd ones lead nowhere.
local long = ("a"):rep(200000)
local start = os.clock()
url.join(base, "a" .. (" "):rep(200000) .. "b")
url.join("http://h.org/" .. long .. "/", "x")
url.parent("http://h.org/" .. long .. "/b")
url.folder_guess("http://h.org/" .. long .. "/b")
url.last_part("http://h.org/" .. long .. "/b")
assert(os.clock() - start < 0.5, "long addresses are too slow")
same(url.join(base, long), nil)
same(url.join("http://h.org/" .. long .. "/", "x"), nil)
print("url: ok")
