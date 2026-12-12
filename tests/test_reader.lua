-- Run with: luajit tests/test_reader.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local mod = dir .. "/../games/smolrunner/mods/smolrunner/"

local on_fields, shown
core = {
	formspec_escape = function(s) return (s:gsub("[\\%[%];,$]", "\\%0")) end,
	hypertext_escape = function(s) return (s:gsub("[\\<>]", "\\%0")) end,
	register_on_leaveplayer = function() end,
	register_on_player_receive_fields = function(f) on_fields = f end,
	show_formspec = function(_, _, spec) shown = spec end,
	close_formspec = function() end,
	get_player_window_information = function() end,
}
smolrunner = {home = {}}
dofile(mod .. "url.lua")
dofile(mod .. "reader.lua")
local reader = smolrunner.reader
local player = {get_player_name = function() return "me" end}

local line = {t = "text", s = "See <b>one</b> & two", spans = {
	{s = "See "}, {s = "<b>one</b>", url = "http://h/1", b = true}, {s = " & "}, {s = "two", url = "http://h/2"}}}
local out = reader.line_markup(line, 7, 16)
assert(out:find("See <action name=l7_2><b>\\<b\\>one\\</b\\></b></action> & ", 1, true), out)
assert(out:find("<action name=l7_4>two</action>", 1, true), out)

-- A page cannot add markup of its own, in any kind of line.
for _, t in ipairs({"text", "pre", "h1", "h2", "h3", "quote", "list", "link"}) do
	for _, menu in ipairs({false, true}) do
		local evil = "<action name=l1>x</action><img name=y.png>\\"
		for _, l in ipairs({{t = t, s = evil, url = "http://h/"}, {t = t, s = evil, spans = {{s = evil, mono = true}}}}) do
			local text = reader.line_markup(l, 1, 16, menu):gsub("\194\160", " ")
			assert(text:find("\\<img name=y.png\\>\\\\", 1, true), t .. ": " .. text)
			assert(not text:gsub("\\.", ""):find("<img"), t .. ": " .. text)
			assert(select(2, text:gsub("\\.", ""):gsub("<action", "")) == (t == "link" and 1 or 0), t .. ": " .. text)
		end
	end
end

-- Links in preformatted lines keep the line together.
local pre = reader.line_markup({t = "pre", s = "a  b", spans = {{s = "a  "}, {s = "b", url = "http://h/b"}}}, 1, 16)
assert(pre:find("<mono>a\194\160\194\160<action name=l1_2>b</action>\194\160", 1, true), pre)

local page = {url = "http://h/", title = "T", lines = {
	{t = "link", s = "a", url = "http://h/a"}, line, {t = "text", s = "no link"},
	{t = "link", s = "Find", url = "http://h/s?old=1", ask = {field = "q", hidden = {{"l", "en"}}, prompt = "Words"}}}}
assert(reader.picked(page, "action:l1").url == "http://h/a")
assert(reader.picked(page, "action:l2_4").url == "http://h/2")
for _, bad in ipairs({"action:l2", "action:l2_1", "action:l3", "action:l9", "action:l2_99", "action:l1_1", "x"}) do
	assert(reader.picked(page, bad) == nil, bad)
end
assert(reader.picked(page, nil) == nil)

-- Clicks go to the navigation, and web pages can be handed to the browser.
local followed, opened
smolrunner.nav = {
	follow = function(_, link, title) followed = {link = link, title = title} end,
	open = function(_, address, opts) opened = {address = address, opts = opts or {}} end,
}
reader.page("me", page)
assert(shown:find("button_url[14,12.5;4,0.8;web;Open in web browser;http://h/]", 1, true), shown)
on_fields(player, "smolrunner:form", {body = "action:l2_4"})
assert(followed.link.url == "http://h/2" and followed.title == "two")
reader.page("me", {url = "gopher://h/", title = "T", lines = {}})
assert(not shown:find("button_url", 1, true))
reader.error("me", {url = "https://h/x", message = "no"}, function() end)
assert(shown:find("button_url[4,4.2;4.5,0.8;web;Open in web browser;https://h/x]", 1, true), shown)

-- The answer to a search form becomes part of the address.
reader.input("me", {url = "http://h/s?old=1", ask = page.lines[4].ask, prompt = "Words"})
on_fields(player, "smolrunner:form", {send = "Send", answer = "two words"})
assert(opened.address == "http://h/s?l=en&q=two+words" and opened.opts.search)
-- Gopher and Gemini questions still work as before.
reader.input("me", {url = "gopher://h/7/x", prompt = "Words"})
on_fields(player, "smolrunner:form", {send = "Send", answer = "a"})
assert(opened.address == "gopher://h/7/x" and opened.opts.query == "a" and not opened.opts.search)
print("reader: ok")
