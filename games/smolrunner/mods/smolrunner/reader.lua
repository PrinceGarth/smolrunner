-- All windows: page text, pictures, questions, errors, and the panel that
-- opens with the inventory key.
local home = smolrunner.home
local esc = core.formspec_escape

local reader = {}
smolrunner.reader = reader

local FORM = "smolrunner:form"
local LINES_PER_PAGE = 250
local MAX_PICTURE_W, MAX_PICTURE_H = 20, 11

local forms = {}  -- player name -> what the open window shows

core.register_on_leaveplayer(function(player)
	forms[player:get_player_name()] = nil
end)

local function show(name, form, spec)
	forms[name] = form
	core.show_formspec(name, FORM, "formspec_version[6]" .. spec)
end

function reader.close(name)
	forms[name] = nil
	core.close_formspec(name, FORM)
end

local NBSP = "\194\160"

-- Text for a hypertext element. Runs of spaces are kept, for ASCII art.
local function markup(s)
	s = s:gsub("[\\<>]", "\\%0")
	s = s:gsub("^ +", function(m) return NBSP:rep(#m) end)
	return (s:gsub("  +", function(m) return NBSP:rep(#m) end))
end

local HEADINGS = {h1 = 1.6, h2 = 1.3, h3 = 1.12}
local STYLES = {
	text = "%s",
	list = "  • %s",
	quote = "<style color=#a9c7a0><i>  | %s</i></style>",
}

-- The engine puts a gap after every paragraph, which tears ASCII art apart.
-- So monospaced lines share one paragraph: each is padded with hard spaces to
-- more than half the width of the window, which makes the next one wrap.
local COLUMNS, PADDED = 94, 60

-- The pieces of a line with several links. change is applied to their text.
local function spans_markup(line, number, change)
	local out = {}
	for i, span in ipairs(line.spans) do
		local text = change(span.s)
		for _, style in ipairs({"mono", "i", "b"}) do
			if span[style] then
				text = ("<%s>%s</%s>"):format(style, text, style)
			end
		end
		if span.url then
			text = ("<action name=l%d_%d>%s</action>"):format(number, i, text)
		end
		out[i] = text
	end
	return table.concat(out)
end

local function mono(line, number)
	local length = select(2, line.s:gsub("[^\128-\191]", ""))
	local fits = length <= COLUMNS - 4
	local function change(s)
		s = markup(s)
		return fits and s:gsub(" ", NBSP) or s
	end
	local padding = fits and NBSP:rep(PADDED - length) or ""
	local text
	if line.t == "link" then
		-- The padding has to be inside the link, or it would wrap on its own.
		text = ("<action name=l%d>%s%s</action>"):format(number, change(line.s), padding)
	else
		text = (line.spans and spans_markup(line, number, change) or change(line.s)) .. padding
	end
	return "<mono>" .. text .. "</mono>", fits
end

-- One line of a page. Menus are monospaced throughout; following is the line
-- after this one, which may have to share its paragraph.
function reader.line_markup(line, number, size, menu, following)
	if line.t == "pre" or menu then
		local text, fits = mono(line, number)
		local joined = fits and following and (following.t == "pre" or menu)
		return text .. (joined and " " or "\n")
	elseif line.t == "link" then
		return ("<action name=l%d>%s</action>\n"):format(number, markup(line.s))
	end
	local text = line.spans and spans_markup(line, number, core.hypertext_escape) or markup(line.s)
	if HEADINGS[line.t] then
		return ("<style size=%d color=#ffd878><b>%s</b></style>\n"):format(size * HEADINGS[line.t], text)
	end
	return STYLES[line.t]:format(text) .. "\n"
end

-- The link that was clicked: "action:l3" is line 3, "action:l3_2" its span 2.
function reader.picked(page, action)
	local line, span = (action or ""):match("^action:l(%d+)_?(%d*)$")
	local link = page.lines[tonumber(line)]
	if link and span ~= "" then
		link = link.spans and link.spans[tonumber(span)]
	end
	return link and link.url and link or nil
end

-- A button for pages that Luanti cannot show well, or at all.
local function browser_button(url, place)
	return (url or ""):find("^https?://%S+$")
		and ("button_url[%s;web;Open in web browser;%s]"):format(place, esc(url)) or ""
end

-- Font size at which COLUMNS characters fill the text area.
local function font_size(name)
	local info = core.get_player_window_information(name)
	if not info then
		return 16
	end
	local unit = 0.9 * math.min(info.size.y / 13.5, info.size.x / 21, info.size.y / info.max_formspec_size.y)
	return math.max(8, math.floor(unit / 3 / info.real_gui_scaling))
end

function reader.page(name, page, number)
	local pages = math.max(1, math.ceil(#page.lines / LINES_PER_PAGE))
	number = math.max(1, math.min(number or 1, pages))
	local size = font_size(name)
	local out = {("<global size=%d color=#e4e8f2 background=#0b1226 margin=12>"):format(size),
		"<tag name=action color=#8fc7ff hovercolor=#ffffff>"}
	for i = (number - 1) * LINES_PER_PAGE + 1, math.min(#page.lines, number * LINES_PER_PAGE) do
		out[#out + 1] = reader.line_markup(page.lines[i], i, size, page.format == "menu", page.lines[i + 1])
	end
	local spec = {
		"size[21,13.5]",
		("label[0.4,0.5;%s]"):format(esc(page.title)),
		("style_type[label;textcolor=#8c9ab8]label[0.4,0.95;%s]"):format(esc(page.url)),
		("hypertext[0.3,1.3;20.4,11;body;%s]"):format(esc(table.concat(out))),
		browser_button(page.url, "14,12.5;4,0.8"),
		"button_exit[18.2,12.5;2.5,0.8;quit;Close]",
	}
	if pages > 1 then
		spec[#spec + 1] = ("button[0.3,12.5;2.5,0.8;prev;Previous]label[3.1,12.9;Page %d of %d]button[6,12.5;2.5,0.8;next;Next]")
			:format(number, pages)
	end
	show(name, {page = page, number = number}, table.concat(spec))
end

function reader.page_at_line(name, page, line)
	reader.page(name, page, math.ceil((line or 1) / LINES_PER_PAGE))
end

function reader.image(name, page, texture)
	local scale = math.min(MAX_PICTURE_W / page.w, MAX_PICTURE_H / page.h)
	local w, h = page.w * scale, page.h * scale
	local width = math.max(w + 1, 8)
	local place = ("%f,1;%f,%f"):format((width - w) / 2, w, h)
	-- A moving picture has its frames below each other in the texture.
	local picture = page.frames and ("animated_image[%s;picture;%s;%d;%d]"):format(place, esc(texture), page.frames, page.frame_time)
		or ("image[%s;%s]"):format(place, esc(texture))
	show(name, {}, ("size[%f,%f]label[0.5,0.5;%s]%sbutton_exit[%f,%f;2.5,0.8;quit;Close]")
		:format(width, h + 2.2, esc(page.title), picture, width - 3, h + 1.2))
end

function reader.input(name, page)
	local field = page.secret and "box[0.5,1.4;11,0.9;#26345a]pwdfield[0.5,1.4;11,0.9;answer;%s]" or "box[0.5,1.4;11,0.9;#26345a]field[0.5,1.4;11,0.9;answer;%s;]"
	show(name, {input = page}, "size[12,3.8]set_focus[answer]" .. field:format(esc(page.prompt))
		.. "button_exit[0.5,2.6;3,0.8;send;Send]button_exit[8.5,2.6;3,0.8;quit;Cancel]")
end

function reader.address(name, current)
	show(name, {address = true}, ("size[14,3.8]set_focus[address]box[0.5,1.4;13,0.9;#26345a]field[0.5,1.4;13,0.9;address;Web, Gopher, Gemini or Nex address;%s]")
		:format(esc(current or ""))
		.. "button_exit[0.5,2.6;3,0.8;go;Go]button_exit[10.5,2.6;3,0.8;quit;Cancel]")
end

function reader.external(name, page)
	local web = page.url:find("^https?://%S+$")
	local address, hint = page.url, web and "This cannot be shown here. You can open it in your web browser."
		or "This kind of link cannot be shown here. Copy its address to open it in another program."
	if page.picture then
		hint = "Pictures can only be shown in the game with the smolrunner helper, a small program that is installed "
			.. "separately. You can open this one in your web browser."
	end
	local mail = address:match("^mailto:([^?]+)")
	if mail then
		-- Without a subject and the like, because that is what mail programs take.
		address = mail:gsub("%%(%x%x)", function(digits)
			local code = tonumber(digits, 16)
			return code > 32 and code < 127 and string.char(code) or nil
		end)
		hint = "This is an email address. Copy it to write to it in your mail program."
	end
	show(name, {}, "size[14,5.2]"
		.. ("label[0.5,0.6;%s]"):format(esc(page.title))
		.. ("textarea[0.5,1;13,1.2;;;%s]"):format(hint)
		.. ("box[0.5,2.7;13,0.9;#26345a]field[0.5,2.7;13,0.9;copy;Address;%s]"):format(esc(address))
		.. (web and ("button_url[0.5,4;4.5,0.8;web;Open in web browser;%s]"):format(esc(page.url)) or "")
		.. "button_exit[10.5,4;3,0.8;quit;Close]")
end

function reader.error(name, page, retry)
	show(name, {failed = page, retry = retry}, "size[14,5.4]label[0.5,0.6;Could not open this address]"
		.. ("textarea[0.5,1.1;13,2.9;;;%s]"):format(esc((page.url or "") .. "\n\n" .. (page.message or "Unknown error")))
		.. (page.code == "cert" and "button_exit[0.5,4.2;6,0.8;trust;Trust the new certificate]"
			or "button_exit[0.5,4.2;3,0.8;again;Try again]")
		.. browser_button(page.url, "4,4.2;4.5,0.8") .. "button_exit[10.5,4.2;3,0.8;quit;Close]")
end

-- The panel behind the inventory key.
function reader.update_panel(player)
	local name = player:get_player_name()
	local state = smolrunner.nav.state(player)
	local here = state.history[state.index]
	local marks, marked = {}, false
	for i, mark in ipairs(home.bookmarks(name)) do
		marks[i] = esc(mark.title .. "  " .. mark.url)
		marked = marked or (here and mark.url == here.url)
	end
	local past = {}
	for i, entry in ipairs(state.history) do
		local part = entry.part > 1 and (" (part %d)"):format(entry.part) or ""
		past[i] = esc(entry.title .. part .. "  " .. entry.url)
	end
	player:set_inventory_formspec(table.concat({
		("formspec_version[6]size[18,%f]"):format(smolrunner.fetcher.has_helper and 12.2 or 11.5),
		("box[0.5,0.9;13,0.9;#26345a]field[0.5,0.9;13,0.9;address;Address;%s]"):format(esc(here and here.url or "")),
		"button_exit[13.8,0.9;1.8,0.9;go;Go]button_exit[15.7,0.9;1.8,0.9;reload;Reload]",
		"button_exit[0.5,2.2;2.6,0.8;back;Back]button_exit[3.3,2.2;2.6,0.8;forward;Forward]",
		"button_exit[6.1,2.2;2.6,0.8;up;Up]button_exit[8.9,2.2;2.6,0.8;home;Home]",
		"button[11.7,2.2;2.6,0.8;read;Read]",
		("button[14.5,2.2;3,0.8;bookmark;%s]"):format(marked and "Unbookmark" or "Bookmark"),
		"label[0.5,3.6;Bookmarks (double-click to open)]",
		("textlist[0.5,3.9;8.3,7.1;marks;%s;0]"):format(table.concat(marks, ",")),
		"label[9.2,3.6;History (double-click to open)]button[15.5,3.2;2,0.6;clear;Clear]",
		("textlist[9.2,3.9;8.3,7.1;history;%s;%d]"):format(table.concat(past, ","), state.index),
		smolrunner.fetcher.has_helper and ("checkbox[0.5,11.6;pictures;Show this site's pictures without a click;%s]")
			:format(tostring(smolrunner.nav.loads_pictures(player))) or "",
	}))
end

local function panel_fields(player, fields)
	local nav, name = smolrunner.nav, player:get_player_name()
	local function picked(field)
		local event = core.explode_textlist_event(fields[field] or "")
		return event.type == "DCL" and event.index
	end
	local mark, past = picked("marks"), picked("history")
	if mark and home.bookmarks(name)[mark] then
		core.close_formspec(name, "")
		nav.open(player, home.bookmarks(name)[mark].url)
	elseif past then
		core.close_formspec(name, "")
		nav.go_to_history(player, past)
	elseif fields.go or fields.key_enter_field == "address" then
		nav.open(player, fields.address or "")
	elseif fields.clear then
		nav.clear_history(player)
	elseif fields.pictures then
		nav.set_loads_pictures(player, fields.pictures == "true")
	else
		for _, action in ipairs({"back", "forward", "up", "home", "reload", "read", "bookmark"}) do
			if fields[action] then
				return nav[action](player)
			end
		end
	end
end

core.register_on_player_receive_fields(function(player, formname, fields)
	if formname == "" then
		panel_fields(player, fields)
		return true
	elseif formname ~= FORM then
		return
	end
	local nav, name = smolrunner.nav, player:get_player_name()
	local form = forms[name]
	if not form then
		return true
	end
	local link = form.page and reader.picked(form.page, fields.body)
	if link then
		reader.close(name)
		nav.follow(player, link, link.s)
	elseif fields.prev or fields.next then
		reader.page(name, form.page, form.number + (fields.next and 1 or -1))
	elseif form.input and (fields.send or fields.key_enter_field == "answer") then
		forms[name] = nil
		local url, ask, answer = form.input.url, form.input.ask, fields.answer or ""
		if ask then
			local values = {}
			for i, value in ipairs(ask.hidden) do
				values[i] = value
			end
			values[#values + 1] = {ask.field, answer}
			nav.open(player, smolrunner.url.with_query(url, values), {search = true})
		else
			nav.open(player, url, {query = answer})
		end
	elseif form.address and (fields.go or fields.key_enter_field == "address") then
		forms[name] = nil
		nav.open(player, fields.address or "")
	elseif form.failed and (fields.again or fields.trust) then
		forms[name] = nil
		form.retry(fields.trust and form.failed.fingerprint or nil)
	elseif fields.quit then
		forms[name] = nil
	end
	return true
end)
