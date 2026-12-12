-- Turns HTML into the lines that pages consist of. Simple, old-fashioned pages
-- are the goal: no CSS, no scripts. Pure functions without engine calls, so
-- that this file also runs in Luanti's async environment and in plain LuaJIT.
--
-- The source is read once from start to end. Open elements are only counted,
-- so neither broken nor deeply nested pages can make this slow or fail.
local html = {}
local url = smolrunner.url  -- url.lua has to be loaded first

local SHORT_LINK = 40  -- bytes
local MAX_LINES = 20000
local TOO_LONG = "[Page cut off here: too long]"

-- Characters ---------------------------------------------------------------

local UNKNOWN = "\239\191\189"

-- What Windows-1252 has where Unicode has control characters.
local CP1252 = {
	[128] = 0x20AC, [130] = 0x201A, [131] = 0x0192, [132] = 0x201E, [133] = 0x2026, [134] = 0x2020,
	[135] = 0x2021, [136] = 0x02C6, [137] = 0x2030, [138] = 0x0160, [139] = 0x2039, [140] = 0x0152,
	[142] = 0x017D, [145] = 0x2018, [146] = 0x2019, [147] = 0x201C, [148] = 0x201D, [149] = 0x2022,
	[150] = 0x2013, [151] = 0x2014, [152] = 0x02DC, [153] = 0x2122, [154] = 0x0161, [155] = 0x203A,
	[156] = 0x0153, [158] = 0x017E, [159] = 0x0178,
}

local function char(code)
	code = CP1252[code] or code
	if code < 1 or code > 0x10FFFF or code >= 0xD800 and code <= 0xDFFF or code >= 128 and code < 160 then
		return UNKNOWN
	elseif code < 0x80 then
		return string.char(code)
	end
	local out = ""
	local first = code < 0x800 and 0xC0 or code < 0x10000 and 0xE0 or 0xF0
	local rest = code < 0x800 and 1 or code < 0x10000 and 2 or 3
	for _ = 1, rest do
		out = string.char(0x80 + code % 64) .. out
		code = math.floor(code / 64)
	end
	return string.char(first + code) .. out
end

local FROM_CP1252 = {}
for byte = 128, 255 do
	FROM_CP1252[string.char(byte)] = char(byte)
end

-- The length of the UTF-8 character at this position, or nil if it is broken.
local function utf8_length(s, i)
	local a, b, c, d = s:byte(i, i + 3)
	local function more(byte)
		return byte and byte >= 128 and byte < 192
	end
	if a >= 0xC2 and a < 0xE0 then
		return more(b) and 2
	elseif a >= 0xE0 and a < 0xF0 then
		local ok = more(b) and more(c) and not (a == 0xE0 and b < 0xA0) and not (a == 0xED and b >= 0xA0)
		return ok and 3
	elseif a >= 0xF0 and a < 0xF5 then
		local ok = more(b) and more(c) and more(d) and not (a == 0xF0 and b < 0x90) and not (a == 0xF4 and b >= 0x90)
		return ok and 4
	end
end

-- Returns s with broken characters replaced, and how many were broken and how many not.
local function repair_utf8(s)
	local out, start, broken, good = {}, 1, 0, 0
	local i = s:find("[\128-\255]")
	while i do
		local length = utf8_length(s, i)
		if not length then
			broken = broken + 1
			out[#out + 1] = s:sub(start, i - 1)
			out[#out + 1] = UNKNOWN
			start = i + 1
		else
			good = good + 1
		end
		i = s:find("[\128-\255]", i + (length or 1))
	end
	out[#out + 1] = s:sub(start)
	return table.concat(out), broken, good
end

-- The bytes 128 to 255 of other character sets.
local CHARSETS = {
	cp1250 = "€�‚�„…†‡�‰Š‹ŚŤŽŹ�‘’“”•–—�™š›śťžź\194\160ˇ˘Ł¤Ą¦§¨©Ş«¬\194\173®Ż°±˛ł´µ¶·¸ąş»Ľ˝ľż"
		.. "ŔÁÂĂÄĹĆÇČÉĘËĚÍÎĎĐŃŇÓÔŐÖ×ŘŮÚŰÜÝŢßŕáâăäĺćçčéęëěíîďđńňóôőö÷řůúűüýţ˙",
	latin2 = "€�‚�„…†‡�‰Š‹ŚŤŽŹ�‘’“”•–—�™š›śťžź\194\160Ą˘Ł¤ĽŚ§¨ŠŞŤŹ\194\173ŽŻ°ą˛ł´ľśˇ¸šşťź˝žż"
		.. "ŔÁÂĂÄĹĆÇČÉĘËĚÍÎĎĐŃŇÓÔŐÖ×ŘŮÚŰÜÝŢßŕáâăäĺćçčéęëěíîďđńňóôőö÷řůúűüýţ˙",
	cp1251 = "ЂЃ‚ѓ„…†‡€‰Љ‹ЊЌЋЏђ‘’“”•–—�™љ›њќћџ\194\160ЎўЈ¤Ґ¦§Ё©Є«¬\194\173®Ї°±Ііґµ¶·ё№є»јЅѕї"
		.. "АБВГДЕЖЗИЙКЛМНОПРСТУФХЦЧШЩЪЫЬЭЮЯабвгдежзийклмнопрстуфхцчшщъыьэюя",
	koi8 = "─│┌┐└┘├┤┬┴┼▀▄█▌▐░▒▓⌠■∙√≈≤≥\194\160⌡°²·÷═║╒ёє╔ії╗╘╙╚╛ґ╝╞╟╠╡ЁЄ╣ІЇ╦╧╨╩╪Ґ╬©"
		.. "юабцдефгхийклмнопярстужвьызшэщчъЮАБЦДЕФГХИЙКЛМНОПЯРСТУЖВЬЫЗШЭЩЧЪ",
	cp1253 = "€�‚ƒ„…†‡�‰�‹�����‘’“”•–—�™�›����\194\160΅Ά£¤¥¦§¨©�«¬\194\173®―°±²³΄µ¶·ΈΉΊ»Ό½ΎΏ"
		.. "ΐΑΒΓΔΕΖΗΘΙΚΛΜΝΞΟΠΡ�ΣΤΥΦΧΨΩΪΫάέήίΰαβγδεζηθικλμνξοπρςστυφχψωϊϋόύώ�",
	cp1254 = "€�‚ƒ„…†‡ˆ‰Š‹Œ����‘’“”•–—˜™š›œ��Ÿ\194\160¡¢£¤¥¦§¨©ª«¬\194\173®¯°±²³´µ¶·¸¹º»¼½¾¿"
		.. "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏĞÑÒÓÔÕÖ×ØÙÚÛÜİŞßàáâãäåæçèéêëìíîïğñòóôõö÷øùúûüışÿ",
	latin9 = "€�‚ƒ„…†‡ˆ‰Š‹Œ�Ž��‘’“”•–—˜™š›œ�žŸ\194\160¡¢£€¥Š§š©ª«¬\194\173®¯°±²³Žµ¶·ž¹º»ŒœŸ¿"
		.. "ÀÁÂÃÄÅÆÇÈÉÊËÌÍÎÏÐÑÒÓÔÕÖ×ØÙÚÛÜÝÞßàáâãäåæçèéêëìíîïðñòóôõö÷øùúûüýþÿ",
}
for name, characters in pairs(CHARSETS) do
	local set, byte = {}, 128
	for character in characters:gmatch("[%z\1-\127\194-\244][\128-\191]*") do
		set[string.char(byte)], byte = character, byte + 1
	end
	CHARSETS[name] = set
end
for alias, name in pairs({["windows-1250"] = "cp1250", ["iso-8859-2"] = "latin2", ["windows-1251"] = "cp1251",
		["koi8-r"] = "koi8", ["koi8-u"] = "koi8", ["windows-1253"] = "cp1253", ["iso-8859-7"] = "cp1253",
		["windows-1254"] = "cp1254", ["iso-8859-9"] = "cp1254", ["iso-8859-15"] = "latin9"}) do
	CHARSETS[alias] = CHARSETS[name]
end

local UTF8 = {["utf-8"] = true, utf8 = true}
local LATIN = {["iso-8859-1"] = true, ["iso8859-1"] = true, latin1 = true, ["windows-1252"] = true, cp1252 = true}

local function is_utf16(bytes)
	local mark = bytes:sub(1, 2)
	return mark == "\255\254" or mark == "\254\255"
end

local function from_utf16(bytes)
	local low, high = 1, 2  -- where the two halves of a unit are
	if bytes:byte() == 254 then
		low, high = 2, 1
	end
	local out, waiting = {}, nil
	for i = 3, #bytes - 1, 2 do
		local pair = {bytes:byte(i, i + 1)}
		local unit = pair[high] * 256 + pair[low]
		local is_second = unit >= 0xDC00 and unit < 0xE000
		if waiting and is_second then
			out[#out + 1] = char(0x10000 + (waiting - 0xD800) * 0x400 + unit - 0xDC00)
			waiting = nil
		else
			if waiting then
				out[#out + 1] = UNKNOWN
				waiting = nil
			end
			if unit >= 0xD800 and unit < 0xDC00 then
				waiting = unit
			else
				out[#out + 1] = char(unit)
			end
		end
	end
	return table.concat(out)
end

-- Makes UTF-8 of whatever a server sent. The result is always valid.
function html.decode(bytes)
	if is_utf16(bytes) then
		return from_utf16(bytes)
	end
	if bytes:sub(1, 3) == "\239\187\191" then
		return (repair_utf8(bytes:sub(4)))
	end
	local charset = bytes:sub(1, 4096):lower():match("<meta[^>]-charset%s*=%s*[\"']?%s*([%w_:.-]+)")
	if CHARSETS[charset] then
		return (bytes:gsub("[\128-\255]", CHARSETS[charset]))
	elseif not LATIN[charset] then
		local text, broken, good = repair_utf8(bytes)
		-- Some pages say that they are UTF-8, but have never been.
		if broken == 0 or UTF8[charset] and good > 0 then
			return text
		end
	end
	return (bytes:gsub("[\128-\255]", FROM_CP1252))
end

-- The named characters of HTML 4.
local ENTITIES = {quot = 34, amp = 38, lt = 60, gt = 62, apos = 39}
-- Old pages often leave out the semicolon after these.
local SLOPPY = {amp = true, lt = true, gt = true, quot = true}
do
	local code = 160
	for name in ([[nbsp iexcl cent pound curren yen brvbar sect uml copy ordf laquo not shy reg macr deg plusmn
		sup2 sup3 acute micro para middot cedil sup1 ordm raquo frac14 frac12 frac34 iquest Agrave Aacute Acirc
		Atilde Auml Aring AElig Ccedil Egrave Eacute Ecirc Euml Igrave Iacute Icirc Iuml ETH Ntilde Ograve Oacute
		Ocirc Otilde Ouml times Oslash Ugrave Uacute Ucirc Uuml Yacute THORN szlig agrave aacute acirc atilde auml
		aring aelig ccedil egrave eacute ecirc euml igrave iacute icirc iuml eth ntilde ograve oacute ocirc otilde
		ouml divide oslash ugrave uacute ucirc uuml yacute thorn yuml]]):gmatch("%w+") do
		ENTITIES[name], SLOPPY[name] = code, true
		code = code + 1
	end
	for name, value in ([[OElig 338 oelig 339 Scaron 352 scaron 353 Yuml 376 fnof 402 circ 710 tilde 732 Alpha 913
		Beta 914 Gamma 915 Delta 916 Epsilon 917 Zeta 918 Eta 919 Theta 920 Iota 921 Kappa 922 Lambda 923 Mu 924
		Nu 925 Xi 926 Omicron 927 Pi 928 Rho 929 Sigma 931 Tau 932 Upsilon 933 Phi 934 Chi 935 Psi 936 Omega 937
		alpha 945 beta 946 gamma 947 delta 948 epsilon 949 zeta 950 eta 951 theta 952 iota 953 kappa 954 lambda 955
		mu 956 nu 957 xi 958 omicron 959 pi 960 rho 961 sigmaf 962 sigma 963 tau 964 upsilon 965 phi 966 chi 967
		psi 968 omega 969 thetasym 977 upsih 978 piv 982 ensp 8194 emsp 8195 thinsp 8201 zwnj 8204 zwj 8205
		lrm 8206 rlm 8207 ndash 8211 mdash 8212 lsquo 8216 rsquo 8217 sbquo 8218 ldquo 8220 rdquo 8221 bdquo 8222
		dagger 8224 Dagger 8225 bull 8226 hellip 8230 permil 8240 prime 8242 Prime 8243 lsaquo 8249 rsaquo 8250
		oline 8254 frasl 8260 euro 8364 image 8465 weierp 8472 real 8476 trade 8482 alefsym 8501 larr 8592
		uarr 8593 rarr 8594 darr 8595 harr 8596 crarr 8629 lArr 8656 uArr 8657 rArr 8658 dArr 8659 hArr 8660
		forall 8704 part 8706 exist 8707 empty 8709 nabla 8711 isin 8712 notin 8713 ni 8715 prod 8719 sum 8721
		minus 8722 lowast 8727 radic 8730 prop 8733 infin 8734 ang 8736 and 8743 or 8744 cap 8745 cup 8746
		int 8747 there4 8756 sim 8764 cong 8773 asymp 8776 ne 8800 equiv 8801 le 8804 ge 8805 sub 8834 sup 8835
		nsub 8836 sube 8838 supe 8839 oplus 8853 otimes 8855 perp 8869 sdot 8901 lceil 8968 rceil 8969
		lfloor 8970 rfloor 8971 lang 9001 rang 9002 loz 9674 spades 9824 clubs 9827 hearts 9829 diams 9830]])
		:gmatch("(%w+) (%d+)") do
		ENTITIES[name] = tonumber(value)
	end
end

-- strict is for addresses, where "&copy=1" is not a copyright sign.
local function entities(s, strict)
	return (s:gsub("&(#?%w+)(;?)", function(name, semicolon)
		if semicolon == ";" and ENTITIES[name] then
			return char(ENTITIES[name])
		end
		local digits, rest = name:match("^#(%d+)(.*)$")
		local code = tonumber(digits)
		if not code then
			digits, rest = name:match("^#[xX](%x+)(.*)$")
			code = digits and tonumber(digits, 16)
		end
		for n = strict and 0 or math.min(6, #name), 2, -1 do
			if code then
				break
			elseif SLOPPY[name:sub(1, n)] then
				code, rest = ENTITIES[name:sub(1, n)], name:sub(n + 1)
			end
		end
		return code and char(code) .. rest .. (rest ~= "" and semicolon or "")
	end))
end

-- Text helpers -------------------------------------------------------------

-- Drops control characters, and the kinds of space and hyphen that only a
-- browser can make use of.
local function clean(s)
	return (s:gsub("[%z\1-\31\127]", ""):gsub("\194[\128-\159\173]", ""):gsub("\194\160", " "))
end

-- Not "%s+$", which gets slow on long runs of spaces.
local function trim_end(s)
	return s:match("^(.*%S)") or ""
end

local function trim(s)
	return trim_end(s):match("^%s*(.*)$")
end

-- Text of a title or an attribute, on one line.
local function tidy(s, strict)
	return trim(clean(entities(s:gsub("%s+", " "), strict):gsub("%s", " ")))
end

local function length(s)
	return select(2, s:gsub("[^\128-\191]", ""))
end

-- Beyond this column, a tab is one space, or a page of tabs would grow eightfold.
local MAX_TAB_COLUMN = 10000

-- Replaces tabs. column is how much of the line there is already.
local function expand_tabs(s, column)
	if not s:find("\t", 1, true) then
		return s, column + length(s)
	end
	local out = {}
	for part, tab in s:gmatch("([^\t]*)(\t?)") do
		column = column + length(part)
		out[#out + 1] = part
		if tab ~= "" then
			local width = column < MAX_TAB_COLUMN and 8 - column % 8 or 1
			out[#out + 1] = (" "):rep(width)
			column = column + width
		end
	end
	return table.concat(out), column
end

-- Plain text -> lines
function html.plain(text)
	local lines, filled = {}, 0
	text = text:gsub("\r\n?", "\n"):gsub("\27%[[^@-~]*[@-~]?", ""):gsub("\27[%z\1-\127]?", "")
	for line in (text .. "\n"):gmatch("([^\n]*)\n") do
		if #lines == MAX_LINES then
			lines[#lines + 1] = {t = "text", s = TOO_LONG}
			return lines
		end
		line = trim_end(clean((expand_tabs(line, 0))))
		lines[#lines + 1] = {t = "pre", s = line}
		filled = line ~= "" and #lines or filled
	end
	for i = #lines, filled + 1, -1 do
		lines[i] = nil
	end
	return lines
end

-- Links --------------------------------------------------------------------

-- Which thing stands for a link; the same as in the helper's parse.py.
local GOPHER_ICONS = {
	["0"] = "text", ["1"] = "menu", ["2"] = "telnet", ["3"] = "error", ["7"] = "search", ["8"] = "telnet",
	T = "telnet", g = "image", I = "image", p = "image", [":"] = "image", s = "sound", ["<"] = "sound",
	h = "web", M = "text", c = "text", x = "text",
}
local EXTENSIONS = {}
for icon, names in pairs({
	image = "png jpg jpeg gif webp bmp",
	sound = "ogg mp3 wav flac opus mid",
	binary = "zip gz tar pdf exe iso epub bin 7z xz",
	text = "txt md c py log",
}) do
	for name in names:gmatch("%S+") do
		EXTENSIONS[name] = icon
	end
end

local function icon_for(address)
	local scheme, path = address:match("^(%a[%w+.-]*)://[^/?]*([^?]*)")
	if scheme == "gopher" then
		return path:sub(2, 2) == "" and "menu" or GOPHER_ICONS[path:sub(2, 2)] or "binary"
	elseif scheme == "telnet" then
		return "telnet"
	elseif smolrunner.url.is_foreign(address) then
		return address:find("^mailto:") and "mail" or "other"
	end
	local icon = path and EXTENSIONS[(path:match("%.(%w+)$") or ""):lower()]
	if scheme == "nex" then
		return path:find("/$") and "menu" or icon or "text"
	end
	return icon or scheme == "gemini" and "capsule" or "web"
end

local MAX_NAME = 80  -- bytes
-- The length of all different addresses on a page together. Links beyond that
-- stay plain text, so that a crafted page cannot take up much time or memory.
local MAX_ADDRESSES = 8000000

-- What to call a link that has no name of its own.
local function file_name(address)
	local name = smolrunner.url.last_part(address):gsub("%%(%x%x)", function(digits)
		return string.char(tonumber(digits, 16))
	end)
	if #name > MAX_NAME then
		name = name:sub(1, MAX_NAME):gsub("[\192-\255][\128-\191]*$", "")
	end
	return clean((repair_utf8(name)))
end

-- HTML ---------------------------------------------------------------------

local function set(names)
	local out = {}
	for name in names:gmatch("%S+") do
		out[name] = true
	end
	return out
end

-- Elements that stand on lines of their own.
local BLOCK = set("p div li ul ol dl dt dd dir menu table caption thead tbody tfoot tr td th h1 h2 h3 h4 h5 h6 "
	.. "pre xmp listing blockquote center form fieldset legend address hr section article header footer nav main "
	.. "aside figure figcaption details summary body html frameset noframes")
-- Elements without an end tag.
local VOID = set("area base br col embed frame hr img input link meta param source track wbr")
-- Elements that often have no end tag. They end before any of the tags in "by", and
-- with the element they are in. within: the elements that can hold more of their kind.
local ROWS = "tr tbody thead tfoot caption"
local ENDS = {
	li = {by = set("li"), within = set("ul ol menu dir")},
	dt = {by = set("dt dd"), within = set("dl")},
	tr = {by = set(ROWS), within = set("table")},
	td = {by = set("td th " .. ROWS), within = set("table")},
	p = {by = BLOCK, within = {}},
}
ENDS.dd, ENDS.th = ENDS.dt, ENDS.td
local LISTS = set("ul ol menu dir")
-- Everything up to the end tag is left out.
local DROPPED = set("script style textarea select button template title svg")
-- Without their end tag, these swallow the rest of the page, as in browsers.
local SWALLOWS = set("script style")
local STYLE = {b = "b", strong = "b", i = "i", em = "i", cite = "i", dfn = "i", var = "i",
	code = "mono", tt = "mono", kbd = "mono", samp = "mono"}

-- Reads attributes from pos on. Returns them and the position after the tag,
-- or only nil if the tag never ends.
local function read_attributes(source, pos)
	local attrs = {}
	while true do
		pos = source:find("[^%s/]", pos)
		if not pos then
			return nil
		elseif source:byte(pos) == 62 then  -- ">"
			return attrs, pos + 1
		end
		local _, stop = source:find("^=?[^%s=>/]*", pos)
		local name, value = source:sub(pos, stop):lower(), ""
		pos = stop + 1
		local _, equals = source:find("^%s*=%s*", pos)
		if equals then
			pos = equals + 1
			local quote = source:match("^[\"']", pos)
			if quote then
				stop = source:find(quote, pos + 1, true)
				if not stop then
					return nil
				end
				value, pos = source:sub(pos + 1, stop - 1), stop + 1
			else
				value = source:match("^[^%s>]*", pos)
				pos = pos + #value
			end
		end
		attrs[name] = attrs[name] or value
	end
end

local function is_hidden(attrs)
	-- The last one is the "[edit]" next to every heading of a wiki.
	return attrs.hidden ~= nil or (attrs.style or ""):lower():gsub("%s", ""):find("display:none", 1, true) ~= nil
		or (attrs.class or ""):find("mw-editsection", 1, true) ~= nil
end

-- Parts of a page, by tag or role. Sites with big menus usually mark them.
-- Small sites often keep something worth seeing in a side column, so that is
-- content. The boxes around the menus of a wiki are called portlets.
local PARTS = {main = "main", nav = "menu", footer = "menu", aside = "side",
	navigation = "menu", contentinfo = "menu", complementary = "side"}
local MANY_LINKS = 15    -- smaller menus stay where they are
local SOME_TEXT = 200    -- bytes; with less, the marks are probably wrong

-- Collects text and turns it into lines.
local function new_writer()
	local writer = {lines = {}, style = {b = 0, i = 0, mono = 0}, pre = 0, quote = 0}
	local lines, style = writer.lines, writer.style
	local spans, column, after_space, visible = {}, 0, true, false
	local pictures = {}  -- link lines that follow the current line

	local function kind()
		return writer.pre > 0 and "pre" or writer.heading or writer.bullet == true and "list"
			or not writer.bullet and writer.quote > 0 and "quote" or "text"
	end

	-- Ends the line. Empty ones only count if keep is set.
	function writer.finish(keep)
		local t = kind()
		if visible then
			local out, whole = {}, {}
			for _, span in ipairs(spans) do
				local link, s = span.link or {}, table.concat(span.parts)
				if #out == 0 and t ~= "pre" then
					s = s:match("^%s*(.*)$")  -- "&nbsp;" is how old pages indent
				end
				if not s:find("%S") then
					link = {}  -- nothing to click on
				end
				if #out > 0 or s ~= "" then
					out[#out + 1] = {s = s, b = span.b, i = span.i, mono = span.mono, url = link.url, icon = link.icon,
						made_up = link.made_up}
				end
			end
			for i = #out, 1, -1 do
				out[i].s = trim_end(out[i].s)
				if out[i].s ~= "" then
					break
				end
				out[i] = nil
			end
			local is_link = #out == 1 and out[1].url and t ~= "pre"
			if t == "text" and writer.bullet and not is_link then
				-- The number of an item. Links are things, which have numbers of their own.
				local first = out[1]
				if first.url or first.b or first.i or first.mono then
					table.insert(out, 1, {s = writer.bullet})
				else
					first.s = writer.bullet .. first.s
				end
			end
			local plain = true
			for i, span in ipairs(out) do
				whole[i] = span.s
				plain = plain and not (span.b or span.i or span.mono or span.url)
			end
			if is_link then
				lines[#lines + 1] = {t = "link", s = out[1].s, url = out[1].url, icon = out[1].icon, made_up = out[1].made_up}
			else
				lines[#lines + 1] = {t = t, s = table.concat(whole), spans = not plain and out or nil}
			end
			writer.bullet = false
		elseif keep then
			lines[#lines + 1] = {t = t, s = ""}
		end
		for _, line in ipairs(pictures) do
			lines[#lines + 1] = line
		end
		pictures = {}
		spans, column, after_space, visible = {}, 0, true, false
	end

	-- link is what the text leads to: nil or {url, icon}.
	local function add(text, link)
		if text == "" then
			return
		end
		local b, i, mono = style.b > 0 or nil, style.i > 0 or nil, style.mono > 0 or nil
		local last = spans[#spans]
		if last and link and last.link == link then
			-- A link is one piece, so it only has the styles of all its parts.
			last.b, last.i, last.mono = last.b and b, last.i and i, last.mono and mono
		elseif not last or last.link ~= link or last.b ~= b or last.i ~= i or last.mono ~= mono then
			last = {parts = {}, b = b, i = i, mono = mono, link = link}
			spans[#spans + 1] = last
		end
		last.parts[#last.parts + 1] = text
		if text:find("%S") then
			visible = true
			if link then
				link.named = true
				link.length = (link.length or 0) + #text
			end
		end
	end

	local function add_preformatted(text)
		text = entities(text):gsub("\r\n?", "\n")
		if writer.pre_started then
			text = text:gsub("^\n", "")
			writer.pre_started = false
		end
		local first = true
		for line in (text .. "\n"):gmatch("([^\n]*)\n") do
			if not first then
				writer.finish(true)
				if #lines > MAX_LINES then
					return
				end
			end
			first = false
			line, column = expand_tabs(line, column)
			add(clean(line), writer.link)
		end
	end

	function writer.text(text)
		if writer.pre > 0 then
			return add_preformatted(text)
		end
		text = text:gsub("%s+", " ")
		local link = writer.link
		if link and link.broken and text ~= " " and text ~= "" then
			link.broken = nil
			if (link.length or 0) < SHORT_LINK then
				text = " " .. text
			else
				link.length = 0
				writer.finish()
			end
			text = text:gsub("^ +", " ")
		end
		if after_space then
			text = text:gsub("^ ", "")
		end
		if text ~= "" then
			after_space = text:sub(-1) == " "
			add(clean((entities(text):gsub("%s", " "))), writer.link)
		end
	end

	-- Adds a picture on a line of its own: after the current one, or before it
	-- if that has no text yet and the picture is not part of a link.
	function writer.picture(name, target, made_up)
		local list = (visible or writer.link) and pictures or lines
		list[#list + 1] = {t = "link", s = name, url = target, icon = "image", made_up = made_up}
	end

	-- Ends the line inside a link. Short links stay in one piece.
	function writer.break_link()
		writer.link.broken = true
	end

	-- Adds a name that is not part of the text, such as that of a picture.
	function writer.name(text, link)
		local around = writer.link == link and link or nil
		if not after_space then
			add(" ", around)
		end
		add(text, link)
		add(" ", around)
		after_space = true
	end

	return writer
end

-- Is the picture or frame known to be at most this many pixels wide or high?
local function is_within(attrs, pixels)
	local function within(size)
		local number, unit = (size or ""):match("^%s*(%d+)%s*(%%?)")
		return number and unit == "" and tonumber(number) <= pixels
	end
	return within(attrs.width) or within(attrs.height)
end

local function whole_number(s)
	return tonumber((s or ""):match("^%s*(%-?%d%d?%d?%d?%d?%d?)%s*$"))
end

local DOT, BUTTON = 2, 40

local function host_of(address)
	return address:match("^%a[%w+.-]*://([^/?]*)") or address
end

-- The same site with and without "www.".
local function plain_host(address)
	return (host_of(address):lower():gsub("^www%.", ""))
end

-- Luanti does not tell us where a redirect led, but many pages name their own
-- address. It is not used if it says less than the one that was asked for:
-- some sites name their front page everywhere, or leave out the search words.
local function is_better(canonical, address)
	local function says_less(pattern)
		return address:find(pattern) and not canonical:find(pattern)
	end
	return canonical:find("^https?:") and plain_host(canonical) == plain_host(address)
		and not says_less("^%a+://[^/?]+/[^?]") and not says_less("%?.")
end

-- HTML -> {title, lines, canonical (the address the page gives itself), refresh = {url, delay},
-- guess = {folder, file}}. source must be UTF-8. final tells whether address is where the page
-- really came from, after redirects. If not, the page may be in a folder of that name. guess then
-- has the address of something on the page, if it is one and if it is not.
function html.parse(source, address, final)
	local lower = source:lower()
	local writer = new_writer()
	local page = {lines = {}}
	local pos = 1
	local hidden, depth          -- the hidden element we are in
	local never_closed = {}      -- names whose end tag does not come any more
	local folder = not final and url.folder_guess(address)
	local base = folder or address
	local guessing = folder and folder ~= address:gsub("[?#].*", "")
	local has_base = false       -- whether the page names its base itself
	local has_canonical = false
	local here = url.join(address, "")
	local own_path = address:gsub("[?#].*", "")
	local form                   -- the form we are in
	local known = {}             -- href -> address, because resolving is slow
	local icons, names = {}, {}  -- of addresses, for the same reason
	local joined = 0             -- bytes
	local shown = {}             -- addresses of pictures that have a place of their own
	local lists = {}             -- the lists we are in: the last number, or false without numbers

	-- The address that something on the page leads to.
	local function join(ref, from)
		-- The guessed folder only matters for names of files.
		from = from or not has_base and ref:find("^%s*%?") and address or base
		joined = joined + #from + #ref
		local target = joined <= MAX_ADDRESSES and url.join(from, ref) or nil
		if guessing and target and from == folder and not page.guess and not ref:find("?", 1, true) then
			local other = url.join(address, ref)
			page.guess = other and other ~= target and target ~= folder and {folder = target, file = other} or nil
		end
		return target
	end

	local function icon_of(target)
		icons[target] = icons[target] or icon_for(target)
		return icons[target]
	end

	local function name_of(target)
		names[target] = names[target] or file_name(target)
		return names[target]
	end

	local function resolve(ref)
		if not ref then
			return nil
		end
		if known[ref] == nil then
			local target = join(entities(ref, true))
			known[ref] = target ~= here and target ~= folder and target ~= page.canonical and target or false
		end
		return known[ref] or nil
	end

	local function set_base(target)
		if target and not url.is_foreign(target) then
			base, known = target, {}
			guessing, page.guess = false, nil
		end
	end

	-- The same for things that are part of the page, such as pictures.
	local function resolve_part(ref)
		local target = resolve(ref)
		return target and not url.is_foreign(target) and target or nil
	end

	local function end_link()
		local link = writer.link
		if link and not link.named and link.picture then
			link.made_up = true
			writer.name(("%s (picture: %s)"):format(name_of(link.url), link.picture), link)
		end
		writer.link = nil
		if link and link.broken then
			writer.finish()
		end
	end

	local function named_link(target, name, icon)
		local link = {url = target, icon = icon or icon_of(target), made_up = name == "" or nil}
		writer.name(name ~= "" and name or name_of(target), link)
	end

	local function picture(attrs)
		local target = resolve_part(attrs.src)
		local alt = tidy(attrs.alt or "")
		if not alt:find("[%w\128-\255]") then
			alt = ""  -- such as "." or "*"
		end
		if is_within(attrs, DOT) then
			return
		elseif writer.link then
			if alt ~= "" then
				writer.name(alt, writer.link)
			elseif target then
				writer.link.picture = writer.link.picture or name_of(target)
			end
			-- The picture itself gets a place of its own, if it is more than a
			-- button or a small version of the picture that the link leads to.
			if target and writer.link.icon ~= "image" and not shown[target] and not is_within(attrs, BUTTON) then
				shown[target] = true
				writer.picture("Picture: " .. (alt ~= "" and alt or name_of(target)), target, alt == "" or nil)
			end
		elseif target and not shown[target] then
			shown[target] = true
			if alt ~= "" then
				named_link(target, alt, "image")
			else
				-- A file name must not end up in the middle of a sentence.
				writer.picture(name_of(target), target, true)
			end
		end
	end

	-- Frames and parts of image maps get lines of their own.
	local function separate_link(target, name)
		if target then
			end_link()
			writer.finish()
			named_link(target, tidy(name or ""))
			writer.finish()
		end
	end

	local function end_form()
		if form and form.simple and form.line then
			local line, host = form.line, host_of(form.url)
			line.t, line.s, line.url, line.icon = "link", "Search " .. host, form.url, "search"
			line.ask = {field = form.field, hidden = form.hidden, prompt = form.prompt or line.s}
		end
		form = nil
	end

	local function begin_form(attrs)
		end_form()
		local method = (attrs.method or ""):lower():gsub("%s", "")
		local action = tidy(attrs.action or "", true)
		local target = action ~= "" and join(action) or action == "" and own_path
		form = {url = target, hidden = {},
			simple = (method == "" or method == "get") and target and target:find("^https?://") ~= nil}
	end

	local function form_field(attrs)
		local kind, name = (attrs.type or "text"):lower(), entities(attrs.name or "", true)
		if not form or name == "" or attrs.disabled then
			return
		end
		local value = entities(attrs.value or "", true)
		if kind == "hidden" then
			form.hidden[#form.hidden + 1] = {name, value}
		elseif kind == "checkbox" or kind == "radio" then
			if attrs.checked then
				form.hidden[#form.hidden + 1] = {name, attrs.value and value or "on"}
			end
		elseif kind == "text" or kind == "search" then
			form.simple = form.simple and not form.line
			if form.simple then
				writer.finish()
				-- Keeps the place until the whole form is known.
				form.line = {}
				writer.lines[#writer.lines + 1] = form.line
				form.field = name
				local prompt = tidy(attrs.placeholder or "")
				form.prompt = prompt ~= "" and prompt or nil
			end
		elseif kind ~= "submit" and kind ~= "button" and kind ~= "image" and kind ~= "reset" then
			form.simple = false
		end
	end

	local function meta(attrs)
		if page.refresh or (attrs["http-equiv"] or ""):lower() ~= "refresh" then
			return
		end
		local content = entities(attrs.content or "", true)
		local delay = tonumber(content:match("^%s*([%d.]+)"))
		-- In steps, because one pattern for all of it gets slow on long runs of spaces.
		local rest = content:gsub("^%s*[%d.]+", ""):gsub("^[;,%s]+", "")
		local target = rest:match("^[uU][rR][lL]%s*=%s*(.*)$")
		target = target and join((target:gsub("[\"']", "")))
		if delay and target then
			page.refresh = {url = target, delay = delay}
		end
	end

	-- Which part of the page each line is in: {first line, "main", "menu" or nil}
	local parts = {}
	local open_parts = {}  -- {name of the tag, part, depth}
	local has_main = false

	local function enter_part(name, attrs)
		for _, part in ipairs(open_parts) do
			if part[1] == name then
				part[3] = part[3] + 1
			end
		end
		local kind = (attrs.class or ""):find("mw-portlet", 1, true) and "menu"
			or PARTS[(attrs.role or ""):lower()] or PARTS[name]
		local around = open_parts[#open_parts]
		if kind == "side" and around and around[2] == "menu" then
			kind = nil
		end
		if kind and #open_parts < 20 then
			has_main = has_main or kind == "main"
			writer.finish()
			open_parts[#open_parts + 1] = {name, kind, 1}
			parts[#parts + 1] = {#writer.lines + 1, kind}
		end
	end

	local function leave_part(name)
		for i = #open_parts, 1, -1 do
			local part = open_parts[i]
			if part[1] == name then
				part[3] = part[3] - 1
				if part[3] == 0 then
					writer.finish()
					for j = #open_parts, i, -1 do
						open_parts[j] = nil
					end
					parts[#parts + 1] = {#writer.lines + 1, open_parts[i - 1] and open_parts[i - 1][2]}
				end
			end
		end
	end

	local function open_tag(name, attrs)
		if BLOCK[name] then
			writer.finish()
		end
		if not VOID[name] then
			enter_part(name, attrs)
		end
		if STYLE[name] then
			writer.style[STYLE[name]] = writer.style[STYLE[name]] + 1
		elseif name == "a" then
			end_link()
			local target = resolve(attrs.href)
			writer.link = target and {url = target, icon = icon_of(target)}
		elseif name == "img" then
			picture(attrs)
		elseif name == "frame" or name == "iframe" then
			if not is_within(attrs, DOT) then
				separate_link(resolve_part(attrs.src), attrs.title or attrs.name)
			end
		elseif name == "area" then
			separate_link(resolve(attrs.href), attrs.alt or attrs.title)
		elseif name == "form" then
			begin_form(attrs)
		elseif name == "input" then
			form_field(attrs)
		elseif name == "meta" then
			meta(attrs)
		elseif name == "base" then
			if attrs.href and not has_base then
				has_base = true
				set_base(join(entities(attrs.href, true), address))
			end
		elseif name == "link" then
			if not final and not has_canonical and (attrs.rel or ""):lower() == "canonical" and attrs.href then
				has_canonical = true
				local target = join(entities(attrs.href, true), address)
				if target and here and is_better(target, here) then
					page.canonical = target
					if not has_base then
						set_base(target)
					end
				end
			end
		elseif name == "br" then
			if writer.link and writer.pre == 0 then
				writer.break_link()
			else
				writer.finish(writer.pre > 0)
			end
		elseif name:find("^h[1-6]$") then
			writer.heading = "h" .. math.min(3, tonumber(name:sub(2)))
		elseif LISTS[name] then
			lists[#lists + 1] = name == "ol" and (whole_number(attrs.start) or 1) - 1
		elseif name == "li" then
			writer.bullet = true
			if lists[#lists] then
				lists[#lists] = whole_number(attrs.value) or lists[#lists] + 1
				writer.bullet = lists[#lists] .. ". "
			end
		elseif name == "blockquote" then
			writer.quote = writer.quote + 1
		elseif name == "pre" or name == "xmp" or name == "listing" then
			writer.pre, writer.pre_started = writer.pre + 1, true
		end
	end

	local function close_tag(name)
		if BLOCK[name] then
			writer.finish()
		end
		leave_part(name)
		if name == "a" then
			end_link()
		elseif name == "form" then
			end_form()
		elseif STYLE[name] then
			writer.style[STYLE[name]] = math.max(0, writer.style[STYLE[name]] - 1)
		elseif name:find("^h[1-6]$") then
			writer.heading = nil
		elseif name == "li" or LISTS[name] then
			writer.bullet = false
			if name ~= "li" then
				lists[#lists] = nil
			end
		elseif name == "blockquote" then
			writer.quote = math.max(0, writer.quote - 1)
		elseif name == "pre" or name == "xmp" or name == "listing" then
			writer.pre = math.max(0, writer.pre - 1)
		end
	end

	-- Skips an element whose content is not text. Returns false if the rest
	-- of the page belongs to it.
	local function drop(name)
		local stop = not never_closed[name] and lower:find("</" .. name, pos, true)
		if not stop then
			never_closed[name] = true
			return not SWALLOWS[name]
		end
		if name == "title" and not page.title then
			local title = tidy(source:sub(pos, stop - 1))
			page.title = title ~= "" and title or nil
		end
		pos = (source:find(">", stop, true) or #source) + 1
		return true
	end

	while #writer.lines <= MAX_LINES do
		local tag = source:find("<", pos, true)
		if not hidden and tag ~= pos then
			writer.text(source:sub(pos, (tag or 0) - 1))
		end
		if not tag then
			break
		end
		local closing, name = lower:match("^<(/?)(%a[%w:-]*)", tag)
		if name then
			local attrs
			attrs, pos = read_attributes(source, tag + 1 + #closing + #name)
			if not attrs then
				break
			end
			local was_hidden = hidden
			local ends = ENDS[hidden]
			if ends and (ends.within[name] or name == hidden and closing ~= "" or ends.by[name]) then
				-- depth counts the lists or tables inside of it, whose items are not its neighbours.
				if ends.within[name] then
					depth = depth + (closing == "" and 1 or -1)
				elseif depth == 1 and (closing == "" or name == hidden or hidden == "p") then
					depth = 0
				end
			elseif name == hidden then
				depth = depth + (closing == "" and 1 or -1)
			end
			hidden = hidden and depth > 0 and hidden or nil
			if not hidden and closing == "" and not VOID[name] and name ~= "body" and name ~= "html" and is_hidden(attrs) then
				if BLOCK[name] then
					writer.finish()
				end
				hidden, depth = name, 1
			end
			if VOID[name] and is_hidden(attrs) then
				name = "hidden"  -- no such element, so nothing happens
			end
			if closing == "" and DROPPED[name] then
				if form and (name == "textarea" or name == "select") then
					form.simple = false
				end
				hidden = name ~= hidden and hidden or nil
				if not drop(name) then
					break
				end
			elseif not hidden and not (name == was_hidden and closing ~= "") then
				(closing == "" and open_tag or close_tag)(name, attrs)
			end
		elseif lower:find("^<[!?/]", tag) then
			local stop
			if lower:sub(tag, tag + 3) == "<!--" then
				stop = source:find("-->", tag + 2, true)
				pos = stop and stop + 3
			else
				stop = source:find(">", tag, true)
				pos = stop and stop + 1
			end
			if not stop then
				break
			end
		else
			if not hidden then
				writer.text("<")
			end
			pos = tag + 1
		end
	end
	end_link()
	writer.finish()
	end_form()

	-- Big menus go behind the content, where page.menu_line points at them.
	local content, menu, links, size = {}, {}, 0, 0
	local next_part, kind = 1, nil
	for i, line in ipairs(writer.lines) do
		while parts[next_part] and parts[next_part][1] <= i do
			kind = parts[next_part][2]
			next_part = next_part + 1
		end
		if line.t then  -- not the place of a form that turned out too complicated
			if kind == "menu" or has_main and not kind then
				menu[#menu + 1] = line
				links = links + (line.t == "link" and 1 or 0)
				for _, span in ipairs(line.spans or {}) do
					links = links + (span.url and 1 or 0)
				end
			else
				content[#content + 1] = line
				size = size + #line.s
			end
		end
	end
	local lines = writer.lines
	if links >= MANY_LINKS and size >= SOME_TEXT then
		page.menu_line = #content + 1
		content[#content + 1] = {t = "h2", s = "Menus of this site"}
		for _, line in ipairs(menu) do
			content[#content + 1] = line
		end
		lines = content
	end
	for _, line in ipairs(lines) do
		if #page.lines == MAX_LINES then
			page.lines[#page.lines + 1] = {t = "text", s = TOO_LONG}
			break
		elseif line.t then
			page.lines[#page.lines + 1] = line
		end
	end
	if page.menu_line and page.menu_line > #page.lines then
		page.menu_line = nil
	end
	return page
end

smolrunner = rawget(_G, "smolrunner") or {}
smolrunner.html = html
return html
