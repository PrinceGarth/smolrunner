-- Pure functions for web addresses. No engine calls, so that this file also
-- runs in Luanti's async environment and, for tests, in plain LuaJIT.
local url = {}

-- Schemes whose addresses are built like web addresses.
local HIERARCHICAL = {http = true, https = true, gemini = true, nex = true}

local function encode_char(c)
	return ("%%%02X"):format(c:byte())
end

-- Encodes what may not stand in an address and leaves everything else alone.
local function encode(s)
	s = s:gsub("[%z\1-\32\"<>\\^`{|}\127-\255]", encode_char)
	return (s:gsub("%%(%x?%x?)", function(digits)
		return #digits < 2 and "%25" .. digits or nil
	end))
end

-- "http://h/a?q" -> "http", "h", "/a", "?q". The query includes its mark.
local function split(address)
	local scheme, host, rest = address:match("^(%a[%w+.-]*)://([^/?#]*)([^#]*)")
	if not scheme then
		return nil
	end
	local path, query = rest:match("^([^?]*)(.*)$")
	return scheme:lower(), host:lower(), path == "" and "/" or path, query
end

-- Resolves "." and "..", as in RFC 3986.
local function remove_dots(path)
	local out, folder = {}, false
	for part in path:gmatch("/([^/]*)") do
		folder = part == "." or part == ".."
		if part == ".." then
			out[#out] = nil
		elseif not folder then
			out[#out + 1] = part
		end
	end
	return "/" .. table.concat(out, "/") .. (folder and #out > 0 and "/" or "")
end

-- The absolute address a link leads to, or nil if it is not a place to go.
function url.join(base, ref)
	ref = ref:gsub("[\t\r\n]", ""):gsub("^ +", ""):gsub(" +$", "")
	if ref:sub(1, 1) == "#" then
		return nil
	end
	ref = ref:gsub("#.*", "")
	local own_scheme = ref:match("^(%a[%w+.-]*):")
	if own_scheme then
		local scheme, host, path, query = split(ref)
		if not scheme then
			return nil  -- mailto:, javascript: and the like
		elseif not HIERARCHICAL[scheme] then
			return encode(scheme .. ref:sub(#own_scheme + 1))
		end
		return scheme .. "://" .. encode(host .. remove_dots(path:gsub("\\", "/")) .. query)
	end
	local scheme, host, path, query = split(base)
	if not HIERARCHICAL[scheme] then
		return nil
	end
	local ref_path, ref_query = ref:match("^([^?]*)(.*)$")
	ref_path = ref_path:gsub("\\", "/")
	if ref_path:sub(1, 2) == "//" then
		return url.join(base, scheme .. ":" .. ref_path .. ref_query)
	elseif ref_path:sub(1, 1) == "/" then
		path = ref_path
	elseif ref_path ~= "" then
		path = path:gsub("[^/]*$", "") .. ref_path
	end
	if ref ~= "" then
		query = ref_query
	end
	return scheme .. "://" .. encode(host .. remove_dots(path) .. query)
end

-- The address one level up, or nil at the root of a site.
function url.parent(address)
	local scheme, host, path = split(address)
	if not scheme or path == "/" then
		return nil
	end
	return scheme .. "://" .. host .. path:gsub("/$", ""):gsub("[^/]*$", "")
end

-- Servers redirect "/photos" to "/photos/" if it is a folder, but Luanti does
-- not tell us about redirects. A last part without a dot is probably one.
function url.folder_guess(address)
	local scheme, host, path = split(address)
	if not scheme then
		return address
	end
	if not path:match("[^/]*$"):find(".", 1, true) and path:sub(-1) ~= "/" then
		path = path .. "/"
	end
	return scheme .. "://" .. host .. path
end

-- pairs is a list of {name, value}.
function url.with_query(address, pairs)
	local out = {}
	for i, pair in ipairs(pairs) do
		local function quote(s)
			return (s:gsub("[^%w%-._~ ]", encode_char):gsub(" ", "+"))
		end
		out[i] = quote(pair[1]) .. "=" .. quote(pair[2])
	end
	return address:gsub("[?#].*", "") .. "?" .. table.concat(out, "&")
end

smolrunner = rawget(_G, "smolrunner") or {}
smolrunner.url = url
return url
