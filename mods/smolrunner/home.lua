-- The built-in places: the start page and the player's bookmarks.
local storage = core.get_mod_storage()
local home = {URL = "about:home", BOOKMARKS = "about:bookmarks"}

local STARTERS = {
	{"The small web"},
	{"Wiby: search the small web", "https://wiby.me/", "web"},
	{"Surprise me: a random small site", "https://wiby.me/surprise/", "web"},
	{"Gopherspace"},
	{"Floodgap: the heart of Gopherspace", "gopher://gopher.floodgap.com/", "menu"},
	{"Veronica-2: search Gopherspace", "gopher://gopher.floodgap.com/7/v2/vs", "search"},
	{"SDF Public Access Unix", "gopher://sdf.org/", "menu"},
	{"Gopherpedia: Wikipedia over Gopher", "gopher://gopherpedia.com/", "menu"},
	{"Magical Fish: news and games", "gopher://magical.fish/", "menu"},
	{"Hacker News over Gopher", "gopher://hngopher.com/", "menu"},
	{"Quux: historic Gopher archive", "gopher://gopher.quux.org/", "menu"},
	{"Bitreich", "gopher://bitreich.org/", "menu"},
	{"Nightfall City: home of the Nex protocol", "nex://nightfall.city/", "menu"},
	{"Geminispace"},
	{"Project Gemini", "gemini://geminiprotocol.net/", "capsule"},
	{"Kennedy: search Geminispace", "gemini://kennedy.gemi.dev/", "capsule"},
	{"Antenna: recent posts", "gemini://warmedal.se/~antenna/", "capsule"},
	{"Lagrange browser", "gemini://skyjake.fi/lagrange/", "capsule"},
}

-- Bookmarks are stored where the game runs. Players of a server should know
-- that; in singleplayer this is empty.
function home.bookmark_note()
	return core.is_singleplayer() and "" or "The host of this server can read your bookmarks."
end

function home.bookmarks(name)
	return core.deserialize(storage:get_string("bookmarks:" .. name), true) or {}
end

function home.is_bookmarked(name, url)
	for _, mark in ipairs(home.bookmarks(name)) do
		if mark.url == url then
			return true
		end
	end
	return false
end

-- Adds or removes; returns true if the address is bookmarked afterwards.
function home.toggle_bookmark(name, url, title)
	local marks, found = home.bookmarks(name), false
	for i = #marks, 1, -1 do
		if marks[i].url == url then
			table.remove(marks, i)
			found = true
		end
	end
	if not found then
		marks[#marks + 1] = {url = url, title = title}
	end
	storage:set_string("bookmarks:" .. name, core.serialize(marks))
	return not found
end

local function icon_for(url)
	if url:find("^gemini:") then
		return "capsule"
	elseif url:find("^https?:") then
		return "web"
	end
	return url:find("^gopher://[^/]*/7") and "search" or "menu"
end

function home.page()
	local lines = {
		{t = "h1", s = "Welcome to smolrunner"},
		{t = "text", s = "Every menu is a place, and every link is a thing standing in it."},
		{t = "text", s = ""},
		{t = "list", s = "Click a thing to open it. You can do this from far away."},
		{t = "list", s = "The small things in front of the entrance take you forward, up and home, "
			.. "open an address, and keep your bookmarks. The pillar in the middle takes you back."},
		{t = "list", s = "Every page you open is an island on your trail. Turn around and walk over the bridge "
			.. "to go back; a bridge straight ahead leads forward again."},
		{t = "list", s = "Walk into a terrace to step up onto it. No jumping needed. Press K to fly."},
		{t = "list", s = "Press I anywhere for the same controls, your history and your bookmarks."},
		{t = "list", s = "Press T to chat. Type an address with /go, or open thing number 5 with /open 5."},
		{t = "text", s = ""},
	}
	for _, entry in ipairs(STARTERS) do
		if entry[2] then
			lines[#lines + 1] = {t = "link", s = entry[1], url = entry[2], icon = entry[3]}
		else
			lines[#lines + 1] = {t = "h2", s = entry[1]}
		end
	end
	return {
		kind = "page", format = "home", url = home.URL, title = "smolrunner", lines = lines,
		sign = not smolrunner.fetcher.can_fetch and smolrunner.fetcher.NO_NETWORK
			or "Click things to open them, even from afar. Walk into a terrace to step up. Bridges lead back and forward. Press K to fly.",
	}
end

function home.bookmarks_page(name)
	local lines = {
		{t = "h1", s = "Your bookmarks"},
		{t = "text", s = "To add or remove one, visit the page and click Bookmark there."},
		{t = "text", s = ""},
	}
	local marks = home.bookmarks(name)
	for _, mark in ipairs(marks) do
		lines[#lines + 1] = {t = "link", s = mark.title, url = mark.url, icon = icon_for(mark.url)}
	end
	if #marks == 0 then
		lines[#lines + 1] = {t = "link", s = "Find something to bookmark", url = home.URL, icon = "home"}
	end
	local sign = (#marks == 0 and "No bookmarks yet. Visit a page and click Bookmark there. " or "") .. home.bookmark_note()
	return {
		kind = "page", format = "home", url = home.BOOKMARKS, title = "Your bookmarks", lines = lines,
		sign = sign ~= "" and sign or nil,
	}
end

-- The built-in page with this address, or nil.
function home.open(url, name)
	if url == home.URL then
		return home.page()
	elseif url == home.BOOKMARKS then
		return home.bookmarks_page(name)
	end
end

return home
