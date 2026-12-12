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

-- Characters that stand in for others, which have no picture.
local INSTEAD = {}
for char, others in pairs({
	["-"] = {0x2010, 0x2011, 0x2012, 0x2015}, ["*"] = {0x2605, 0x2606, 0x2726, 0x2727, 0x2729, 0x272a, 0x2730, 0x2731},
	["~"] = {0x2dc, 0x223c}, ["\""] = {0x201f, 0x2033}, ["'"] = {0x201b, 0x2bb, 0x2bc, 0x2032},
	[0x2665] = {0x2661, 0x2763, 0x2764}, [0x221a] = {0x2713, 0x2714}, [0x2022] = {0x2219, 0x2023, 0x2043},
	[0x2192] = {0x21d2, 0x2794, 0x2799, 0x279c, 0x279e, 0x27a1, 0x27a4, 0x27f6}, [0x2190] = {0x21d0, 0x2b05, 0x27f5},
	[0x25ba] = {0x25b6, 0x25b8, 0x25b9}, [0x25c4] = {0x25c0, 0x25c2}, [0x25bc] = {0x25be, 0x25bd}, [0x25b2] = {0x25b4, 0x25b3},
}) do
	for _, other in ipairs(others) do
		INSTEAD[other] = type(char) == "string" and char:byte() or char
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
		code = available[code] and code or INSTEAD[code] or code
		-- Characters without a picture (emoji and the like) are left out.
		if code == 32 or available[code] then
			out[#out + 1] = code
		end
	end
	return out
end

-- Is there anything to see of this text?
function label.can_show(text)
	for _, code in ipairs(codepoints(text)) do
		if code ~= 32 then
			return true
		end
	end
	return false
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
