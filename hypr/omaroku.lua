-- OmaRoku: camera picture-in-picture windows and the TV workspace.
-- The plugin opens the webcam in mpv with one of these app ids; the rule
-- floats it, pins it across workspaces and parks it in a bottom corner of the
-- screen being cast, so the capture picks it up with no extra encoding.
local function cast_camera(class, x, monitor)
  local rules = {
    tag = "-default-opacity",
    float = true,
    pin = true,
    no_focus = true,
    keep_aspect_ratio = true,
    border_size = 0,
    opacity = "1 1",
    size = { "(monitor_w*0.22)", "(monitor_w*0.22*9/16)" },
    move = { x, "(monitor_h-window_h-24)" },
  }
  if monitor then rules.monitor = monitor end
  o.window({ class = "^" .. class .. "$" }, rules)
end

cast_camera("omaroku-cam-br", "(monitor_w-window_w-24)")
cast_camera("omaroku-cam-bl", "24")
cast_camera("omaroku-cam-br-ext", "(monitor_w-window_w-24)", "TVCAST")
cast_camera("omaroku-cam-bl-ext", "24", "TVCAST")

-- The extended TV display always shows workspace 9, never a random one.
hl.workspace_rule({ workspace = "9", monitor = "TVCAST", default = true })
