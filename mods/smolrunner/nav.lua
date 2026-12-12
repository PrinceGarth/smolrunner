-- Where each player is, where they have been, and how they move on.
local layout, home, scene, reader, fetcher =
	smolrunner.layout, smolrunner.home, smolrunner.scene, smolrunner.reader, smolrunner.fetcher

local nav = {}
smolrunner.nav = nav

local MAX_HISTORY = 100
-- Gemini and web pages with more text than this open in the reader straight away.
local MUCH_TEXT = 400
-- Clicks closer together than this (microseconds) count as one. Clicks reach the
-- server as slowly as the player's screen draws, and the one after a move would
-- hit whatever the restored view looks at. Much longer would feel unresponsive.
local REPEAT_TIME = 600000

local states = {}

function nav.state(player)
	return states[player:get_player_name()]
end

local function online(name, state)
	return states[name] == state and core.get_player_by_name(name)
end

local function set_status(player, text)
	player:hud_change(nav.state(player).hud_status, "text", text)
end

local function shorten(s, max)
	if #s <= max then
		return s
	end
	-- Do not leave half a character behind.
	return s:sub(1, max):gsub("[\192-\255][\128-\191]*$", "") .. "…"
end

local function set_sky(player, url)
	-- Almost black, with a hint of the site's colour.
	local r, g, b = layout.site_color(scene.hue(url), 0.07)
	local color = {r = r + 3, g = g + 3, b = b + 8}
	player:set_sky({type = "plain", base_color = color, clouds = false})
	player:set_sun({visible = false, sunrise_visible = false})
	player:set_moon({visible = false})
	player:set_stars({visible = false})
end

local WALK_SPEED, BRIDGE_SPEED = 1.5, 3

local function set_speed(player, state, speed)
	if state.speed ~= speed then
		state.speed = speed
		player:set_physics_override({speed = speed, gravity = 1, jump = 1})
	end
end

-- Keeps the player where they are while the ground is gone.
local function hold(player, state)
	if state.speed ~= 0 then
		state.speed = 0
		player:set_physics_override({speed = 0, gravity = 0, jump = 0})
		player:add_velocity(-player:get_velocity())
	end
end

local function remove_signposts(state)
	for _, object in ipairs(state.signposts) do
		if object:get_pos() then
			object:remove()
		end
	end
	state.signposts = {}
end

-- Pictures ------------------------------------------------------------------
--
-- A picture that was opened from a thing on an island becomes a screen there:
-- {number, data, page, files = {state of a player -> name of the file they have}}.
-- Every player gets a file of their own, because the engine takes a name only
-- once until some seconds after it was delivered.

local picture_count, file_count = 0, 0

-- Sends a picture unless the player has it. callback(file, or nil if it failed)
local function send_picture(name, state, picture, callback)
	if not online(name, state) then
		return
	elseif picture.files[state] then
		return callback(picture.files[state])
	end
	file_count = file_count + 1
	local file = ("smolrunner_picture_%d.%s"):format(file_count, picture.page.ext)
	local ok = core.dynamic_add_media(
		{filename = file, filedata = picture.data, to_player = name, ephemeral = true},
		function()
			if online(name, state) then
				picture.files[state] = file
				callback(file)
			end
		end)
	if not ok then
		callback(nil)
	end
end

-- Sends the pictures on the screens of their place to a player.
local function send_screens(name, state)
	local place = state.place
	for _, exhibit in ipairs(place.exhibits) do
		local screen = exhibit.screen
		if screen and not (screen.files[state] and screen.objects[name]) then
			scene.show_screen(place, exhibit, name, state)  -- also removes what is left from an earlier visit
			send_picture(name, state, screen, function(file)
				if file and scene.is_valid(place) and exhibit.screen == screen
						and table.indexof(place.exhibits, exhibit) > 0 then
					scene.show_screen(place, exhibit, name, state)
				end
			end)
		end
	end
end

-- Gets the picture that page announces. callback(picture, or nil if it failed);
-- no answer if the player is gone.
local function load_picture(name, state, page, callback)
	fetcher.blob(page.blob, function(data)
		if not data then
			return callback(nil)
		end
		picture_count = picture_count + 1
		local picture = {number = picture_count, data = data, page = page, files = setmetatable({}, {__mode = "k"})}
		send_picture(name, state, picture, function(file)
			callback(file and picture or nil)
		end)
	end)
end

-- Puts a picture up for everybody on the island. Returns false if its thing is gone.
local function put_up(place, exhibit, picture)
	if not scene.add_screen(place, exhibit, picture) then
		return false
	end
	for _, player in ipairs(core.get_connected_players()) do
		local state = nav.state(player)
		if state and state.place == place then
			send_screens(player:get_player_name(), state)
		end
	end
	return true
end

local function show_image(player, state, page, opts)
	local name, request = player:get_player_name(), state.request
	load_picture(name, state, page, function(picture)
		player = online(name, state)
		if not player or state.request ~= request then
			return
		end
		set_status(player, "")
		if not picture then
			reader.error(name, {url = page.url, message = "The picture could not be loaded."}, function()
				nav.open(core.get_player_by_name(name), page.url, opts)
			end)
		elseif not (opts.exhibit and put_up(opts.exhibit.place, opts.exhibit, picture)) then
			reader.image(name, page, picture.files[state])
		end
	end)
end

-- Does this player want pictures without clicking them?
local AUTO = "smolrunner:load_pictures"

function nav.loads_pictures(player)
	return player:get_meta():get_int(AUTO) == 1
end

local function site_of(address)
	return (address:match("^%a+://([^/?]*)") or ""):lower():gsub("^www%.", "")
end

-- The next picture to load: from the same site, and only while there is room.
local function next_picture(place)
	local screens, found = 0, nil
	for _, exhibit in ipairs(place.exhibits) do
		if exhibit.screen then
			screens = screens + 1
		elseif not found and exhibit.icon == "image" and not exhibit.tried
				and site_of(exhibit.url) == site_of(place.page.url) then
			found = exhibit
		end
	end
	return screens < scene.MAX_SCREENS and found or nil
end

-- Loads the pictures of the place one after the other, while the player is there.
local function load_pictures(name, state, place)
	local player = online(name, state)
	local exhibit = player and fetcher.has_helper and state.place == place and nav.loads_pictures(player)
		and next_picture(place)
	if not exhibit then
		state.loading_pictures = state.loading_pictures ~= place and state.loading_pictures or nil
		return
	end
	state.loading_pictures = place
	exhibit.tried = true
	fetcher.page(exhibit.url, nil, nil, function(page)
		if page.kind ~= "image" or not online(name, state) then
			return load_pictures(name, state, place)
		end
		load_picture(name, state, page, function(picture)
			if picture and not exhibit.screen then
				put_up(place, exhibit, picture)
			end
			load_pictures(name, state, place)
		end)
	end)
end

local function start_pictures(player, state)
	if state.place and state.loading_pictures ~= state.place then
		load_pictures(player:get_player_name(), state, state.place)
	end
end

function nav.set_loads_pictures(player, on)
	player:get_meta():set_int(AUTO, on and 1 or 0)
	start_pictures(player, nav.state(player))
	reader.update_panel(player)
end

-- Shows the picture of a screen in a window.
local function enlarge(player, state, screen)
	local name = player:get_player_name()
	send_picture(name, state, screen, function(file)
		if file then
			reader.image(name, screen.page, file)
		end
	end)
end

-- Connects the player's place to the ones before and after it on their trail.
local function connect(player, state)
	remove_signposts(state)
	for side, word in pairs({[-1] = "Back: ", [1] = "Forward: "}) do
		local entry = state.history[state.index + side]
		if entry then
			scene.add_bridge(state.place, side)
			if scene.is_valid(entry.place) then
				scene.add_bridge(entry.place, -side)
			end
			state.signposts[#state.signposts + 1] =
				scene.add_signpost(state.place, side, player:get_player_name(), word .. entry.title)
		end
	end
end

-- In singleplayer the history is kept for the next time; the islands are not.
-- On a server it would tell the host which pages everybody visited.
local HISTORY = "smolrunner:history"

local function save_history(player, state)
	if not core.is_singleplayer() then
		return
	end
	local out = {}
	for i, entry in ipairs(state.history) do
		out[i] = {url = entry.url, title = entry.title, part = entry.part, search = entry.search}
	end
	player:get_meta():set_string(HISTORY, core.serialize(out))
end

local function load_history(player)
	if not core.is_singleplayer() then
		player:get_meta():set_string(HISTORY, "")  -- an earlier version saved it
		return {}
	end
	local out = {}
	for _, entry in ipairs(core.deserialize(player:get_meta():get_string(HISTORY), true) or {}) do
		if type(entry.url) == "string" and type(entry.title) == "string" and type(entry.part) == "number" then
			out[#out + 1] = entry
		end
	end
	return out
end

local function arrive(player, state, place, entry, opts)
	local center = place.plot.center
	local old, old_place = state.history[state.index], state.place
	if old and old_place and not state.crossing then
		-- Remember where the player stood, for coming back later.
		old.offset = player:get_pos() - old_place.plot.center
		old.yaw, old.pitch = player:get_look_horizontal(), player:get_look_vertical()
	end
	if opts.index then
		state.index = opts.index
	elseif not old or old.url ~= entry.url or old.part ~= entry.part then
		for i = #state.history, state.index + 1, -1 do
			state.history[i] = nil
		end
		state.history[#state.history + 1] = entry
		if #state.history > MAX_HISTORY then
			table.remove(state.history, 1)
		end
		state.index = #state.history
	end
	save_history(player, state)
	local here = state.history[state.index]
	here.place = place
	state.place = place
	if state.crossing and old_place then
		-- Keep walking: same spot of the bridge, seen from the other island.
		local offset = player:get_pos() - old_place.plot.center
		offset.z = offset.z - state.crossing * scene.ROW
		local target = center + offset
		if vector.distance(target, player:get_pos()) > 0.01 then
			player:set_pos(target)
		end
	elseif not (opts.fresh and place == old_place) then
		player:set_pos(center + (here.offset or scene.ENTRANCE))
		player:set_look_horizontal(here.yaw or 0)
		player:set_look_vertical(here.pitch or 0)
	end
	state.crossing = nil
	-- A click still on its way was not meant for this place.
	state.last_click = core.get_us_time()
	state.speed = nil
	set_speed(player, state, WALK_SPEED)
	set_sky(player, entry.url)
	player:hud_change(state.hud_title, "text", shorten(place.page.title, 80))
	player:hud_change(state.hud_url, "text", shorten(entry.url, 110))
	connect(player, state)
	send_screens(player:get_player_name(), state)
	start_pictures(player, state)
	reader.update_panel(player)
end

-- These have a title and an order of their own, menus only have links.
local DOCUMENT = {gemtext = true, html = true}

local function enter(player, state, page, opts)
	local name, request, part = player:get_player_name(), state.request, opts.part or 1
	local key = page.url .. " " .. part
	if page.format == "home" then
		key = key .. " " .. name
	end
	local function done(place)
		player = online(name, state)
		if not player or state.request ~= request or not scene.is_valid(place) then
			return
		end
		set_status(player, "")
		arrive(player, state, place, {url = page.url, title = page.title, part = part, search = page.search}, opts)
		if DOCUMENT[page.format] and not opts.index and part == 1 and layout.text_size(page) > MUCH_TEXT then
			reader.page(name, page)
		end
	end
	local entry = opts.index and state.history[opts.index]
	if entry and scene.is_valid(entry.place) then
		if entry.place.page == page then
			return scene.visit(entry.place, done)
		end
		return scene.rebuild(entry.place, page, part, done)
	end
	local shared = scene.joinable(key, name)
	if shared then
		return scene.visit(shared, done)
	end
	scene.create({key = key, page = page, part = part, name = name, from = state.place,
		wanted = entry and entry.place and entry.place.plot}, done)
end

local function receive(player, state, page, opts)
	local name = player:get_player_name()
	page.search = page.search or opts.search
	if page.kind == "page" and (opts.title or "") ~= "" and not DOCUMENT[page.format] and not opts.query then
		page.title = opts.title
	end
	if page.kind == "page" and layout.count_links(page) > 0 then
		return enter(player, state, page, opts)
	elseif page.kind == "image" then
		return show_image(player, state, page, opts)
	end
	set_status(player, "")
	if state.crossing then
		-- The other end of the bridge is not there, so step back from the edge.
		player:set_pos(vector.offset(player:get_pos(), 0, 0.5, -6 * state.crossing))
		state.crossing, state.speed = nil, nil
		set_speed(player, state, WALK_SPEED)
	end
	if page.kind == "page" then
		reader.page(name, page)
	elseif page.kind == "input" then
		reader.input(name, page)
	elseif page.kind == "external" then
		reader.external(name, page)
	else
		reader.error(name, page, function(fingerprint)
			local again = core.get_player_by_name(name)
			if again then
				local retry = {}
				for key, value in pairs(opts) do
					retry[key] = value
				end
				retry.accept = fingerprint
				nav.open(again, page.url, retry)
			end
		end)
	end
end

-- People leave out the "https://", so these are tried one after the other.
local SCHEMES = fetcher.has_helper and {"gopher://", "https://", "http://"} or {"https://", "http://"}

local function open_typed(player, address, opts)
	local name, first = player:get_player_name(), nil
	local function try(number)
		opts.on_error = function(page)
			first = first or page
			if SCHEMES[number + 1] and not page.answered then
				return try(number + 1)
			end
			player = core.get_player_by_name(name)
			receive(player, nav.state(player), page.answered and page or first, {})
		end
		nav.open(core.get_player_by_name(name), SCHEMES[number] .. address, opts)
	end
	try(1)
end

-- opts: title, query (answer to a question), accept (certificate), part,
-- index (history entry to return to), fresh (skip the cache), search (the page
-- lists search results), exhibit (the thing that was clicked),
-- link (the address comes from a page, so it is complete),
-- on_error (gets the page instead of the player if it is an error)
function nav.open(player, url, opts)
	opts = opts or {}
	url = url:trim()
	local name, state = player:get_player_name(), nav.state(player)
	if not state or url == "" then
		return
	end
	if not url:find("://", 1, true) and not url:find("^about:") and not url:find("^mailto:") and not opts.link then
		return open_typed(player, url:gsub("^//", ""), opts)
	end
	-- Clicking again while a slow server answers must not start all over.
	local simple = not (opts.query or opts.accept or opts.fresh)
	if simple and state.loading == url and state.loading_request == state.request then
		return
	end
	state.request = state.request + 1
	local request = state.request
	if smolrunner.url.is_foreign(url) and (opts.link or url:find("://", 1, true) or url:find("^mailto:")) then
		return receive(player, state, {kind = "external", url = url, title = opts.title or url}, opts)
	end
	local built_in = home.open(url, name)
	local entry = opts.index and state.history[opts.index]
	local known = entry and scene.is_valid(entry.place) and entry.place.page
	if built_in then
		-- Keep the place as it is unless something changed, such as a bookmark.
		if known and not opts.fresh and core.serialize(known) == core.serialize(built_in) then
			built_in = known
		end
		return enter(player, state, built_in, opts)
	elseif known and not opts.fresh then
		return enter(player, state, known, opts)
	end
	local cached = scene.cached(url .. " " .. (opts.part or 1))
	if cached and not opts.fresh and not opts.query then
		return enter(player, state, cached.page, opts)
	end
	state.loading, state.loading_request = url, request
	set_status(player, "Opening " .. shorten(opts.title or url, 70) .. " …")
	fetcher.page(url, opts.query, opts.accept, function(page)
		player = online(name, state)
		if not player or state.request ~= request then
			return
		end
		state.loading = nil
		if page.kind == "error" and opts.on_error then
			return opts.on_error(page)
		end
		receive(player, state, page, opts)
	end, opts.on_error ~= nil)
end

-- Opens a link of a page, or asks for the words if it is a search form.
-- exhibit: the thing that was clicked, if it was one.
function nav.follow(player, link, title, exhibit)
	if link.ask then
		reader.input(player:get_player_name(), {url = link.url, ask = link.ask, prompt = link.ask.prompt})
	else
		nav.open(player, link.url, {title = title, exhibit = exhibit, link = true})
	end
end

function nav.activate(player, exhibit)
	local state = nav.state(player)
	if not state or not state.place then
		return
	end
	-- The controls are in the same spot everywhere, so holding the button or
	-- double-clicking would otherwise go back twice.
	local now = core.get_us_time()
	local repeated = state.last_click and now - state.last_click < REPEAT_TIME
	state.last_click = now
	if repeated then
		return
	end
	local place = exhibit.place or state.place
	local elsewhere = place ~= state.place
	if exhibit.line then
		reader.page_at_line(player:get_player_name(), place.page, exhibit.line)
	elseif elsewhere and exhibit.action == "read" then
		reader.page(player:get_player_name(), place.page)
	elseif elsewhere and exhibit.action == "up" then
		nav.open(player, place.page.up or home.URL)
	elseif elsewhere and (exhibit.action == "reload" or exhibit.action == "bookmark") then
		core.chat_send_player(player:get_player_name(), "That belongs to another island. Go there first.")
	elseif exhibit.action then
		nav[exhibit.action](player)
	elseif exhibit.screen then
		enlarge(player, state, exhibit.screen)
	elseif exhibit.part then
		state.request = state.request + 1
		enter(player, state, place.page, {part = exhibit.part})
	else
		nav.follow(player, exhibit, exhibit.name, exhibit)
	end
end

function nav.go_to_history(player, index)
	local state = nav.state(player)
	local entry = state.history[index]
	if entry then
		nav.open(player, entry.url, {index = index, part = entry.part, title = entry.title, search = entry.search})
		return true
	end
	set_status(player, "")
	core.chat_send_player(player:get_player_name(), "There is nothing further that way.")
end

function nav.back(player)
	nav.go_to_history(player, nav.state(player).index - 1)
end

function nav.forward(player)
	nav.go_to_history(player, nav.state(player).index + 1)
end

function nav.up(player)
	local place = nav.state(player).place
	local up = place and place.page.up
	nav.open(player, up or home.URL)
end

function nav.home(player)
	nav.open(player, home.URL)
end

function nav.bookmarks(player)
	nav.open(player, home.BOOKMARKS)
end

function nav.reload(player)
	local state = nav.state(player)
	local entry = state.history[state.index]
	if entry then
		nav.open(player, entry.url, {index = state.index, part = entry.part, title = entry.title, fresh = true,
			search = entry.search})
	end
end

function nav.read(player)
	local place = nav.state(player).place
	if place then
		reader.page(player:get_player_name(), place.page)
	end
end

function nav.address(player)
	local state = nav.state(player)
	local here = state.history[state.index]
	reader.address(player:get_player_name(), here and not here.url:find("^about:") and here.url or "")
end

function nav.bookmark(player)
	local state, name = nav.state(player), player:get_player_name()
	local here = state.history[state.index]
	if not here or here.url:find("^about:") then
		return core.chat_send_player(name, "This place is always one click away; no bookmark needed.")
	end
	local added = home.toggle_bookmark(name, here.url, here.title)
	scene.update_bookmarks()
	core.chat_send_player(name, (added and "Bookmarked: " or "Bookmark removed: ") .. here.title)
	local note = home.bookmark_note()
	if added and note ~= "" then
		core.chat_send_player(name, note)
	end
	reader.update_panel(player)
end

-- Forgets everything but the place the player is in.
function nav.clear_history(player)
	local state = nav.state(player)
	if not state.place or state.crossing then
		return
	end
	state.history, state.index = {state.history[state.index]}, 1
	save_history(player, state)
	connect(player, state)
	reader.update_panel(player)
end

function nav.join(player)
	local function text(y, color, size)
		return player:hud_add({type = "text", position = {x = 0.5, y = 0}, offset = {x = 0, y = y},
			alignment = {x = 0, y = 1}, number = color, size = {x = size, y = size}, text = "", z_index = 10})
	end
	local history = load_history(player)
	if #history > 0 and history[#history].url == home.URL then
		history[#history] = nil  -- the start page is opened again now
	end
	states[player:get_player_name()] = {
		signposts = {},
		history = history, index = #history, request = 0,
		hud_title = text(10, 0xFFD878, 2), hud_url = text(50, 0xA8B4CC, 1), hud_status = text(78, 0x8DF0B1, 2),
	}
	scene.update_bookmarks()
	nav.home(player)
end

-- Crossing bridges. The halfway lines of the two directions are apart, so that
-- nobody flips back and forth while standing in the middle.
local NORTH_LINE, SOUTH_LINE = scene.ROW / 2 - 0.5, -scene.ROW / 2 - 1.5

core.register_globalstep(function()
	for _, player in ipairs(core.get_connected_players()) do
		local state = nav.state(player)
		local place = state and state.place
		if place and place.waiting and not state.crossing then
			hold(player, state)
		elseif place and not state.crossing then
			local offset = player:get_pos() - place.plot.center
			local side = offset.z > NORTH_LINE and 1 or offset.z < SOUTH_LINE and -1
			if side and state.history[state.index + side] and offset.y > -3 then
				state.crossing = side
				set_speed(player, state, 0)
				nav.go_to_history(player, state.index + side)
			elseif offset.y < -12 or math.abs(offset.x) > 90 or math.abs(offset.z) > scene.ROW / 2 + 6 then
				player:set_pos(place.plot.center + scene.ENTRANCE)
			else
				-- Bridges are long, so walking on them is faster.
				local on_bridge = math.abs(offset.z) > place.plot.radius + 1
				set_speed(player, state, on_bridge and BRIDGE_SPEED or WALK_SPEED)
			end
		end
	end
end)

core.register_on_leaveplayer(function(player)
	remove_signposts(states[player:get_player_name()])
	states[player:get_player_name()] = nil
end)
