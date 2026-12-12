-- Building blocks of the places. All take their colour from the site.
local layout = smolrunner.layout

-- A node takes its colour from param2; only the first 32 entries are used.
local pixels = {}
for i = 0, 255 do
	local r, g, b = layout.site_color(i)
	pixels[#pixels + 1] = {r = r, g = g, b = b, a = 255}
end
local PALETTE = "[png:" .. core.encode_base64(core.encode_png(16, 16, pixels))

local function block(name, light, tiles)
	core.register_node("smolrunner:" .. name, {
		description = name,
		tiles = tiles,
		paramtype2 = "color",
		palette = PALETTE,
		light_source = light,
		groups = {not_in_creative_inventory = 1},
		diggable = false,
		on_drop = function() end,
	})
end

-- One square of the grid covers two by two nodes.
local grid = {name = "smolrunner_floor.png", align_style = "world", scale = 2}
block("floor", 4, {grid})
block("wall", 4, {"smolrunner_wall.png"})
block("trim", 10, {"smolrunner_trim.png", "smolrunner_trim.png", "smolrunner_trim_side.png"})
block("pedestal", 4, {"smolrunner_pedestal.png"})

for _, icon in ipairs({"menu", "text", "search", "image", "sound", "binary", "web",
		"telnet", "mail", "other", "error", "capsule", "more", "page",
		"back", "forward", "reload", "up", "home", "address", "bookmark", "unbookmark", "bookmarks"}) do
	core.register_craftitem("smolrunner:icon_" .. icon, {
		description = icon,
		inventory_image = "smolrunner_icon_" .. icon .. ".png",
		groups = {not_in_creative_inventory = 1},
	})
end
