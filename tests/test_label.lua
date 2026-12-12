-- Run with: luajit tests/test_label.lua
local dir = arg[0]:match("^(.*)/[^/]*$") or "."
local mod = dir .. "/../mods/smolrunner"
core = {
	get_modpath = function() return mod end,
	get_dir_list = function(path)
		local out, list = {}, io.popen("ls '" .. path .. "'")
		for name in list:lines() do out[#out + 1] = name end
		list:close()
		return out
	end,
}
local label = dofile(mod .. "/label.lua")

local function lines(text, width, max)
	local out = {}
	for _, line in ipairs(label.wrap(text, width or 40, max or 3)) do
		local codes = {}
		for _, c in ipairs(line) do codes[#codes + 1] = c < 128 and string.char(c) or ("<%x>"):format(c) end
		out[#out + 1] = table.concat(codes)
	end
	return table.concat(out, "|")
end
local function same(got, want)
	assert(got == want, ("got %s\nwant %s"):format(got, want))
end

same(lines("one two three", 7), "one two|three")
same(lines("abcdefgh", 3, 2), "abc|de<2026>")
-- Characters that pages like to use
same(lines("Top ↑ next → „x“ † ♥ Việt ș"), "Top <2191> next <2192> <201e>x<201c> <2020> <2665> Vi<1ec7>t <219>")
-- Others that look much the same stand in for those without a picture.
same(lines("e‑mail ♡ ★ ➜ ✓"), "e-mail <2665> * <2192> <221a>")
same(lines("a 😀 b"), "a b")

assert(label.can_show("1 文") and label.can_show("☼"))
assert(not label.can_show("文字") and not label.can_show("😀 ") and not label.can_show(""))
print("label: ok")
