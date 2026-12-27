-- Gets pages, through the local helper program if there is one. The HTTP table
-- must not leak to other mods, so it is passed in and kept local to this file
-- and web.lua.
local http = ...
local base = core.settings:get("smolrunner_helper_url") or "http://127.0.0.1:7071"
local token = core.settings:get("smolrunner_token") or ""
local headers = {"X-Smolrunner-Token: " .. token}

local fetcher = {
	can_fetch = http ~= nil,
	has_helper = token ~= "",  -- the launcher sets it; otherwise the player, from smolrunner-helper --show-token
	NO_NETWORK = "This game may not use the network yet. In Luanti's settings, turn on \"Show advanced settings\", "
		.. "search for \"http\" and add smolrunner to \"HTTP mods\". Then start the game again. "
		.. "The setting is called secure.http_mods.",
}

local NEEDS_HELPER = "This address needs the smolrunner helper, a small program that is installed separately. "
	.. "Install it with: pipx install git+https://github.com/PrinceGarth/smolrunner  (or: uv tool install "
	.. "git+https://github.com/PrinceGarth/smolrunner). Start it with: smolrunner-helper  "
	.. "Then set smolrunner_token in Luanti's settings to the output of: smolrunner-helper --show-token  "
	.. "and start the game again. More at https://github.com/PrinceGarth/smolrunner"

local function error_page(url, message)
	return {kind = "error", url = url, message = message}
end

local function get(path, callback)
	http.fetch({url = base .. path, timeout = 30, extra_headers = headers, quiet = true}, callback)
end

-- callback gets the helper's answer, or a page of kind "error".
local function ask_helper(path, url, callback)
	get(path, function(res)
		local answer = res.succeeded and res.code == 200 and core.parse_json(res.data)
		if type(answer) == "table" then
			callback(answer)
		elseif res.timeout then
			callback(error_page(url, "The network helper did not answer in time."))
		elseif res.code == 403 then
			callback(error_page(url, "The network helper did not accept smolrunner_token. Set it in Luanti's settings "
				.. "to the output of: smolrunner-helper --show-token  and start the game again."))
		else
			local page = error_page(url, "The network helper is not running. Start it with: smolrunner-helper  "
				.. "(or start the game with the smolrunner launcher).")
			page.unreachable = res.code == 0  -- nothing answered at all
			callback(page)
		end
	end)
end

local web = assert(loadfile(core.get_modpath("smolrunner") .. "/web.lua"))(http, fetcher.has_helper and ask_helper or nil)

-- callback(page); failures arrive as a page of kind "error", with "answered" if
-- there is a server. guess: the kind of server is only guessed.
function fetcher.page(url, query, accept, callback, guess)
	if not http then
		return callback(error_page(url, fetcher.NO_NETWORK))
	elseif url:lower():find("^https?://") then
		return web.open(url, callback)
	elseif not fetcher.has_helper then
		return callback(error_page(url, NEEDS_HELPER))
	end
	local path = "/page?url=" .. core.urlencode(url)
	if query then
		path = path .. "&q=" .. core.urlencode(query)
	end
	if accept then
		path = path .. "&accept=" .. core.urlencode(accept)
	end
	if guess then
		path = path .. "&guess=1"
	end
	ask_helper(path, url, function(page)
		if page.source then
			return web.render(page, true, callback)
		end
		callback(page)
	end)
end

-- callback(data or nil)
function fetcher.blob(id, callback)
	get("/blob?id=" .. core.urlencode(id), function(res)
		callback(res.succeeded and res.code == 200 and res.data or nil)
	end)
end

return fetcher
