-- Hyprland config for the SDDM greeter (login screen) with the monitor layout
-- from the corico.monitor panel: rotation, position, mode and scale.
--
-- Installed as /etc/sddm/corico-hyprland.lua by greeter/install.sh. It loads
-- Omarchy's own greeter config first, so Omarchy updates still reach it, then
-- adds one hl.monitor rule per line of the layout.
--
-- It reads root's copy of the layout, never the file the panel writes in the
-- user's folder: greeter-sync, run as root, copies the valid lines across
-- without following a symlink or blocking on a FIFO, so all this opens is a
-- regular file only root can write. It is still read as data, and capped:
-- 4 KiB and 16 lines, each checked again here.
--
-- The layout is data, never code: each line is
--   NAME WIDTHxHEIGHT@RATE X Y SCALE TRANSFORM [DESCRIPTION]
-- and anything that doesn't match exactly is ignored. A missing or broken file
-- leaves the stock greeter as it was. With a description the rule names the
-- monitor by it, since connector names can move between monitors at boot.
--
-- corico-monitor-layout: 2 (displayctl.py writes descriptions only when it
-- finds this marker in the installed copy, so an older copy keeps working.)

dofile("/usr/share/sddm/hyprland.lua")

local LAYOUT = "/var/lib/corico-monitor-system/greeter-monitors"
local MAX_BYTES = 4096
local MAX_LINES = 16

local function apply_layout()
  local file = io.open(LAYOUT, "r")
  if not file then
    return
  end
  local text = file:read(MAX_BYTES) or ""
  file:close()
  local count = 0
  for line in text:gmatch("[^\n]+") do
    count = count + 1
    if count > MAX_LINES then
      break
    end
    local name, width, height, rate, x, y, scale, transform, rest = line:match(
      "^([%w%._%-]+) (%d+)x(%d+)@(%d+%.?%d*) (%-?%d+) (%-?%d+) (%d+%.?%d*) ([0-7])(.*)$")
    local desc = rest and rest:match("^ ([^%c\"\\]+)$")
    local s = tonumber(scale)
    if name and #name <= 64 and s and s >= 0.25 and s <= 4
        and (rest == "" or (desc and #desc <= 128)) then
      hl.monitor({
        output = desc and ("desc:" .. desc) or name,
        mode = width .. "x" .. height .. "@" .. rate,
        position = x .. "x" .. y,
        scale = s,
        transform = tonumber(transform),
      })
    end
  end
end

-- Never let a bad layout file take the login screen down.
pcall(apply_layout)
