-- smolrunner for Luanti: every menu becomes a place, every link a thing in it.

local http = core.request_http_api and core.request_http_api()

smolrunner = {}
local path = core.get_modpath("smolrunner")
-- These two also run in the async environment, where big pages are read.
for _, file in ipairs({"/url.lua", "/html.lua"}) do
	dofile(path .. file)
	core.register_async_dofile(path .. file)
end
smolrunner.layout = dofile(path .. "/layout.lua")
smolrunner.label = dofile(path .. "/label.lua")
smolrunner.home = dofile(path .. "/home.lua")
smolrunner.fetcher = assert(loadfile(path .. "/fetcher.lua"))(http)
dofile(path .. "/nodes.lua")
dofile(path .. "/scene.lua")
dofile(path .. "/reader.lua")
dofile(path .. "/nav.lua")
dofile(path .. "/controls.lua")
