-- Makes pages of web addresses. The helper fetches them if there is one:
--   ask_helper(path, address, callback(answer))
-- Otherwise, or if it is not running, Luanti does, which tells us less: no content type, and no final
-- address after a redirect. The HTTP table must not leak to other mods.
local http, ask_helper = ...

local urls, html = smolrunner.url, smolrunner.html
local web = {}

local MAX_BYTES = 4 * 1024 * 1024
local MAX_REFRESHES = 5
local MAX_REFRESH_DELAY = 5  -- seconds; slower ones are meant to be read first
local TIMEOUT = 30

local function error_page(address, message)
	return {kind = "error", url = address, message = message}
end

local function name_of(address)
	return urls.last_part(address)
end

-- What files start with that cannot be shown as text.
local MAGIC = {"\137PNG", "\255\216\255", "GIF8", "%PDF", "PK\3\4", "\31\139", "RIFF", "OggS", "ID3", "fLaC",
	"Rar!", "7z\188\175", "BZh", "\2537zXZ"}

-- Tags that give a page away even if it starts with text.
local TAGS = {"html", "head", "title", "meta", "body", "center", "table", "font", "div", "p", "br", "hr", "h1", "h2", "a"}

-- Endings of files that cannot be shown without the helper. Luanti loads
-- whatever it fetches into memory, however large, so these are left alone.
local DOWNLOADS = {}
for name in ([[png jpg jpeg gif webp bmp ico tif tiff svg ogg oga mp3 wav flac opus mid midi m4a aac wma mp4 m4v mkv
	webm avi mov mpg mpeg ogv wmv flv zip gz tgz bz2 xz zst tar 7z rar iso img dmg exe msi apk deb rpm jar bin pdf
	epub mobi djvu doc docx xls xlsx ppt pptx odt ods odp swf torrent ttf otf woff woff2]]):gmatch("%S+") do
	DOWNLOADS[name] = true
end

local function is_download(address)
	local ending = address:gsub("#.*", ""):match("^%a+://[^/?]+/.*%.(%w+)$")
	return ending and not address:find("?", 1, true) and DOWNLOADS[ending:lower()]
end

-- Guesses what a server sent: "html", "text" or "other".
function web.sniff(data, address)
	for _, magic in ipairs(MAGIC) do
		if data:sub(1, #magic) == magic then
			return "other"
		end
	end
	local start = data:sub(1, 4096)
	local mark = start:sub(1, 2)
	if mark == "\255\254" or mark == "\254\255" then  -- UTF-16
		start = smolrunner.html.decode(start)
	end
	start = start:lower()
	if start:find("^\239?\187?\191?%s*<[!?%a]") then
		return "html"  -- even with a stray zero byte in it
	elseif start:find("%z") then
		return "other"
	elseif (address or ""):lower():find("%.txt$") then
		return "text"  -- may well be about HTML
	end
	for _, tag in ipairs(TAGS) do
		if start:find("<" .. tag .. "[%s>]") then
			return "html"
		end
	end
	return "text"
end

-- Reading a big page takes a while, so it happens in another thread. The
-- function runs without its surroundings; init.lua loads html.lua there.
local function read_lines(source, kind, address, final, decode, callback)
	core.handle_async(function(text, as, from, is_final, needs_decoding)
		-- An error in here would stop the game.
		local ok, result = pcall(function()
			if needs_decoding then
				text = smolrunner.html.decode(text)
			end
			if as == "html" then
				return smolrunner.html.parse(text, from, is_final)
			end
			return {lines = smolrunner.html.plain(text)}
		end)
		if not ok then
			core.log("error", "[smolrunner] Could not read " .. from .. ": " .. tostring(result))
			return {lines = {}, failed = true}
		end
		return result
	end, callback, source, kind, address, final, decode)
end

local function finish(page, result, empty_message)
	if result.failed then
		return error_page(page.url, "This page could not be read. That is a mistake in this game.")
	end
	for _, line in ipairs(result.lines) do
		if line.s:find("%S") then
			page.lines, page.menu_line = result.lines, result.menu_line
			page.title = result.title or page.title or name_of(page.url)
			page.up = page.up or urls.parent(page.url)
			return page
		end
	end
	return error_page(page.url, empty_message)
end

local NOTHING_READABLE = "There is no readable text on this page. It may need JavaScript."
local USE_BROWSER = " You can open it in your web browser."

-- Completes a page whose HTML is still in page.source. final tells whether
-- page.url is where it really came from, after redirects.
function web.render(page, final, callback)
	local source = page.source
	page.source, page.format = nil, "html"
	read_lines(source, "html", page.url, final, false, function(result)
		callback(finish(page, result, NOTHING_READABLE))
	end)
end

-- Without the helper, nothing keeps players away from the network that the
-- server is in.
local function may_fetch_directly()
	return core.is_singleplayer() or core.settings:get_bool("smolrunner_web_without_helper", false)
end

-- callback gets {url, data}, or a finished page.
local function fetch_directly(address, callback)
	-- The helper does this itself.
	address = urls.join("", address)
	if is_download(address) then
		return callback({kind = "external", url = address, title = name_of(address),
			picture = address:lower():find("%.png$") or address:lower():find("%.jpe?g$") or address:lower():find("%.gif$")})
	end
	http.fetch({url = address, timeout = TIMEOUT, quiet = true}, function(result)
		if result.timeout then
			callback(error_page(address, "The server took too long to answer."))
		elseif not result.succeeded then
			local page = error_page(address, "Connection failed: " .. (result.error or "the server could not be reached"))
			page.answered = (result.error or ""):find("certificate") ~= nil
			callback(page)
		elseif result.code >= 400 then
			local page = error_page(address, ("The server answered with error %d."):format(result.code))
			page.answered = true
			callback(page)
		elseif #result.data > MAX_BYTES then
			callback(error_page(address, "The page is larger than 4 MB."))
		else
			callback({url = address, data = result.data})
		end
	end)
end

-- callback gets {url, type, text} or {url, data}, or a finished page.
local function fetch(address, callback)
	if not ask_helper then
		return fetch_directly(address, callback)
	end
	ask_helper("/web?url=" .. core.urlencode(address), address, function(answer)
		if answer.unreachable and may_fetch_directly() then
			return fetch_directly(address, callback)
		end
		callback(answer)
	end)
end

-- Whether there is something at this address, without loading it.
local function exists(address, callback)
	http.fetch({url = address, method = "HEAD", timeout = 10, quiet = true}, function(result)
		callback(result.succeeded and result.code < 400)
	end)
end

-- Reads a page that Luanti fetched. Was "/photos" forwarded to the folder
-- "/photos/"? Usually, but some sites (all on Neocities) have files without an
-- ending. If it matters for a link, ask the server where that really leads.
local function read_fetched(answer, kind, callback)
	read_lines(answer.data, kind, answer.url, false, true, function(result)
		local guess = result.guess
		if not guess then
			return callback(result)
		end
		exists(guess.folder, function(is_folder)
			if is_folder then
				return callback(result)
			end
			exists(guess.file, function(is_file)
				if is_file then
					return read_lines(answer.data, kind, answer.url, true, true, callback)
				end
				callback(result)
			end)
		end)
	end)
end

local function open(address, refreshes, callback)
	fetch(address, function(answer)
		if answer.kind then
			return callback(answer)
		end
		local kind = answer.type == "text/html" and "html" or answer.type and "text" or web.sniff(answer.data, answer.url)
		if kind == "other" then
			return callback({kind = "external", url = answer.url, title = name_of(answer.url)})
		end
		local final = answer.text ~= nil
		local page = {kind = "page", format = kind, url = answer.url}
		local function show(result)
			local target = result.refresh and result.refresh.delay <= MAX_REFRESH_DELAY and result.refresh.url
			if not target or target == answer.url or target == address then
				page.url = result.canonical or page.url
				return callback(finish(page, result, kind == "html" and NOTHING_READABLE .. USE_BROWSER or "This page is empty."))
			elseif not target:find("^https?://") then
				page.lines = {{t = "link", s = target, url = target}}
				page.title = result.title or "This page has moved"
				return callback(page)
			elseif refreshes == MAX_REFRESHES then
				return callback(error_page(address, "The page forwards too many times."))
			end
			open(target, refreshes + 1, callback)
		end
		if final then
			return read_lines(answer.text, kind, answer.url, true, false, show)
		end
		read_fetched(answer, kind, show)
	end)
end

-- callback gets a page of kind page, image, external or error.
function web.open(address, callback)
	if not ask_helper and not may_fetch_directly() then
		return callback(error_page(address, "Web pages are turned off on this server. Its owner can run it with the "
			.. "smolrunner helper, or turn on the setting smolrunner_web_without_helper."))
	end
	open(address, 0, callback)
end

return web
