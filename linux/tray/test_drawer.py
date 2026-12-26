"""Check the packaged icon in the stock Omarchy drawer on a private Sway output."""
import json
import importlib.util
from pathlib import Path
import shutil
import subprocess
import time


def check_drawer(binary, env, tmp, socket):
    shell = Path("/usr/share/omarchy/shell")
    if not (shell / "plugins/bar/widgets/Tray.qml").is_file():
        return
    if not all(shutil.which(tool) for tool in ("qs", "grim")) or not importlib.util.find_spec("PIL"):
        print("Skipping stock drawer rendering (requires Quickshell, grim and Pillow)")
        return
    from PIL import Image

    home = tmp / "fresh-user"
    home.mkdir()
    runtime = home / "run"
    runtime.mkdir(mode=0o700)
    env = dict(env, HOME=str(home), XDG_RUNTIME_DIR=str(runtime), XDG_DATA_HOME=str(home/"data"),
               XDG_CONFIG_HOME=str(home/"config"), XDG_STATE_HOME=str(home/".local/state"),
               XDG_CACHE_HOME=str(home/"cache"), WAYLAND_DISPLAY=str(tmp/env["WAYLAND_DISPLAY"]))
    config = home / "test-shell"
    config.mkdir()
    for name in ("Commons", "Ui", "services"):
        (config / name).symlink_to(shell / name, target_is_directory=True)
    shutil.copyfile(Path(__file__).with_name("test_drawer.qml"), config / "shell.qml")
    theme = home / ".local/state/omarchy/current/theme"
    theme.mkdir(parents=True)
    env = dict(env, OMARCHY_PATH=str(shell.parent), XDG_CURRENT_DESKTOP="sway",
               QT_QPA_PLATFORMTHEME="", QT_STYLE_OVERRIDE="", LIBGL_ALWAYS_SOFTWARE="1")
    for key in ("HYPRLAND_INSTANCE_SIGNATURE", "QML_IMPORT_PATH", "QT_QUICK_BACKEND"):
        env.pop(key, None)
    subprocess.run(["swaymsg", "-s", socket, "output HEADLESS-1 scale 1.6"], env=env,
                   check=True, stdout=subprocess.DEVNULL)

    for variant, background, ink in (("dark", "#fafafa", "#121212"), ("light", "#131313", "#f3f3f3")):
        env["KEYJAYA_PANEL_COLOR"] = background
        (theme / "shell.toml").write_text(f'[bar]\ntext = "{ink}"\n')
        with (home / "drawer.log").open("w+") as log:
            host = subprocess.Popen(["qs", "-p", config, "--no-color"], stdout=log, stderr=log, env=env)
            # Manual launch without --autostart would open the menu over the icon.
            tray = subprocess.Popen([binary, "--autostart"], env=env)
            try:
                deadline = time.monotonic() + 6
                while time.monotonic() < deadline:
                    lines = (home / "drawer.log").read_text().splitlines()
                    ready = next((s.partition("KEYJAYA_ICON ")[2] for s in lines if "KEYJAYA_ICON " in s), None)
                    if ready:
                        break
                    time.sleep(.1)
                else:
                    raise AssertionError("Drawer did not show the packaged icon\n" + "\n".join(lines[-10:]))
                icon, x, y, w, h = json.loads(ready)
                assert icon.split("?")[0] == f"image://icon/keyjayamark-{variant}", icon
                screenshot = home / "drawer.png"
                subprocess.run(["grim", "-s", "1.6", "-g", "0,0 200x40", screenshot], check=True, env=env)
                with Image.open(screenshot) as shot:
                    region = shot.convert("L").crop(tuple(round(v*1.6) for v in (x,y,x+w,y+h)))
                # Both the solid strokes and partially covered edge pixels must survive
                # compositing at the real panel size, including at fractional scale.
                histogram = region.histogram()
                background_luma = int(background[1:3], 16)
                solid = sum(n for v,n in enumerate(histogram) if abs(v-background_luma) > 165)
                edges = sum(n for v,n in enumerate(histogram) if 18 < abs(v-background_luma) < 165)
                shades = sum(bool(n) for n in histogram)
                assert solid > region.width and edges > 2*region.width and shades > 40, (variant, solid, edges, shades)
            finally:
                for proc in (tray, host):
                    proc.terminate()
                    try:
                        proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        proc.kill()
                        proc.wait()
    print("PASS smooth light and dark icons in the stock Omarchy drawer at 160% scale", flush=True)
