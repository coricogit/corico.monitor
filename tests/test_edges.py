"""edges.lua, run in plain Lua against a stand-in for Hyprland's hl API."""
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.dont_write_bytecode = True

EDGES = Path(__file__).parent.parent / "edges.lua"
LUA = shutil.which("lua") or shutil.which("luajit")

# A fake hl: monitors and a cursor that Hyprland would clamp to the closest
# point of any monitor, as it does. move(x, y) is a mouse move followed by a
# tick of the timer; it prints where the cursor ends up.
HARNESS = r'''
local monitors, cursor, active, tick = MONITORS, { x = 0, y = 0 }, { fullscreen = 0 }, nil
local function box(m)
  local w, h = m.width / m.scale, m.height / m.scale
  if m.transform % 2 == 1 then w, h = h, w end
  return m.x, m.y, m.x + w, m.y + h
end
local function clamp_to_monitors(x, y)
  local bx, by, bd
  for _, m in ipairs(monitors) do
    local l, t, r, b = box(m)
    local cx, cy = math.max(l, math.min(r, x)), math.max(t, math.min(b, y))
    local d = (cx - x) ^ 2 + (cy - y) ^ 2
    if not bd or d < bd then bx, by, bd = cx, cy, d end
  end
  return bx, by
end
hl = {
  get_monitors = function() return monitors end,
  get_cursor_pos = function() return { x = cursor.x, y = cursor.y } end,
  get_active_window = function() return active end,
  dispatch = function(d) cursor.x, cursor.y = clamp_to_monitors(d.x, d.y) end,
  dsp = { cursor = { move = function(p) return p end } },
  on = function() end,
  timer = function(cb) tick = cb; return { set_enabled = function() end } end,
}
dofile(EDGES)
function move(x, y)
  cursor.x, cursor.y = clamp_to_monitors(x, y)
  tick()
  print(string.format("%g %g", cursor.x, cursor.y))
end
function fullscreen(on) active.fullscreen = on and 1 or 0 end
'''

# The layout in the bug report: a 1080p monitor and a laptop at 1.5 to its
# right, a third of the way down.
SIDE_BY_SIDE = '''{
  { x = 0, y = 0, width = 1920, height = 1080, scale = 1, transform = 0 },
  { x = 1920, y = 360, width = 1920, height = 1080, scale = 1.5, transform = 0 },
}'''


@unittest.skipUnless(LUA, "needs lua")
class Edges(unittest.TestCase):
    def run_lua(self, monitors, script):
        code = (f"EDGES = {str(EDGES)!r}\nMONITORS = {monitors}\n" + HARNESS + script)
        out = subprocess.run([LUA, "-"], input=code, capture_output=True, text=True, timeout=10)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.split("\n")[:-1]

    def test_crosses_where_nothing_is_beside_the_edge(self):
        # Pushed right above the laptop: onto its top left, not stuck at x=1920.
        self.assertEqual(self.run_lua(SIDE_BY_SIDE, "move(1900, 100)\nmove(1930, 100)"),
                         ["1900 100", "1921 360"])

    def test_crosses_back_the_other_way(self):
        # Pushed left below a monitor that ends higher up: onto its bottom right.
        monitors = '''{
          { x = 0, y = 0, width = 1920, height = 1080, scale = 1.5, transform = 0 },
          { x = 1280, y = 0, width = 1920, height = 1080, scale = 1, transform = 0 },
        }'''
        self.assertEqual(self.run_lua(monitors, "move(1300, 1000)\nmove(1270, 1000)")[-1],
                         "1279 719")

    def test_stacked_monitors_cross_down(self):
        monitors = '''{
          { x = 0, y = 0, width = 2560, height = 1440, scale = 1, transform = 0 },
          { x = 640, y = 1440, width = 1920, height = 1080, scale = 1.5, transform = 0 },
        }'''
        self.assertEqual(self.run_lua(monitors, "move(100, 1400)\nmove(100, 1460)")[-1],
                         "640 1441")

    def test_rotated_monitor_uses_its_turned_size(self):
        monitors = '''{
          { x = 0, y = 0, width = 1920, height = 1080, scale = 1, transform = 1 },
          { x = 1080, y = 0, width = 1920, height = 1080, scale = 1, transform = 0 },
        }'''
        # The vertical one is 1080 wide and 1920 tall: below y=1080 there is
        # nothing to its right, so pushing right there goes to the bottom of the other.
        self.assertEqual(self.run_lua(monitors, "move(1000, 1500)\nmove(1100, 1500)")[-1],
                         "1081 1079")

    def test_where_the_monitors_meet_it_moves_as_usual(self):
        self.assertEqual(self.run_lua(SIDE_BY_SIDE, "move(1900, 600)\nmove(1930, 600)")[-1],
                         "1930 600")

    def test_resting_on_the_edge_stays(self):
        self.assertEqual(self.run_lua(SIDE_BY_SIDE, "move(1920, 100)\nmove(1920, 100)\nmove(1920, 120)"),
                         ["1920 100", "1920 100", "1920 120"])

    def test_outer_edges_with_no_monitor_beyond_stay(self):
        # Up out of the laptop's top, and right out of its right side.
        self.assertEqual(self.run_lua(SIDE_BY_SIDE, "move(2500, 400)\nmove(2500, 300)\n"
                                                    "move(3100, 500)\nmove(3300, 500)"),
                         ["2500 400", "2500 360", "3100 500", "3200 500"])

    def test_leaves_a_fullscreen_window_alone(self):
        self.assertEqual(self.run_lua(SIDE_BY_SIDE, "fullscreen(true)\nmove(1900, 100)\nmove(1930, 100)")[-1],
                         "1920 100")

    def test_one_monitor_does_nothing(self):
        monitors = "{ { x = 0, y = 0, width = 1920, height = 1080, scale = 1, transform = 0 } }"
        self.assertEqual(self.run_lua(monitors, "move(1900, 100)\nmove(1930, 100)")[-1], "1920 100")


if __name__ == "__main__":
    unittest.main()
