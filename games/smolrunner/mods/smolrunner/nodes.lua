-- Building blocks of the places. All take their colour from the site.
local function block(name, light)
	core.register_node("smolrunner:" .. name, {
		description = name,
		tiles = {"smolrunner_" .. name .. ".png"},
		paramtype2 = "color",
		palette = "smolrunner_palette.png",
		light_source = light,
		groups = {not_in_creative_inventory = 1},
		diggable = false,
		on_drop = function() end,
	})
end

block("floor", 4)
block("wall", 4)
block("trim", 10)
block("pedestal", 4)

for _, icon in ipairs({"menu", "text", "search", "image", "sound", "binary", "web",
		"telnet", "error", "capsule", "more", "page",
		"back", "forward", "up", "home", "address", "bookmark", "bookmarks"}) do
	core.register_craftitem("smolrunner:icon_" .. icon, {
		description = icon,
		inventory_image = "smolrunner_icon_" .. icon .. ".png",
		groups = {not_in_creative_inventory = 1},
	})
end
