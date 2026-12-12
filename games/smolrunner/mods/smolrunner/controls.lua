-- Chat commands and player setup. The main controls are things in the world;
-- see CONTROLS in scene.lua.
local nav = smolrunner.nav

local REACH = 70

core.override_item("", {range = REACH})

core.register_on_joinplayer(function(player)
	local inventory = player:get_inventory()
	inventory:set_list("main", {})
	inventory:set_size("main", 1)
	player:hud_set_flags({hotbar = false, wielditem = false, healthbar = false, breathbar = false,
		minimap = false, minimap_radar = false})
	player:set_properties({
		visual = "upright_sprite",
		textures = {"smolrunner_gopher.png", "smolrunner_gopher.png"},
		visual_size = {x = 1.2, y = 1.8},
		stepheight = smolrunner.layout.TIER + 0.1,
	})
	player:set_physics_override({speed = 1.5, gravity = 0})
	player:override_day_night_ratio(1)
	player:set_formspec_prepend("bgcolor[#0b1226f4]style_type[field,pwdfield;border=false]"
		.. "style_type[button,button_exit,button_url;bgcolor=#3a4f86]"
		.. "listcolors[#26345a;#3a4f86]")
	nav.join(player)
end)

local function command(name, params, description, func)
	core.register_chatcommand(name, {params = params, description = description, func = function(caller, param)
		local player = core.get_player_by_name(caller)
		if not player or not nav.state(player) then
			return false, "You need to be in the game to do this."
		end
		return func(player, param:trim())
	end})
end

command("go", "<address>", "Open a Gopher or Gemini address", function(player, param)
	if param == "" then
		return false, "Usage: /go <address>, for example /go gopher.floodgap.com"
	end
	nav.open(player, param)
	return true
end)

command("open", "<number>", "Open the thing with this number", function(player, param)
	local place = nav.state(player).place
	for _, exhibit in ipairs(place and place.exhibits or {}) do
		if exhibit.number == tonumber(param) then
			nav.activate(player, exhibit)
			return true
		end
	end
	return false, "There is nothing here with that number."
end)

for name, description in pairs({
	back = "Go back", forward = "Go forward", up = "Go up one level", home = "Go to the start page",
	bookmarks = "Go to your bookmarks",
	reload = "Load this place again", read = "Read this page as text", bookmark = "Add or remove a bookmark",
}) do
	command(name, "", description, function(player)
		nav[name](player)
		return true
	end)
end
