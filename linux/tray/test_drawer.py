"""Exercise the Omarchy drawer icon and themed menu on a private Sway output."""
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
    check_menu_theme(binary, env, config, home, shell)


def check_menu_theme(binary, env, config, home, shell):
    # Apply the same integration to a private copy of the host's drawer.
    here = Path(__file__).resolve().parent
    stock = shell / "plugins/bar/widgets"
    drawer = home / "drawer"
    drawer.mkdir()
    for file in [stock / "Tray.qml", stock / "TrayModel.js", here / "omarchy/KeyJayaMenuRow.qml"]:
        shutil.copy(file, drawer)
    subprocess.run(["patch", "--fuzz=0", "-p1", "-i", here / "omarchy/tray-menu.patch"],
                   cwd=drawer, check=True, stdout=subprocess.DEVNULL)
    env = dict(env, KEYJAYA_DRAWER=env.get("KEYJAYA_TEST_DRAWER", (drawer / "Tray.qml").as_uri()))
    shutil.copy(here / "test_menu_theme.qml", config / "shell.qml")

    with (home / "menu.log").open("w") as log:
        host = subprocess.Popen(["qs", "-p", config, "--no-color"], env=env, stdout=log, stderr=log)
        tray = subprocess.Popen([binary, "--autostart"], env=env)

        def call(method, *args):
            result = subprocess.run(["qs", "ipc", "-p", config, "call", "test", method, *args],
                                    env=env, capture_output=True, text=True, timeout=3)
            return result.stdout.strip() if result.returncode == 0 else None

        def wait_for(method, expected, *args):
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                value = call(method, *args)
                if value == expected:
                    return
                time.sleep(.08)
            raise AssertionError(f"{method}{args}: expected {expected!r}, got {value!r}\n"
                                 + (home / "menu.log").read_text()[-4000:])

        themes = [
            ("#182532", "#e0edf8", "#ffac64", "#36b999", 2),
            ("#f5e5cb", "#241c32", "#901f88", "#185395", 4),
        ]
        try:
            wait_for("open", "true")
            wait_for("status", "Auto")
            for bg, fg, accent, border, width in themes:
                call("theme", bg, fg, accent, border, str(width))
                wait_for("headerLogo", fg)
            wait_for("activate", "true", "Encoding")
            wait_for("selected", "Auto")
            # Check the actual open popup, its label, checkmark and selected row while
            # the shell replaces the palette, border, typography and spacing in place.
            for bg, fg, accent, border, width in themes:
                call("theme", bg, fg, accent, border, str(width))
                colors = [bg, fg, accent, border, width, accent, width + 12, width + 8]
                wait_for("appearance", json.dumps(colors, separators=(",", ":")))
                wait_for("selected", "Auto")
            wait_for("activate", "true", "Encoding")  # submenu header takes us back
            wait_for("status", "Auto")
            wait_for("activate", "true", "Encoding")
            wait_for("activate", "true", "Unicode")
            wait_for("open", "true")
            wait_for("status", "Unicode")
        finally:
            for proc in (tray, host):
                proc.terminate()
                try:
                    proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
    print("PASS open drawer follows light and dark themes, preserves the checked mode and dispatches actions", flush=True)
