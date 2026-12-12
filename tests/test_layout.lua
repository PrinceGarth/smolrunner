-- Run with: luajit tests/test_layout.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local layout = dofile(dir .. "/../mods/smolrunner/layout.lua")

local function link(s) return {t = "link", s = s, url = "gopher://h/1/" .. s, icon = "menu"} end
local function text(s, t) return {t = t or "pre", s = s} end

-- Text before the first link is the banner; later text becomes info exhibits.
local page = {url = "gopher://h/", lines = {
	text("Welcome"), link("a"), text("-----"), text("  Section   two "), text("***** x *****"), link("b"),
	text("intro"), text("Heading", "h2"), link("c"), text(""), text("Привет"),
}}
local e = layout.exhibits(page)
assert(#e == 6)
assert(e[1].name == "a" and e[1].number == 1)
assert(e[2].icon == "info" and e[2].name == "Section two x" and e[2].line == 3 and not e[2].number)
assert(e[3].number == 2)
assert(e[4].name == "Heading")
assert(e[6].name == "Привет")

-- A link that comes again keeps its place, but may have a better name there.
local again = layout.exhibits({url = "http://h/", format = "html", lines = {
	{t = "link", s = "x (picture: c.gif)", url = "http://h/x", made_up = true}, link("b"),
	{t = "link", s = "My cat", url = "http://h/x"},
	{t = "link", s = "Other words", url = "http://h/x"},
}})
assert(#again == 2 and again[1].name == "My cat" and again[2].name == "b")

-- "here" means nothing without the sentence around it.
local function name_of(s, url, made_up)
	local lines = {made_up and {t = "link", s = made_up, url = url, made_up = true}}
	lines[#lines + 1] = {t = "text", s = s, spans = {{s = s, url = url}}}
	return layout.exhibits({url = "http://h/", format = "html", lines = lines})[1].name
end
assert(name_of("here", "http://h/a/My%20cats.html?x=/y") == "here (My cats.html)")
assert(name_of("Click HERE!", "http://h/pics/") == "Click HERE! (pics)")
assert(name_of("this", "http://h.org/") == "this (h.org)")
assert(name_of("here", "mailto:me@h.org") == "here (me@h.org)")
assert(name_of("Here and there", "http://h/a") == "Here and there")
assert(name_of("here", "http://h/a.html", "a.html (picture: b.gif)") == "a.html (picture: b.gif)")
assert(#name_of("here", "http://h/" .. ("a"):rep(300)) < 60)
assert(layout.hint("gopher://h/1/docs/") == "docs" and layout.hint("http://h.org/") == "h.org")

assert(name_of("...", "http://h/phlog/") == "... (phlog)" and name_of("<<", "http://h/1.html") == "<< (1.html)")
assert(name_of("日本語", "http://h/ja") == "日本語")

-- Pictures made of characters are not text.
assert(#layout.exhibits({url = "gopher://h/", lines = {link("a"), text("▔▀▜██ ║═╗ ░▒▓"), link("b")}}) == 2)

-- Sometimes only the big first letter of a name is the link.
local function first_names(...)
	local names = {}
	for _, x in ipairs(layout.exhibits({url = "http://h/", format = "html", lines = {{t = "text", s = "x", spans = {...}}}})) do
		names[#names + 1] = x.name
	end
	return table.concat(names, "|")
end
assert(first_names({s = "F", url = "http://h/a"}, {s = "RANK TALK "}, {s = "B", url = "http://h/b"}) == "FRANK TALK|B")
assert(first_names({s = "F", url = "http://h/a"}, {s = " and more"}) == "F")
assert(first_names({s = "Cat", url = "http://h/a"}, {s = "s are nice"}) == "Cat")
assert(first_names({s = "1", url = "http://h/a"}, {s = "st"}) == "1")

-- Long pages are split without losing or repeating anything.
local long = {url = "gopher://h/", lines = {}}
for i = 1, 301 do long.lines[i] = link("n" .. i) end
local seen, part = 0, 1
while part do
	local next_part
	for _, x in ipairs(layout.exhibits(long, part)) do
		if x.icon == "more" then
			next_part = x.part
		else
			seen = seen + 1
			assert(x.name == "n" .. seen)
		end
	end
	part = next_part
end
assert(seen == 301)

-- Nothing overlaps, everything stands on the tier it thinks it does, and the
-- arena stays inside its plot.
for n = 1, layout.MAX_EXHIBITS + 1 do
	local places, rings = layout.places(n)
	assert(#places == n)
	assert(layout.ring_radius(rings) + 3 < 70)
	for i, p in ipairs(places) do
		local r = math.sqrt(p.x ^ 2 + p.z ^ 2)
		assert(layout.ring_at(r) == p.ring)
		for j = 1, i - 1 do
			local q = places[j]
			local d = math.sqrt((p.x - q.x) ^ 2 + (p.z - q.z) ^ 2)
			assert(d > 5, ("%d: %d and %d are %.2f apart"):format(n, i, j, d))
		end
	end
end
assert(layout.places(3)[1].x < 0 and layout.places(3)[3].x > 0)

-- The kiosk stands in the middle, so nothing may stand straight ahead of it.
for n = 1, layout.MAX_EXHIBITS + 1 do
	for i, p in ipairs(layout.places(n)) do
		local a = math.abs((p.angle + math.pi) % (2 * math.pi) - math.pi)
		assert(a > 0.05, ("%d: item %d stands straight ahead"):format(n, i))
	end
end
assert(layout.places(1)[1].angle > 0)
assert(layout.places(2)[1].angle < 0 and layout.places(2)[2].angle > 0)

-- Search results wind outwards: nearest first, no overlap, on the tier the
-- floor of their node is built on, and inside the plot.
for n = 1, layout.MAX_EXHIBITS + 1 do
	local places, rings = layout.spiral(n)
	assert(#places == n)
	assert(layout.ring_radius(rings) + 3 < 70)
	local last = 0
	for i, p in ipairs(places) do
		local r = math.sqrt(p.x ^ 2 + p.z ^ 2)
		assert(r >= last - 1e-9 and r >= layout.FIRST_RADIUS - 1e-9)
		last = r
		assert(p.ring == layout.ring_at(math.sqrt(math.floor(p.x + 0.5) ^ 2 + math.floor(p.z + 0.5) ^ 2)))
		assert(p.ring <= rings and r < layout.ring_radius(rings) + 3.5)
		for j = 1, i - 1 do
			local q = places[j]
			local d = math.sqrt((p.x - q.x) ^ 2 + (p.z - q.z) ^ 2)
			assert(d > 5, ("%d: %d and %d are %.2f apart"):format(n, i, j, d))
		end
	end
end
local first = layout.spiral(1)[1]
assert(math.abs(first.angle) < 0.5 and math.abs(math.sqrt(first.x ^ 2 + first.z ^ 2) - layout.FIRST_RADIUS) < 1)

do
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
end
-- The menus of a site are on islands of their own.
do
	local page = {format = "html", url = "u", lines = {}, menu_line = 131}
	for i = 1, 130 + 140 do
		page.lines[i] = {t = "link", s = "n" .. i, url = "u" .. i}
	end
	local function ends(part)
		local all = layout.exhibits(page, part)
		return ("%d %s %s>%s %s"):format(#all, all[1].name, all[#all].name, tostring(all[#all].part), tostring(all[#all - 1].part))
	end
	assert(ends(1) == "121 n1 10 more>2 nil", ends(1))
	assert(ends(2) == "11 n121 Menus of this site (140)>3 nil", ends(2))
	assert(ends(3) == "121 n131 20 more>4 nil", ends(3))
	assert(ends(4) == "20 n251 n270>nil nil", ends(4))
end
print("layout: ok")

-- Every search result has floor around it: none stands on the island's rim.
for n = 1, layout.MAX_EXHIBITS + 1 do
	local places, rings = layout.spiral(n)
	local radius = layout.ring_radius(rings) + 3
	assert(radius < 48, "no room left for a bridge")
	for i, p in ipairs(places) do
		local d = math.sqrt(math.floor(p.x + 0.5) ^ 2 + math.floor(p.z + 0.5) ^ 2)
		assert(d <= radius - 2, ("spiral %d: result %d is too close to the edge"):format(n, i))
	end
end
print("spiral edge: ok")

-- Site colours have to glow on black: bright, strong and all different.
local seen = {}
for i = 0, 31 do
	local r, g, b = layout.site_color(i)
	local light = 0.2126 * r + 0.7152 * g + 0.0722 * b
	assert(light >= 105, ("site color %d is too dark: %.0f"):format(i, light))
	assert(math.max(r, g, b) - math.min(r, g, b) >= 100, ("site color %d is too pale"):format(i))
	local hex = layout.hex(r, g, b)
	assert(hex:match("^#%x%x%x%x%x%x$") and not seen[hex], "site colors must differ")
	seen[hex] = true
end
assert(layout.hex(layout.site_color(3, 0)) == "#000000" and layout.hex(layout.site_color(3, 1)) == layout.hex(layout.site_color(3)))
print("site colors: ok")
