-- Builds places and the bridges between them.
--
-- Every place is an island on a grid. Each player has a column; a page opened
-- from another page is built in the next cell to the north, so that a player's
-- history is a trail of islands: south leads back, north leads forward. A
-- player who opens an address where somebody else already is joins them there.
local layout, label = smolrunner.layout, smolrunner.label

local scene = {}
smolrunner.scene = scene

-- Distance between islands. nav.lua moves players over at the halfway line.
scene.ROW = 100
local COLUMN = 200
local LIMIT = 30000
scene.COLUMNS = LIMIT / COLUMN  -- how many fit into the world
local CACHE_SECONDS = 300
local HEADROOM = 4
-- Bridges reach a little past the halfway line, so that nobody falls off the
-- end while being moved to an island that is not really next door.
local BRIDGE_END = scene.ROW / 2 + 3
local BRIDGE_HALF_WIDTH = 2

scene.ENTRANCE = vector.new(0, -0.5, -8)

-- The controls float in an arc around the entrance. They stay below eye level
-- (1.6 nodes), so that they never hide the things behind them.
local CONTROLS = {
	{"forward", "Forward", "Go forward again"},
	{"reload", "Reload", "Load this page again"},
	{"up", "Up", "Go up one level on this site"},
	{"home", "Home", "Go to the start page"},
	{"address", "Address", "Type a web, Gopher, Gemini or Nex address"},
	{"read", "Read", "Read this page as text", "page"},
	{"bookmark", "Bookmark", "Add this page to your bookmarks"},
	{"bookmarks", "My marks", "Go to your bookmarks"},
}
local CONTROL_DISTANCE, CONTROL_SPACING = 6, 1.25
-- Pictures that were clicked stand on their pedestals as screens.
local SCREEN_W, SCREEN_H, SCREEN_MIN = 4.8, 2.7, 1.2
local SCREEN_PIXELS = 24  -- per node at least, so that small pictures stay small
scene.MAX_SCREENS = 12    -- on one island; older ones become icons again
local KIOSK_HEIGHT = 2  -- pedestal nodes in the pillar at the middle of the island
-- A reloaded island dissolves from the rim to the middle and grows back.
local DISSOLVE_STEPS, DISSOLVE_TIME = 5, 0.15  -- steps each way, seconds per step

local plots = {}    -- "column row" -> {column, row, center, radius, height, scene}
local by_key = {}   -- key -> newest place with this key
local columns = 0   -- number of columns in use

-- Entities -----------------------------------------------------------------

-- Right-click and left click both open.
local function activate(self, player)
	if self.exhibit and player and player:is_player() then
		smolrunner.nav.activate(player, self.exhibit)
	end
end

local function register(name, properties)
	properties.static_save = false
	properties.physical = false
	properties.glow = 14
	core.register_entity("smolrunner:" .. name, {
		initial_properties = properties,
		on_activate = function(self)
			self.object:set_armor_groups({immortal = 1})
		end,
		on_rightclick = activate,
		on_punch = function(self, player)
			activate(self, player)
			return true
		end,
	})
end

register("thing", {
	visual = "wielditem",
	wield_item = "smolrunner:icon_menu",
	visual_size = {x = 0.95, y = 0.95},
	selectionbox = {-1, -1.2, -1, 1, 1, 1},
})
register("label", {
	visual = "upright_sprite",
	textures = {"blank.png", "blank.png"},
	pointable = false,
})
register("sign", {
	visual = "upright_sprite",
	textures = {"blank.png", "blank.png"},
	selectionbox = {-1.6, -1, -0.4, 1.6, 1, 0.4},
})

register("screen", {
	visual = "upright_sprite",
	textures = {"blank.png", "blank.png"},
})

local function add_label(place, name, pos, yaw, text, width, opts)
	local texture, ratio = label.texture(text, opts)
	local height = width / ratio
	if opts.grow_up then
		pos = vector.offset(pos, 0, height / 2, 0)
	end
	local object = core.add_entity(pos, "smolrunner:" .. name)
	if not object then
		return
	end
	object:set_properties({textures = {texture, texture}, visual_size = {x = width, y = height}})
	object:set_yaw(yaw)
	if place then
		place.objects[#place.objects + 1] = object
	end
	return object
end

local function add_thing(place, pos, yaw, icon, exhibit, infotext)
	local object = core.add_entity(pos, "smolrunner:thing")
	if not object then
		return
	end
	object:set_properties({wield_item = "smolrunner:icon_" .. icon, infotext = infotext})
	object:set_yaw(yaw)
	object:get_luaentity().exhibit = exhibit
	place.objects[#place.objects + 1] = object
	return object
end

local LABEL_COLORS = {
	menu = "#ffd878", search = "#9fe0ff", image = "#b6f0c0", sound = "#e0b3ff", web = "#9cc8ff",
	capsule = "#ffc2b5", mail = "#ffe9b0", other = "#c9d3e6", error = "#ff9a94", more = "#8df0b1",
}

local function clear_objects(place)
	for _, object in ipairs(place.objects) do
		if object:get_pos() then
			object:remove()
		end
	end
	place.objects = {}
end

local function remove_object(list, object)
	local i = table.indexof(list, object)
	if i > 0 then
		table.remove(list, i)
	end
end

-- Shows the picture on an exhibit to one player, if they have its file. Every
-- player has a file and an object of their own, because a client that has to
-- draw a picture before it arrives keeps a wrong one.
function scene.show_screen(place, exhibit, name, state)
	local screen = exhibit.screen
	local old = screen.objects[name]
	if old then
		old:remove()
		remove_object(place.objects, old)
		remove_object(exhibit.objects, old)
		screen.objects[name] = nil
	end
	local file, page = screen.files[state], screen.page
	local object = file and core.add_entity(screen.pos, "smolrunner:screen")
	if not object then
		return
	end
	if object.set_observers then
		object:set_observers({[name] = true})
	end
	local w, h = screen.w, screen.h
	object:set_properties({textures = {file, file}, visual_size = {x = w, y = h},
		spritediv = {x = 1, y = page.frames or 1}, infotext = exhibit.name .. "\nClick to see it large",
		selectionbox = {-w / 2, -h / 2, -0.1, w / 2, h / 2, 0.1, rotate = true}})
	object:set_yaw(screen.yaw)
	object:get_luaentity().exhibit = exhibit
	if page.frames then
		object:set_sprite({x = 0, y = 0}, page.frames, page.frame_time / 1000, false)
	end
	screen.objects[name] = object
	place.objects[#place.objects + 1] = object
	exhibit.objects[#exhibit.objects + 1] = object
end

-- The frame for the picture on an exhibit (see nav.lua); returns its height.
local function add_frame(place, base, at, exhibit, site)
	local screen = exhibit.screen
	local w, h = screen.page.w, screen.page.h
	local scale = math.min(SCREEN_W / w, SCREEN_H / h, math.max(1 / SCREEN_PIXELS, SCREEN_MIN / math.max(w, h)))
	w, h = w * scale, h * scale
	local frame_w, frame_h = w + 0.2, h + 0.2
	screen.w, screen.h, screen.yaw, screen.objects = w, h, -at.angle, {}
	screen.pos = vector.offset(base, 0, 1.05 + frame_h / 2, 0)
	local frame = core.add_entity(vector.offset(screen.pos, math.sin(at.angle) * 0.04, 0, math.cos(at.angle) * 0.04),
		"smolrunner:label")
	if frame then
		local x, y = math.ceil(frame_w * 20), math.ceil(frame_h * 20)
		local texture = ("[fill:%dx%d:%s^[fill:%dx%d:1,1:#05070f"):format(x, y, site, x - 2, y - 2)
		frame:set_properties({textures = {texture, texture}, visual_size = {x = frame_w, y = frame_h}})
		frame:set_yaw(-at.angle)
		place.objects[#place.objects + 1] = frame
	end
	return frame_h
end

local function site_color(place, strength)
	return layout.hex(layout.site_color(scene.hue(place.page.url), strength))
end

-- Some scripts have no pictures for their characters. The address often says something, too.
local function readable(text, url)
	return label.can_show(text) and text or layout.hint(url) or ""
end

-- What stands on the pedestal of exhibit number i, and its label.
local function spawn_exhibit(place, i)
	local exhibit, at, site = place.exhibits[i], place.places[i], site_color(place)
	local base = vector.offset(place.plot.center, at.x, (at.ring - 1) * layout.TIER - 0.5, at.z)
	local yaw, first = -at.angle, #place.objects + 1
	if exhibit.icon == "info" then
		local sign = add_label(place, "sign", vector.offset(base, 0, 0.4, 0), yaw, label.can_show(exhibit.name) and exhibit.name or "Text", 4.8,
			{columns = 22, lines = 7, left = true, grow_up = true, color = "#c9d3e6", border = site_color(place, 0.5)})
		if sign then
			sign:set_properties({infotext = "Read this text"})
			sign:get_luaentity().exhibit = {action = "read", line = exhibit.line, place = place}
		end
	else
		local height = 3.1
		if exhibit.screen then
			height = 1.1 + add_frame(place, base, at, exhibit, site)
		else
			add_thing(place, vector.offset(base, 0, 2.1, 0), yaw, exhibit.icon, exhibit,
				exhibit.name .. "\n" .. exhibit.url)
		end
		add_label(place, "label", vector.offset(base, 0, height, 0), yaw,
			exhibit.number .. ". " .. readable(exhibit.name, exhibit.url), 4.8,
			{columns = 22, lines = 3, grow_up = true, color = LABEL_COLORS[exhibit.icon],
			border = not LABEL_COLORS[exhibit.icon] and site or nil})
	end
	exhibit.objects = {unpack(place.objects, first)}
	for _, player in ipairs(exhibit.screen and core.get_connected_players() or {}) do
		local state = smolrunner.nav.state(player)
		if state then
			scene.show_screen(place, exhibit, player:get_player_name(), state)
		end
	end
end

-- There are two bookmark buttons in the same spot, one to add and one to
-- remove. Every player only sees the one that fits their own bookmarks.
function scene.update_bookmark(place)
	local has, has_not = {}, {}
	for _, player in ipairs(core.get_connected_players()) do
		local name = player:get_player_name()
		local set = smolrunner.home.is_bookmarked(name, place.page.url) and has or has_not
		set[name] = true
	end
	for set, objects in pairs({[has] = place.unmark or {}, [has_not] = place.mark or {}}) do
		for _, object in pairs(objects) do
			if object:get_pos() then
				object:set_observers(set)
			end
		end
	end
end

function scene.update_bookmarks()
	for _, plot in pairs(plots) do
		if plot.scene then
			scene.update_bookmark(plot.scene)
		end
	end
end

local function spawn_objects(place)
	clear_objects(place)
	local center = place.plot.center
	local site = site_color(place)
	local function add_control(i, action, icon, name, infotext)
		local angle = (i - (#CONTROLS + 1) / 2) * CONTROL_SPACING / CONTROL_DISTANCE
		local pos = center + scene.ENTRANCE
			+ vector.new(math.sin(angle) * CONTROL_DISTANCE, 0, math.cos(angle) * CONTROL_DISTANCE)
		local object = add_thing(place, vector.offset(pos, 0, 0.92, 0), -angle, icon, {action = action, place = place}, infotext)
		if object then
			object:set_properties({visual_size = {x = 0.45, y = 0.45}, selectionbox = {-0.5, -0.7, -0.5, 0.5, 0.4, 0.5}})
		end
		return {object, (add_label(place, "label", vector.offset(pos, 0, 0.05, 0), -angle, name, 1.15,
			{columns = math.max(9, #name), lines = 1, grow_up = true, border = site}))}
	end
	for i, control in ipairs(CONTROLS) do
		local action, name, infotext, icon = unpack(control)
		local objects = add_control(i, action, icon or action, name, infotext)
		if action == "bookmark" then
			place.mark, place.unmark = objects, add_control(i, action, "unbookmark", "Unbookmark",
				"Remove this page from your bookmarks")
		end
	end
	scene.update_bookmark(place)
	-- The kiosk in the middle takes everybody back to where they came from.
	local top = vector.offset(center, 0, KIOSK_HEIGHT - 0.5, 0)
	add_thing(place, vector.offset(top, 0, 1.1, 0), 0, "back", {action = "back"},
		"Go back to where you came from")
	add_label(place, "label", vector.offset(top, 0, 2.1, 0), 0, readable(place.page.title or "", place.page.url), 4.8,
		{columns = 22, lines = 3, grow_up = true, border = site})
	for i in ipairs(place.exhibits) do
		spawn_exhibit(place, i)
	end
end

local function respawn_exhibit(place, i)
	local old = {}
	for _, object in ipairs(place.exhibits[i].objects or {}) do
		old[object] = true
		object:remove()
	end
	local kept = {}
	for _, object in ipairs(place.objects) do
		if not old[object] then
			kept[#kept + 1] = object
		end
	end
	place.objects = kept
	spawn_exhibit(place, i)
end

-- Shows a picture on the pedestal of its exhibit. Returns false if that is not
-- there any more.
function scene.add_screen(place, exhibit, screen)
	local i = scene.is_valid(place) and not place.waiting and table.indexof(place.exhibits, exhibit) or -1
	if i < 1 then
		return false
	end
	local oldest, count
	for j, other in ipairs(place.exhibits) do
		if other.screen and other ~= exhibit then
			count = (count or 0) + 1
			if not oldest or other.screen.number < place.exhibits[oldest].screen.number then
				oldest = j
			end
		end
	end
	if count and count >= scene.MAX_SCREENS then
		place.exhibits[oldest].screen = nil
		respawn_exhibit(place, oldest)
	end
	exhibit.screen = screen
	respawn_exhibit(place, i)
	return true
end

local function is_standing(place)
	for _, object in ipairs(place.objects) do
		if not object:get_pos() then
			return false
		end
	end
	return #place.objects > 0
end

-- Terrain ------------------------------------------------------------------

function scene.hue(url)
	local host = url:match("^%a+://([^/]*)")
	if not host then
		return 18
	end
	return tonumber(core.sha1(host):sub(1, 4), 16) % 32
end

-- It is always day, and the sky is open everywhere. Having the engine work out the light
-- of a large island would stop the game for 0.2 s.
local DAYLIGHT = 0xff

-- reach: how far from the center old nodes may have to be cleared
-- extent: how much of the island to show, from 0 to 1 (default: all of it)
local function build_terrain(place, reach, extent)
	local plot, center = place.plot, place.plot.center
	local radius = math.max(plot.radius, reach)
	local height = (layout.ring_at(scene.ROW / 2) - 1) * layout.TIER + HEADROOM
	local p1 = vector.offset(center, -radius, -1, -radius)
	local p2 = vector.offset(center, radius, height, radius)
	local vm = core.get_voxel_manip()
	local e1, e2 = vm:read_from_map(p1, p2)
	local area = VoxelArea:new({MinEdge = e1, MaxEdge = e2})
	local data, param2, light = vm:get_data(), vm:get_param2_data(), vm:get_light_data()
	local id = core.get_content_id
	local air, floor, wall = core.CONTENT_AIR, id("smolrunner:floor"), id("smolrunner:wall")
	local trim, pedestal = id("smolrunner:trim"), id("smolrunner:pedestal")
	local hue = scene.hue(place.page.url)
	local visible = (extent or 1) * plot.radius

	for z = -radius, radius do
		for x = -radius, radius do
			local r = math.sqrt(x * x + z * z)
			local inside = r <= plot.radius - 0.5 and r < visible
			local ring = layout.ring_at(r)
			local top = (ring - 1) * layout.TIER - 1
			-- The lip of every terrace, and the outer rim, glow.
			local edge = (ring > 1 and layout.ring_at(r - 1) < ring) or r > plot.radius - 1.5
			for y = -1, height do
				local i = area:index(center.x + x, center.y + y, center.z + z)
				local content = air
				if inside and y == top then
					content = edge and trim or floor
				elseif inside and y < top then
					content = wall
				end
				data[i], param2[i], light[i] = content, content == air and 0 or hue, content == air and DAYLIGHT or 0
			end
		end
	end
	local function put(x, y, z, content)
		if math.sqrt(x * x + z * z) >= visible then
			return
		end
		local i = area:index(center.x + math.floor(x + 0.5), center.y + y, center.z + math.floor(z + 0.5))
		data[i], param2[i], light[i] = content, hue, 0
	end
	for y = 0, KIOSK_HEIGHT - 1 do
		put(0, y, 0, pedestal)
	end
	for i, exhibit in ipairs(place.exhibits) do
		if exhibit.icon ~= "info" then
			local at = place.places[i]
			put(at.x, (at.ring - 1) * layout.TIER, at.z, pedestal)
		end
	end
	vm:set_data(data)
	vm:set_param2_data(param2)
	vm:set_light_data(light)
	vm:write_to_map(false)
end

-- Bridges ------------------------------------------------------------------

-- Lays the half of a bridge that belongs to this island. side: 1 is north
-- (forward), -1 is south (back). It starts on the rim and comes down to ground
-- level, where it meets the other half.
local function lay_bridge(place, side)
	local plot, center = place.plot, place.plot.center
	plot.bridges[side] = true
	local top = (place.rings - 1) * layout.TIER
	local length = scene.ROW / 2 - plot.radius
	local slope = math.max(1, math.ceil(top / (length - 2)))
	local deck, edge = {}, {}
	for z = plot.radius, BRIDGE_END do
		local y = math.max(0, top - (z - plot.radius) * slope) - 1
		for x = -BRIDGE_HALF_WIDTH, BRIDGE_HALF_WIDTH do
			local list = math.abs(x) == BRIDGE_HALF_WIDTH and edge or deck
			list[#list + 1] = vector.offset(center, x, y, z * side)
		end
	end
	core.load_area(vector.offset(center, -BRIDGE_HALF_WIDTH, -1, plot.radius * side),
		vector.offset(center, BRIDGE_HALF_WIDTH, top, BRIDGE_END * side))
	local hue = scene.hue(place.page.url)
	core.bulk_set_node(deck, {name = "smolrunner:floor", param2 = hue})
	core.bulk_set_node(edge, {name = "smolrunner:trim", param2 = hue})
end

function scene.add_bridge(place, side)
	if scene.is_valid(place) and not place.plot.bridges[side] then
		lay_bridge(place, side)
	end
end

-- A signpost over the start of a bridge that only one player sees, because
-- everybody has their own history.
function scene.add_signpost(place, side, name, text)
	local pos = vector.offset(place.plot.center, 0, (place.rings - 1) * layout.TIER + 3, side * (place.plot.radius - 1))
	local object = add_label(nil, "sign", pos, side == 1 and 0 or math.pi, text, 4.8,
		{columns = 22, lines = 3, grow_up = true, color = "#8fc7ff"})
	if object then
		object:set_properties({infotext = "Walk over the bridge, or click here"})
		object:get_luaentity().exhibit = {action = side == 1 and "forward" or "back"}
		if object.set_observers then
			object:set_observers({[name] = true})
		end
	end
	return object
end

-- Plots --------------------------------------------------------------------

local function plot_at(column, row)
	return plots[column .. " " .. row]
end

function scene.is_valid(place)
	return place ~= nil and place.plot.scene == place
end

-- Is somebody other than the named player there?
local function has_company(place, name)
	for _, player in ipairs(core.get_connected_players()) do
		local state = smolrunner.nav.state(player)
		if state and state.place == place and player:get_player_name() ~= name then
			return true
		end
	end
	return false
end

-- Must this place stay, although the named player wants to build there?
local function is_needed(place, name)
	if place.pending > 0 or has_company(place, name) then
		return true
	end
	for _, player in ipairs(core.get_connected_players()) do
		local state = smolrunner.nav.state(player)
		if state and state.place == place then
			return true
		elseif state and player:get_player_name() ~= name then
			-- Islands at the other end of somebody's bridges stay, too.
			for _, i in ipairs({state.index - 1, state.index + 1}) do
				if state.history[i] and state.history[i].place == place then
					return true
				end
			end
		end
	end
	return false
end

local function release(plot)
	local place = plot.scene
	if place then
		clear_objects(place)
		if by_key[place.key] == place then
			by_key[place.key] = nil
		end
		plot.scene = nil
	end
end

local function usable(column, row, name)
	local plot = plot_at(column, row)
	return column * COLUMN < LIMIT and row * scene.ROW < LIMIT
		and not (plot and plot.scene and is_needed(plot.scene, name))
end

-- Columns without any island, and those that can be cleared because nobody is
-- there or at the other end of a bridge: the one that was left alone longest.
local function spare_columns()
	local used, needed, last = {}, {}, {}
	for _, plot in pairs(plots) do
		local place, column = plot.scene, plot.column
		if place then
			used[column] = true
			needed[column] = needed[column] or is_needed(place)
			last[column] = math.max(last[column] or 0, place.built)
		end
	end
	local empty, oldest
	for column = 0, columns - 1 do
		if not used[column] then
			empty = empty or column
		elseif not needed[column] and (not oldest or last[column] < last[oldest]) then
			oldest = column
		end
	end
	return empty, oldest
end

-- The cell north of the given place, or else the start of another column.
local function choose_cell(from, wanted, name)
	if wanted and usable(wanted.column, wanted.row, name) then
		return wanted.column, wanted.row
	elseif from and usable(from.plot.column, from.plot.row + 1, name) then
		return from.plot.column, from.plot.row + 1
	end
	local empty, oldest = spare_columns()
	if empty then
		return empty, 0
	elseif columns < scene.COLUMNS then
		columns = columns + 1
		return columns - 1, 0
	elseif oldest then
		for _, plot in pairs(plots) do
			if plot.column == oldest then
				release(plot)
			end
		end
		return oldest, 0
	end
	-- Somebody is in every column, so take any place that is free.
	for row = 0, LIMIT / scene.ROW - 1 do
		for column = 0, columns - 1 do
			if usable(column, row, name) then
				return column, row
			end
		end
	end
	return 0, 0
end

-- Removes an island that is no longer on anybody's trail.
local function wipe(plot)
	release(plot)
	local empty = {plot = plot, exhibits = {}, page = {url = ""}}
	plot.radius, plot.bridges = 0, {}
	build_terrain(empty, BRIDGE_END)
end

-- Forgets islands that are in nobody's history and too old to be shown again.
function scene.tidy()
	local known = {}
	for _, player in ipairs(core.get_connected_players()) do
		local state = smolrunner.nav.state(player)
		for _, entry in ipairs(state and state.history or {}) do
			if entry.place then
				known[entry.place] = true
			end
		end
	end
	for _, plot in pairs(plots) do
		local place = plot.scene
		if place and not known[place] and os.time() - place.built >= CACHE_SECONDS and not is_needed(place) then
			release(plot)
		end
	end
end

core.register_on_leaveplayer(function(player)
	local name = player:get_player_name()
	core.after(0, function()
		for _, plot in pairs(plots) do
			if plot.scene and plot.scene.owner == name and not is_needed(plot.scene, name) then
				release(plot)
			end
		end
	end)
end)

-- Places -------------------------------------------------------------------

-- A place whose page is recent enough to show without asking the server.
function scene.cached(key)
	local place = by_key[key]
	if place and os.time() - place.built < CACHE_SECONDS then
		return place
	end
end

function scene.joinable(key, name)
	local place = scene.cached(key)
	return place and has_company(place, name) and place or nil
end

local function fill(place, page, part)
	place.page, place.built = page, os.time()
	place.exhibits = layout.exhibits(page, part)
	for _, exhibit in ipairs(place.exhibits) do
		exhibit.place = place  -- things can be clicked from other islands
	end
	place.places, place.rings = (page.search and layout.spiral or layout.places)(#place.exhibits)
	place.plot.radius = layout.ring_radius(place.rings) + 3
end

local function with_area(place, callback)
	local center = place.plot.center
	place.pending = place.pending + 1
	core.emerge_area(vector.offset(center, -BRIDGE_END, -1, -BRIDGE_END),
		vector.offset(center, BRIDGE_END, 16, BRIDGE_END), function(_, _, remaining)
			if remaining == 0 then
				place.pending = place.pending - 1
				callback()
			end
		end)
end

-- Lays bridges again that were cut while clearing this plot or its neighbours.
local function repair_bridges(plot)
	for row = plot.row - 1, plot.row + 1 do
		local near = plot_at(plot.column, row)
		for side in pairs(near and near.scene and near.bridges or {}) do
			lay_bridge(near.scene, side)
		end
	end
end

-- Goes to a place that is already there.
function scene.visit(place, callback)
	if place.waiting then
		place.waiting[#place.waiting + 1] = callback
		return
	end
	with_area(place, function()
		if not is_standing(place) then
			spawn_objects(place)
		end
		callback(place)
	end)
end

-- Bits of light that rise from the island while it is gone.
local function add_sparks(place)
	local center, radius = place.plot.center, place.plot.radius
	local color = layout.hex(layout.site_color(scene.hue(place.page.url)))
	core.add_particlespawner({
		amount = 25 * radius,
		time = 2 * DISSOLVE_STEPS * DISSOLVE_TIME,
		pos = {min = vector.offset(center, -radius, -1, -radius),
			max = vector.offset(center, radius, (place.rings - 1) * layout.TIER, radius)},
		vel = {min = vector.new(-0.3, 1, -0.3), max = vector.new(0.3, 4, 0.3)},
		exptime = {min = 0.4, max = 1},
		size = {min = 0.5, max = 1.5},
		texture = "[fill:2x2:" .. color,
		glow = 14,
	})
end

local function remove_objects_beyond(place, distance)
	local center = place.plot.center
	for _, object in ipairs(place.objects) do
		local pos = object:get_pos()
		if pos and math.hypot(pos.x - center.x, pos.z - center.z) >= distance then
			object:remove()
		end
	end
end

-- The new island may be higher where somebody stands.
local function lift_players(place)
	local center = place.plot.center
	for _, player in ipairs(core.get_connected_players()) do
		local state = smolrunner.nav.state(player)
		if state and state.place == place then
			local offset = player:get_pos() - center
			local r = math.hypot(offset.x, offset.z)
			local ground = (layout.ring_at(r) - 1) * layout.TIER - 0.5
			if r < place.plot.radius and offset.y < ground then
				player:set_pos(vector.new(center.x + offset.x, ground, center.z + offset.z))
			end
		end
	end
end

-- Shows new content in the same place, for everybody who is there. They see it
-- dissolve and come back; until then place.waiting is set and nav.lua holds them
-- where they are, because there is no ground.
function scene.rebuild(place, page, part, callback)
	place.next = {page, part}
	if place.waiting then
		place.waiting[#place.waiting + 1] = callback
		return
	end
	place.waiting = {callback}

	local function finish()
		if place.next then  -- loaded once more in the meantime
			fill(place, unpack(place.next))
			place.next = nil
		end
		build_terrain(place, BRIDGE_END)
		repair_bridges(place.plot)
		spawn_objects(place)
		lift_players(place)
		local waiting = place.waiting
		place.waiting = nil
		place.pending = place.pending - 1
		for _, done in ipairs(waiting) do
			done(place)
		end
	end
	local function grow(step)
		if step == DISSOLVE_STEPS or place.next then
			return finish()
		end
		build_terrain(place, 0, step / DISSOLVE_STEPS)
		core.after(DISSOLVE_TIME, grow, step + 1)
	end
	local function dissolve(step)
		local extent = step / DISSOLVE_STEPS
		remove_objects_beyond(place, extent * place.plot.radius)
		build_terrain(place, 0, extent)
		if step > 0 then
			return core.after(DISSOLVE_TIME, dissolve, step - 1)
		end
		fill(place, unpack(place.next))
		place.next = nil
		core.after(DISSOLVE_TIME, grow, 1)
	end
	with_area(place, function()
		place.pending = place.pending + 1  -- nobody may build here until it is done
		if not has_company(place) then
			return finish()
		end
		add_sparks(place)
		core.after(DISSOLVE_TIME, dissolve, DISSOLVE_STEPS - 1)
	end)
end

-- Luanti saves the map, but this game starts with new islands every time. So
-- the mod storage knows how many rows of each column have been built on. A column
-- is cleared before its first use, and the others a little at a time, because
-- clearing them all at once would stop a busy server for many seconds.
local storage = core.get_mod_storage()
local built_rows = {}
local old_rows  -- of columns that still have to be cleared
local ROWS_AT_ONCE = 10

local function find_old_islands()
	old_rows = {}
	if storage:get_int("counts_rows") == 0 then
		-- A new world, or one from before the rows were counted.
		for column = 0, (core.get_gametime() or 0) > 60 and 2 or -1 do
			storage:set_int("rows:" .. column, 100)
		end
		storage:set_int("counts_rows", 1)
	end
	for _, key in ipairs(storage:get_keys()) do
		local column = tonumber(key:match("^rows:(%d+)$"))
		if column then
			old_rows[column] = storage:get_int(key)
		end
	end
end

-- Clears the last rows of a column, or all that are left of it.
local function clear_old_rows(column, count)
	local rows = old_rows[column]
	local first = math.max(0, rows - (count or rows))
	local x = column * COLUMN
	core.delete_area(vector.new(x - BRIDGE_END, -16, first * scene.ROW - BRIDGE_END),
		vector.new(x + BRIDGE_END, 47, rows * scene.ROW))
	old_rows[column] = first > 0 and first or nil
	storage:set_string("rows:" .. column, first > 0 and tostring(first) or "")
end

local function count_row(column, row)
	if row >= (built_rows[column] or 0) then
		built_rows[column] = row + 1
		storage:set_int("rows:" .. column, row + 1)
	end
end

-- opts: key, page, part, name (of the player), from (the place they come
-- from), wanted (the plot this history entry had before)
function scene.create(opts, callback)
	if not old_rows then
		find_old_islands()
	end
	local column, row = choose_cell(opts.from, opts.wanted, opts.name)
	if old_rows[column] then
		clear_old_rows(column)
	end
	count_row(column, row)
	local plot = plot_at(column, row)
	local used = plot ~= nil
	if used then
		release(plot)
	else
		plot = {column = column, row = row, center = vector.new(column * COLUMN, 0, row * scene.ROW)}
		plots[column .. " " .. row] = plot
	end
	plot.bridges = {}
	local place = {key = opts.key, owner = opts.name, plot = plot, objects = {}, pending = 0}
	plot.scene = place
	by_key[opts.key] = place
	fill(place, opts.page, opts.part)
	with_area(place, function()
		build_terrain(place, used and BRIDGE_END or 0)
		-- What lies further north belongs to a trail that was just abandoned,
		-- unless this is a place on the way that had to be built again.
		local beyond = plot_at(column, row + 1)
		if used and not opts.wanted and beyond and beyond.radius > 0
				and not (beyond.scene and is_needed(beyond.scene, opts.name)) then
			wipe(beyond)
		end
		if used then
			repair_bridges(plot)
		end
		spawn_objects(place)
		callback(place)
	end)
end

-- The engine drops objects from areas that were briefly inactive (for example
-- while a player was still being moved there), so put missing ones back.
local timer, tidy_timer = 0, 0
core.register_globalstep(function(dtime)
	tidy_timer = tidy_timer + dtime
	if tidy_timer > 60 then
		tidy_timer = 0
		scene.tidy()
	end
	timer = timer + dtime
	if timer < 1 then
		return
	end
	timer = 0
	local column = next(old_rows or {})
	if column then
		clear_old_rows(column, ROWS_AT_ONCE)
	end
	local checked = {}
	for _, player in ipairs(core.get_connected_players()) do
		local state = smolrunner.nav.state(player)
		local place = state and state.place
		if place and not checked[place] then
			checked[place] = true
			if place.pending == 0 and not is_standing(place) then
				spawn_objects(place)
			end
		end
	end
end)
