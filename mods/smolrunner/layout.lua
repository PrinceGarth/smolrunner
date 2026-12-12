-- Pure functions that decide what stands where. No engine calls, so that
-- tests can run this file with plain LuaJIT.
local layout = {}

layout.MAX_EXHIBITS = 120
layout.SPACING = 5.6      -- nodes between neighbours on a ring
layout.FIRST_RADIUS = 12
layout.RING_STEP = 7
layout.TIER = 2           -- each ring stands this much higher than the last

local MAX_ANGLE = math.rad(30)

local function has_words(s)
	-- Any letter or digit, including non-ASCII ones; skips rulers like "-----"
	-- and the lines, blocks and shapes (U+2500 to U+25FF) that pictures are made of.
	return s:gsub("\226[\148-\151][\128-\191]", ""):find("[%w\128-\255]") ~= nil
end

local function squeeze(s)
	return (s:gsub("%s+", " "):gsub("^ ", ""):gsub(" $", ""))
end

-- The links of a line: the line itself, or those of its spans that lead
-- somewhere. Text lines of web pages have spans: pieces {s, url, icon, ...}.
local function links_of(line)
	if line.t == "link" then
		return {line}
	end
	local out = {}
	for i, span in ipairs(line.spans or {}) do
		if span.url then
			local following = line.spans[i + 1]
			if span.s:find("^%a$") and following and not following.url and following.s:find("^%a") then
				-- Only the big first letter is the link.
				span = {s = span.s .. following.s, url = span.url, icon = span.icon}
			end
			out[#out + 1] = span
		end
	end
	return out
end

-- Names that only make sense in their sentence.
local VAGUE = {[""] = true}  -- nothing but signs, like ".."
for name in ("here|click here|click|this|this page|this link|this site|link|more|read more|see more|go|go here|"
		.. "look here|see here|over here|right here|hier|ici"):gmatch("[^|]+") do
	VAGUE[name] = true
end

local function is_vague(name)
	return VAGUE[squeeze(name:lower():gsub("[^%w\128-\255]+", " "))]
end

-- The last part of an address, or nil if that is too long to say anything.
function layout.hint(url)
	local path = url:gsub("[?#].*", ""):gsub("^%a[%w+.-]*:/*", ""):gsub("/+$", "")
	local last = (path:match("^.*/(.*)$") or path):gsub("%%20", " ")
	return #last > 0 and #last <= 40 and last or nil
end

-- The name of a thing, with a hint at where it leads if it needs one.
local function thing_name(link)
	local name = squeeze(link.s)
	if not is_vague(name) then
		return name
	end
	local hint = layout.hint(link.url)
	return hint and ("%s (%s)"):format(name, hint) or name
end

-- Splits a page into a banner (text before the first link) and exhibits.
-- Text between links becomes an "info" exhibit. Returns the exhibits of the
-- given part; long pages have several parts, chained by "more" exhibits.
function layout.exhibits(page, part)
	local all, run = {}, {}
	local seen_link = false
	local function flush()
		local words, heading = {}, nil
		for _, line in ipairs(run) do
			if has_words(line.s) then
				-- Drop decoration such as "-----" or "*****".
				words[#words + 1] = squeeze(line.s:gsub("[%-=_%*~#%+|]+", function(run_of_marks)
					return #run_of_marks >= 3 and " " or nil
				end))
				if line.t:sub(1, 1) == "h" then
					heading = heading or squeeze(line.s)
				end
			end
		end
		if seen_link and #words > 0 then
			all[#all + 1] = {icon = "info", name = heading or table.concat(words, " "), line = run[1].n}
		end
		run = {}
	end
	local seen = {}
	local menu  -- the first exhibit that belongs to the menus of the site
	for n, line in ipairs(page.lines) do
		if n == page.menu_line then
			flush()
			menu = #all + 1
		end
		if line.t ~= "link" then
			run[#run + 1] = {s = line.s, t = line.t, n = n}
		end
		for _, link in ipairs(links_of(line)) do
			-- Web pages link to the same address again and again.
			local before = page.format == "html" and not link.ask and seen[link.url]
			if not before then
				flush()
				seen_link = true
				local exhibit = {icon = link.icon or "web", name = thing_name(link), url = link.url, ask = link.ask}
				all[#all + 1] = exhibit
				if not link.ask then
					seen[link.url] = {exhibit = exhibit, made_up = link.made_up}
				end
			elseif before.made_up and not link.made_up and not is_vague(link.s) then
				before.exhibit.name, before.made_up = squeeze(link.s), nil
			end
		end
	end
	flush()
	if page.sign then
		table.insert(all, 1, {icon = "info", name = page.sign, line = 1})
		menu = menu and menu + 1
	end

	part = part or 1
	-- The menus start a part of their own.
	local content = menu and menu - 1 or #all
	local content_parts = math.max(1, math.ceil(content / layout.MAX_EXHIBITS))
	local first, stop = (part - 1) * layout.MAX_EXHIBITS + 1, content
	if part > content_parts then
		first, stop = content + (part - content_parts - 1) * layout.MAX_EXHIBITS + 1, #all
	end
	local last = math.min(stop, first + layout.MAX_EXHIBITS - 1)
	local out = {}
	for i = first, last do
		out[#out + 1] = all[i]
	end
	if last < stop then
		out[#out + 1] = {icon = "more", name = ("%d more"):format(stop - last), url = page.url, part = part + 1}
	elseif last < #all then
		local links = 0
		for i = last + 1, #all do
			links = links + (all[i].url and 1 or 0)
		end
		out[#out + 1] = {icon = "more", name = ("Menus of this site (%d)"):format(links), url = page.url, part = part + 1}
	end
	local number = 0
	for _, e in ipairs(out) do
		if e.icon ~= "info" then
			number = number + 1
			e.number = number
		end
	end
	return out
end

function layout.count_links(page)
	local n = 0
	for _, line in ipairs(page.lines) do
		n = n + #links_of(line)
	end
	return n
end

-- How much there is to read, in bytes. Links do not count.
function layout.text_size(page)
	local n = 0
	for _, line in ipairs(page.lines) do
		for _, piece in ipairs(line.spans or {line}) do
			n = n + (line.t ~= "link" and not piece.url and #piece.s or 0)
		end
	end
	return n
end

function layout.ring_radius(ring)
	return layout.FIRST_RADIUS + (ring - 1) * layout.RING_STEP
end

-- Positions for n exhibits: {x, z, ring, angle}. Angle 0 is straight ahead
-- (+Z), growing clockwise. The kiosk stands in the middle, so a gap, not an
-- item, is straight ahead: a full ring starts half a step clockwise, and the
-- last, partly filled ring is an arc centred straight ahead, read left to
-- right, with an odd count shifted half a step.
function layout.places(n)
	local out, ring = {}, 1
	while n > 0 do
		local r = layout.ring_radius(ring)
		local capacity = math.floor(2 * math.pi * r / layout.SPACING)
		local count = math.min(n, capacity)
		local step = 2 * math.pi / capacity
		local start = step / 2
		if count < capacity then
			step = math.min(MAX_ANGLE, 2 * math.pi / math.max(count, 1))
			step = math.max(step * 0.8, 2 * math.pi / capacity)
			step = math.min(step, 2 * math.pi / count)
			start = -step * (count - 1) / 2
			if count % 2 == 1 then
				start = start + step / 2
			end
		end
		for i = 0, count - 1 do
			local a = start + i * step
			out[#out + 1] = {x = r * math.sin(a), z = r * math.cos(a), ring = ring, angle = a}
		end
		n = n - count
		ring = ring + 1
	end
	return out, math.max(ring - 1, 1)
end

-- Positions for n search results, in the same format: a spiral that starts
-- near the entrance and winds outwards, one RING_STEP further out per turn.
-- The ring is the one of the node the floor is built on, so that every item
-- stands on the tier it thinks it does.
function layout.spiral(n)
	local out, rings = {}, 1
	local growth = layout.RING_STEP / (2 * math.pi)
	local angle = 0.3
	for i = 1, n do
		local r = layout.FIRST_RADIUS + growth * angle
		local x, z = r * math.sin(angle), r * math.cos(angle)
		local distance = math.sqrt(math.floor(x + 0.5) ^ 2 + math.floor(z + 0.5) ^ 2)
		local ring = layout.ring_at(distance)
		out[i] = {x = x, z = z, ring = ring, angle = angle}
		-- Enough terraces that nothing stands on the rim of the island.
		rings = math.max(rings, ring, math.ceil((distance - layout.FIRST_RADIUS - 1) / layout.RING_STEP) + 1)
		angle = angle + layout.SPACING / math.sqrt(r * r + growth * growth)
	end
	return out, rings
end

-- Which tier the floor at distance r belongs to.
function layout.ring_at(r)
	return math.max(1, math.floor((r - layout.FIRST_RADIUS + 4) / layout.RING_STEP) + 1)
end

-- The 32 neon colours of the sites, 0 to 255 per channel. strength dims them.
function layout.site_color(index, strength)
	local hue = index % 32 / 32 * 6
	local function channel(shift)
		return 0.08 + 0.92 * math.max(0, math.min(1, math.abs((hue + shift) % 6 - 3) - 1))
	end
	local r, g, b = channel(0), channel(4), channel(2)
	-- Blue and red look much darker than green, so they get some white.
	local light = 0.2126 * r + 0.7152 * g + 0.0722 * b
	local white = math.max(0, (0.44 - light) / (1 - light))
	local function out(c)
		return math.floor((c + (1 - c) * white) * 255 * (strength or 1) + 0.5)
	end
	return out(r), out(g), out(b)
end

function layout.hex(r, g, b)
	return ("#%02x%02x%02x"):format(r, g, b)
end

return layout
