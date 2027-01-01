"""Check the shortcut command against a notification server on a private bus."""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib


class Notifications(dbus.service.Object):
    interface = "org.freedesktop.Notifications"

    def __init__(self):
        name = dbus.service.BusName(self.interface, bus=dbus.SessionBus())
        super().__init__(name, "/org/freedesktop/Notifications")
        self.calls = []

    @dbus.service.method(interface, in_signature="susssasa{sv}i", out_signature="u")
    def Notify(self, app, replace, icon, title, body, actions, hints, timeout):
        self.calls.append((str(title), int(replace)))
        assert app == "KeyJaya" and hints["transient"] and timeout > 0
        return 57


def exercise(command, server, root):
    run = root / "run"
    run.mkdir(mode=0o700)
    env = dict(os.environ, XDG_CONFIG_HOME=str(root), XDG_RUNTIME_DIR=str(run))
    env.pop("OMARCHY_PATH", None)
    env.pop("HYPRLAND_INSTANCE_SIGNATURE", None)
    config = root / "keyjaya/control.json"

    def press():
        subprocess.run([command], check=True, env=env, timeout=5)

    # First use starts in Auto. A stale ID from a previous server is ignored.
    (run / "keyjaya").mkdir()
    (run / "keyjaya/encoding-notification").write_text(":1.5000 19\n")
    press()
    assert json.loads(config.read_text())["mode"] == "unicode"
    receipt = (run / "keyjaya/encoding-notification").read_text()
    assert receipt.strip().split() == [server.connection.get_unique_name(), "57"], repr(receipt)
    settings = dict(json.loads(config.read_text()), mode="plain", letterKey="F8",
                    paused=True, italics=True, custom={"keep": True})
    config.write_text(json.dumps(settings))
    # The tray just selected No diacritics. Four rapid presses must wrap once.
    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        presses = [pool.submit(press) for _ in range(4)]
        for result in presses:
            result.result()
    assert server.calls == [
        ("KeyJaya - Unicode", 0), ("KeyJaya - Auto", 57), ("KeyJaya - Unicode", 57),
        ("KeyJaya - Legacy", 57), ("KeyJaya - No diacritics", 57),
    ], server.calls
    assert json.loads(config.read_text()) == settings
    check_focused_output(command, env, root, server)
    config.write_text("{broken")
    assert subprocess.run([command], env=env, timeout=5).returncode != 0
    assert config.read_text() == "{broken" and len(server.calls) == 6


def desktop_command():
    path = Path(os.environ["XDG_CONFIG_HOME"]) / "screens.json"
    state = json.loads(path.read_text())
    if Path(sys.argv[0]).name == "hyprctl":
        if sys.argv[1:] == ["-j", "monitors"]:
            print(json.dumps([{"name": m, "focused": m == state["focus"]} for m in ("DP-1", "eDP-1")]))
        else:
            assert sys.argv[1:] == ["-j", "layers"]
            print(json.dumps({state["surface"]: {"levels": {"3": [{"namespace": "omarchy-osd"}]}}}))
        return
    if sys.argv[1:] == ["notifications", "isDnd"]:
        print("on" if state["quiet"] else "off")
        return
    if sys.argv[1:] == ["osd", "close"]:
        state["surface"] = ""
        state["closes"] += 1
    else:
        assert sys.argv[1:3] == ["osd", "show"]
        if state.get("unavailable"):
            sys.exit(1)
        # Like the shell, only a freshly mapped surface gets the current focus.
        state["surface"] = state["surface"] or state["focus"]
        state["message"] = json.loads(sys.argv[3])["message"]
    path.write_text(json.dumps(state))
    print("ok")


def check_focused_output(command, env, root, server):
    bindir = root / "bin"
    bindir.mkdir()
    for tool in ("hyprctl", "omarchy-shell"):
        script = bindir / tool
        script.write_text("#!" + sys.executable + "\n" + Path(__file__).read_text())
        script.chmod(0o755)
    env = dict(env, PATH=str(bindir) + os.pathsep + os.defpath, OMARCHY_PATH=str(root),
               HYPRLAND_INSTANCE_SIGNATURE="test")
    path = root / "screens.json"
    state = {"surface": "DP-1", "closes": 0, "quiet": False}
    for screen, label, closes in (("DP-1", "Auto", 0), ("eDP-1", "Unicode", 1),
                                  ("eDP-1", "Legacy", 1), ("DP-1", "No diacritics", 2)):
        state["focus"] = screen
        path.write_text(json.dumps(state))
        subprocess.run([command], env=env, check=True, timeout=5)
        state = json.loads(path.read_text())
        assert (state["surface"], state["message"], state["closes"]) == (screen, "KeyJaya - " + label, closes)
    state["quiet"] = True
    path.write_text(json.dumps(state))
    subprocess.run([command], env=env, check=True, timeout=5)
    assert json.loads(path.read_text()) == state and len(server.calls) == 5
    state.update(quiet=False, unavailable=True)
    path.write_text(json.dumps(state))
    subprocess.run([command], env=env, check=True, timeout=5)
    assert server.calls[-1] == ("KeyJaya - Unicode", 57) and len(server.calls) == 6


if __name__ == "__main__":
    if Path(sys.argv[0]).name in ("hyprctl", "omarchy-shell"):
        desktop_command()
        sys.exit()
    DBusGMainLoop(set_as_default=True)
    server = Notifications()
    loop = GLib.MainLoop()
    with tempfile.TemporaryDirectory() as tmp, concurrent.futures.ThreadPoolExecutor(1) as worker:
        result = worker.submit(exercise, sys.argv[1], server, Path(tmp))
        result.add_done_callback(lambda _: GLib.idle_add(loop.quit))
        loop.run()
        result.result()
