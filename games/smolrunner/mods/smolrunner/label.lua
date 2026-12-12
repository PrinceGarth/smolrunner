-- Renders text to textures by combining one small picture per character.
local label = {}

local GLYPH_W, GLYPH_H, PAD = 12, 22, 8

local available = {}
for _, file in ipairs(core.get_dir_list(core.get_modpath("smolrunner") .. "/textures", false)) do
	local hex = file:match("^smolrunner_u(%x+)%.png$")
	if hex then
		available[tonumber(hex, 16)] = file
	end
end

local function codepoints(s)
	local out = {}
	for char in s:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
		local b = char:byte()
		local code = b
		if b >= 240 then code = b - 240
		elseif b >= 224 then code = b - 224
		elseif b >= 192 then code = b - 192 end
		for i = 2, #char do
			code = code * 64 + char:byte(i) - 128
		end
		-- Characters without a picture (emoji and the like) are left out.
		if code == 32 or available[code] then
			out[#out + 1] = code
		end
	end
	return out
end

-- Word wrap to lists of code points; the last line ends in "…" if cut.
function label.wrap(text, width, max_lines)
	local lines, line, word = {}, {}, {}
	local function push_line()
		lines[#lines + 1] = line
		line = {}
	end
	local function push_word()
		if #word == 0 then
			return
		end
		if #line > 0 and #line + 1 + #word > width then
			push_line()
		end
		if #line > 0 then
			line[#line + 1] = 32
		end
		for _, c in ipairs(word) do
			if #line == width then
				push_line()
			end
			line[#line + 1] = c
		end
		word = {}
	end
	for _, c in ipairs(codepoints(text)) do
		if c == 32 then
			push_word()
		else
			word[#word + 1] = c
		end
		if #lines > max_lines then
			break
		end
	end
	push_word()
	if #line > 0 then
		push_line()
	end
	if #lines > max_lines then
		for i = #lines, max_lines + 1, -1 do
			lines[i] = nil
		end
		local last = lines[max_lines]
		last[math.min(#last + 1, width)] = 0x2026
	end
	return lines
end

-- A colour between two others, all as "#rrggbb".
local function mix(a, b, share)
	local out = {}
	for i = 2, 6, 2 do
		local from, to = tonumber(a:sub(i, i + 1), 16), tonumber(b:sub(i, i + 1), 16)
		out[#out + 1] = ("%02x"):format(math.floor(from + (to - from) * share + 0.5))
	end
	return "#" .. table.concat(out)
end

-- Returns texture, width / height ratio. The frame glows inwards.
function label.texture(text, opts)
	local columns = opts.columns or 20
	local lines = label.wrap(text, columns, opts.lines or 3)
	local w = columns * GLYPH_W + 2 * PAD
	local h = math.max(#lines, 1) * GLYPH_H + 2 * PAD
	local parts = {("[combine:%dx%d"):format(w, h)}
	for row, line in ipairs(lines) do
		local x0 = opts.left and PAD or math.floor((w - #line * GLYPH_W) / 2)
		for column, code in ipairs(line) do
			if code ~= 32 then
				parts[#parts + 1] = ("%d,%d=%s"):format(x0 + (column - 1) * GLYPH_W,
					PAD + (row - 1) * GLYPH_H, available[code])
			end
		end
	end
	local color, background = opts.color or "#ffffff", opts.background or "#05070f"
	local border = opts.border or color
	local fills = {("[fill:%dx%d:%s"):format(w, h, border)}
	for inset, share in ipairs({0, 0.6, 0.78, 0.9, 1}) do
		if share > 0 then
			fills[#fills + 1] = ("[fill:%dx%d:%d,%d:%s"):format(w - 2 * inset, h - 2 * inset, inset, inset,
				mix(border, background, share))
		end
	end
	return ("%s^(%s^[multiply:%s)"):format(table.concat(fills, "^"), table.concat(parts, ":"), color), w / h
end

return label
