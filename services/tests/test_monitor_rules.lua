-- Run: luajit services/tests/test_monitor_rules.lua ~/.config/hypr/modules/monitors.lua
local rules, events, moves, focus = {}, {}, {}, {}
local monitors = {}
local workspaces = {}
hl = {
    monitor = function() end,
    get_monitors = function() return monitors end,
    get_workspaces = function() return workspaces end,
    workspace_rule = function(rule) rules[tonumber(rule.workspace)] = rule end,
    on = function(name, fn) events[name] = fn end,
    dispatch = function(action)
        if action.kind == "move" then table.insert(moves, action.value)
        else table.insert(focus, action.value) end
    end,
    dsp = {
        workspace = { move = function(v) return {kind="move", value=v} end },
        focus = function(v) return {kind="focus", value=v} end,
    },
}
dofile(arg[1])
local function check(docked)
    for id=1,10 do
        assert(rules[id].monitor == ((docked and id<=5) and "HDMI-A-1" or "eDP-1"))
        assert(rules[id].default == (id==1 or (docked and id==6)))
    end
end
check(false) -- No outputs yet during initial config parsing.
monitors = {{name="eDP-1", enabled=true}}
events["monitor.added"](monitors[1]); check(false)
events["hyprland.start"]()
assert(#focus==1 and focus[1].workspace==1)
workspaces = {{id=1, monitor=monitors[1]}, {id=4, monitor=monitors[1]}, {id=6, monitor=monitors[1]}}
table.insert(monitors, {name="HDMI-A-1", enabled=true})
events["monitor.added"](monitors[2]); check(true)
assert(#moves==2 and moves[1].workspace==1 and moves[2].workspace==4)
events["monitor.added"](monitors[2]); assert(#moves==2)
-- Removed output may still be in get_monitors during the callback.
events["monitor.removed"](monitors[2]); check(false)
assert(#focus==1)
monitors[2] = nil
print("PASS: cold initialization, undocked login, dock/undock rules, workspace migration, no hotplug focus reset")
