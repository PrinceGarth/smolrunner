-- Talks to the local helper program. The HTTP table must not leak to other
-- mods, so it is passed in and kept local to this file.
local http = ...
local base = core.settings:get("smolrunner_helper_url") or "http://127.0.0.1:7071"
local headers = {"X-Smolrunner-Token: " .. (core.settings:get("smolrunner_token") or "")}

local fetcher = {}

local function get(path, callback)
	http.fetch({url = base .. path, timeout = 30, extra_headers = headers}, callback)
end

-- callback(page); failures arrive as a page of kind "error".
function fetcher.page(url, query, accept, callback)
	local function fail(message)
		callback({kind = "error", url = url, message = message})
	end
	if not http then
		return fail("This game may not use the network. Start it with the smolrunner launcher, "
			.. "or add smolrunner to the setting secure.http_mods.")
	end
	local path = "/page?url=" .. core.urlencode(url)
	if query then
		path = path .. "&q=" .. core.urlencode(query)
	end
	if accept then
		path = path .. "&accept=" .. core.urlencode(accept)
	end
	get(path, function(res)
		local page = res.succeeded and res.code == 200 and core.parse_json(res.data)
		if type(page) == "table" then
			callback(page)
		elseif res.timeout then
			fail("The network helper did not answer in time.")
		else
			fail("The network helper is not running. Start the game with the smolrunner launcher.")
		end
	end)
end

-- callback(data or nil)
function fetcher.blob(id, callback)
	get("/blob?id=" .. core.urlencode(id), function(res)
		callback(res.succeeded and res.code == 200 and res.data or nil)
	end)
end

return fetcher
