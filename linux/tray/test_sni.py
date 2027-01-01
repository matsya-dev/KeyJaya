"""Exercise the same StatusNotifierItem and DBusMenu calls used by the bar.
Run under dbus-run-session with a private temporary configuration and display.
"""
import contextlib
import importlib.util
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
import tempfile
import time

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from test_encoding_setup import desktop_fixture
from test_cycle_encoding import Notifications

# The outer process creates the bus configuration before launching its daemon.
# No live bus or desktop service directory participates.
if "--child" not in sys.argv:
    with tempfile.TemporaryDirectory() as root:
        tmp = Path(root)
        bus_config = tmp / "bus.conf"
        bus_config.write_text("""<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>
        <policy context="default"><allow send_destination="*"/><allow eavesdrop="true"/>
        <allow own="*"/></policy></busconfig>""")
        command = ["dbus-run-session", "--config-file="+str(bus_config), "--",
                   sys.executable, __file__, *sys.argv[1:], "--child"]
        env = dict(os.environ, XDG_RUNTIME_DIR=root, HOME=root, XDG_CONFIG_HOME=str(tmp/"config"),
                   XDG_CURRENT_DESKTOP="", XDG_SESSION_TYPE="wayland",
                   WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
        for key in ("DISPLAY","WAYLAND_DISPLAY","SWAYSOCK","DBUS_SESSION_BUS_ADDRESS"):
            env.pop(key,None)
        sys.exit(subprocess.run(command, env=env).returncode)

DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
watch = "org.kde.StatusNotifierWatcher"
sni = "org.kde.StatusNotifierItem"
menu_interface = "com.canonical.dbusmenu"
name = dbus.service.BusName(watch, bus=bus, do_not_queue=True)


class Watcher(dbus.service.Object):
    item = None
    @dbus.service.method(watch, in_signature="s", out_signature="", sender_keyword="sender")
    def RegisterStatusNotifierItem(self, service, sender=None):
        self.item = (sender, service) if service.startswith("/") else (service, "/StatusNotifierItem")
    @dbus.service.method("org.freedesktop.DBus.Properties", in_signature="ss", out_signature="v")
    def Get(self, interface, prop):
        assert interface == watch
        return {"IsStatusNotifierHostRegistered": dbus.Boolean(True), "ProtocolVersion": dbus.Int32(0),
                "RegisteredStatusNotifierItems": dbus.Array([], signature="s")}[prop]


def wait(check):
    deadline = time.monotonic() + 5
    while time.monotonic() < deadline:
        while GLib.MainContext.default().iteration(False):
            pass
        value = check()
        if value:
            return value
        time.sleep(.02)
    raise AssertionError("Timed out waiting for the private test tray")


def menu_items(item):
    yield int(item[0]), str(item[1].get("label", "")).replace("&", "")
    for child in item[2]:
        yield from menu_items(child)


def run():
    watcher = Watcher(bus, "/StatusNotifierWatcher")
    notifications = Notifications()
    with tempfile.TemporaryDirectory() as root:
        tmp = Path(root)
        env = dict(os.environ, XDG_RUNTIME_DIR=str(tmp), XDG_CONFIG_HOME=str(tmp/"config"),
                   HOME=str(tmp), QT_QPA_PLATFORM="wayland", QT_FORCE_STDERR_LOGGING="1")
        env["XDG_DATA_HOME"]=str(tmp/"data")
        env = desktop_fixture(env, tmp)
        share = Path(sys.argv[2]).resolve()
        names = {"keyjayamark-dark", "keyjayamark-light"}
        for icon_name in names:
            assert (share / "icons/hicolor/scalable/status" / (icon_name + ".svg")).is_file()
        env["XDG_DATA_DIRS"] = f"{share}:/usr/share"
        sway_config = tmp/"sway.conf"
        sway_config.write_text("xwayland disable\noutput HEADLESS-1 mode 800x600\n"
                               "bar {\n position top\n height 28\n tray_output none\n}\n")
        sway = subprocess.Popen(["sway", "-c", str(sway_config)], env=env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            env["WAYLAND_DISPLAY"] = wait(lambda: next((p.name for p in tmp.glob("wayland-*") if p.is_socket()),None))
        except BaseException:
            sway.terminate();sway.wait(timeout=3);raise
        protocol = tmp/"tray-wayland.log"
        socket = next(tmp.glob("sway-ipc.*.sock"))
        env["KEYJAYA_TEST_SWAY_SOCKET"] = str(socket)
        bindings = tmp/"config/hypr/bindings.lua"
        baseline = bindings.read_text()
        other_result = tmp/"other-shortcut-ran"
        competitor = f'o.bind("SUPER + SHIFT + K", "Other shortcut", "touch {other_result}")\n'
        bindings.write_text(baseline + competitor)
        subprocess.run(["swaymsg", "-s", socket, f"bindsym Mod4+Shift+k exec touch {other_result}"],
                       env=env, check=True, stdout=subprocess.DEVNULL)
        with protocol.open("w") as log:
            proc = subprocess.Popen([sys.argv[1], "--autostart"], env={**env, "WAYLAND_DEBUG":"client"}, stderr=log)
        try:
            service, path = wait(lambda: watcher.item)
            item = bus.get_object(service, path)
            props = dbus.Interface(item, "org.freedesktop.DBus.Properties")
            menu_path = props.Get(sni, "Menu")
            identifier=str(props.Get(sni, "Id"))
            title=str(props.Get(sni, "Title"))
            print(f"Private test tray identifier {identifier!r}, title {title!r}, object {str(path)!r}, menu {str(menu_path)!r}", flush=True)
            assert str(menu_path).startswith("/")
            published_icon = str(props.Get(sni, "IconName"))
            assert published_icon in names, published_icon
            menu = dbus.Interface(bus.get_object(service, menu_path), menu_interface)
            _, layout = menu.GetLayout(0, -1, ["label"])
            labels = {label: item_id for item_id, label in menu_items(layout)}
            assert {"Auto","Legacy","Unicode","No diacritics"} <= labels.keys()
            assert {"Keyboard shortcuts", "Encoding mode", "Super+Shift+K", "Disable shortcut"} <= labels.keys()
            def click(label):
                menu.Event(labels[label], "clicked", dbus.Int32(0, variant_level=1), dbus.UInt32(0))
            def encoding_items():
                _, layout = menu.GetLayout(labels["Encoding mode"], 1, ["label", "visible", "enabled", "toggle-state"])
                return {str(child[1]["label"]).replace("&", ""): child[1] for child in layout[2]
                        if child[1].get("visible", True)}
            def unassigned():
                items = encoding_items()
                return ("Unassigned" in items and not items["Unassigned"].get("enabled", True) and
                        not any(p.get("toggle-state") == 1 for p in items.values()))
            def current_encoding():
                return next((label for label, props in encoding_items().items() if props.get("toggle-state") == 1), "")
            config = tmp/"config/keyjaya/control.json"
            def shortcut(*strokes):
                subprocess.run(["wtype", "-s", "100", *strokes], env=env, check=True)
            default_keys = ("-M","logo","-M","shift","-k","k","-m","shift","-m","logo")
            wait(unassigned)
            shortcut(*default_keys)
            wait(other_result.exists)
            assert notifications.calls == [] and bindings.read_text() == baseline + competitor
            # Release the fixture's competing shortcut so the user can choose the default.
            subprocess.run(["swaymsg", "-s", socket, "unbindsym Mod4+Shift+k"], env=env, check=True,
                           stdout=subprocess.DEVNULL)
            bindings.write_text(baseline)
            click("Super+Shift+K")
            wait(lambda: (tmp/"config/hypr/bindings.sway-shortcut").exists())
            wait(lambda: current_encoding() == "Super+Shift+K" and "Unassigned" not in encoding_items())
            shortcut(*default_keys)
            wait(lambda: notifications.calls == [("KeyJaya - Unicode", 0)])
            assert json.loads(config.read_text())["mode"] == "unicode"
            click("No diacritics")
            wait(lambda: config.exists() and json.loads(config.read_text())["mode"]=="plain")
            assert tuple(props.Get(sni, "ToolTip")[2:]) == ("KeyJaya — No diacritics", "")
            click("Legacy")
            wait(lambda: config.exists() and json.loads(config.read_text())["mode"] == "balaram")
            assert tuple(props.Get(sni, "ToolTip")[2:]) == ("KeyJaya — Legacy", "")
            click("Tap Right Ctrl")
            click("F8")
            wait(lambda: json.loads(config.read_text())["wordKey"]=="ControlRight" and
                         json.loads(config.read_text())["letterKey"]=="F8")
            # Open the exported action and record actual Wayland keyboard events
            # in the tray window, using only this private compositor.
            def focused(title):
                tree = json.loads(subprocess.check_output(["swaymsg","-s",socket,"-t","get_tree"], env=env))
                def search(node):
                    return (node.get("focused") and str(node.get("name","")).startswith(title) or
                            any(search(n) for n in node["nodes"]+node["floating_nodes"]))
                return search(tree)
            def work_top():
                workspaces = json.loads(subprocess.check_output(["swaymsg","-s",socket,"-t","get_workspaces"], env=env))
                return workspaces[0]["rect"]["y"]
            top = wait(work_top)
            def screen():
                import io
                from PIL import Image
                data = subprocess.check_output(["grim", "-t", "ppm", "-"], env=env)
                return Image.open(io.BytesIO(data)).convert("RGB")
            before = screen() if shutil.which("grim") and importlib.util.find_spec("PIL") else None
            menu.Event(labels["Short triggers…"], "clicked", dbus.Int32(0, variant_level=1), dbus.UInt32(0),
                       reply_handler=lambda:None, error_handler=lambda e:print(e, flush=True))
            def surface():
                return re.search(r'get_layer_surface\(new id zwlr_layer_surface_v1[#@](\d+),[^\n]+"keyjaya-short-triggers"\)', protocol.read_text())
            surface_id = wait(surface)[1]
            layer = rf'zwlr_layer_surface_v1[#@]{surface_id}\.set_anchor\((?:5|9)\)'
            wait(lambda: re.search(layer, protocol.read_text()))
            assert not focused("Short triggers"), "The editor became a managed desktop window"
            if before is not None:
                from PIL import ImageChops
                box = wait(lambda: ImageChops.difference(screen(), before).getbbox())
                assert box[1] == top and box[3] < before.height, (top, box)
                click_x = (box[0]+box[2])//2
            else:
                click_x = 600
            for command in (f"set {click_x} {top+48}", "press button1", "release button1"):
                subprocess.run(["swaymsg","-s",socket,"seat seat0 cursor "+command],env=env,check=True,stdout=subprocess.DEVNULL)
            subprocess.run(["wtype", "-s","180","-M","alt","-k","t","-m","alt","QA81","-k","Tab",
                            "From the bar","-k","Return"], env=env, check=True)
            trigger_file = config.with_name("short-triggers.json")
            wait(lambda: trigger_file.exists() and json.loads(trigger_file.read_text()).get("QA81") == "From the bar")
            subprocess.run(["wtype", "-s", "180", "-k", "Escape"], env=env, check=True)
            wait(lambda: re.search(rf'zwlr_layer_surface_v1[#@]{surface_id}\.destroy\(\)', protocol.read_text()))
            print("PASS editable trigger panel opens directly below the bar and closes with Escape", flush=True)
            def record(menu_name, title, *strokes):
                _, layout=menu.GetLayout(0,-1,["label"])
                def submenu(node):
                    if str(node[1].get("label","")).replace("&","")==menu_name:
                        return next(i for i,label in menu_items(node) if "Record shortcut" in label)
                    return next((i for c in node[2] if (i:=submenu(c)) is not None),None)
                menu.Event(submenu(layout),"clicked",dbus.Int32(0,variant_level=1),dbus.UInt32(0),
                           reply_handler=lambda:None,error_handler=lambda e:print(e,flush=True))
                wait(lambda: focused(title))
                # Allow the new virtual keyboard to enter the dialog's surface.
                subprocess.run(["wtype","-s","180",*strokes],env=env,check=True)
            record("Convert word","Record word shortcut","-M","ctrl","-k","F9","-m","ctrl")
            wait(lambda: json.loads(config.read_text())["wordKey"]=="Ctrl+F9")
            record("Cycle letter","Record letter shortcut","-M","ctrl","-k","F9","-m","ctrl","-k","Escape")
            wait(lambda: not focused("Record letter shortcut"))
            assert json.loads(config.read_text())["letterKey"]=="F8"
            record("Cycle letter","Record letter shortcut","-M","alt","-k","l","-m","alt")
            wait(lambda: json.loads(config.read_text())["letterKey"]=="Alt+L")
            wait(lambda: "SHIFT + SUPER + K" in bindings.read_text())
            record("Encoding mode","Record encoding shortcut","-M","ctrl","-k","F9","-m","ctrl","-k","Escape")
            wait(lambda: not focused("Record encoding shortcut"))
            assert "SHIFT + SUPER + K" in bindings.read_text()
            record("Encoding mode","Record encoding shortcut","-M","alt","-k","F10","-m","alt")
            wait(lambda: "ALT + F10" in bindings.read_text())
            wait(lambda: "Alt+F10" in current_encoding())
            shortcut(*default_keys)
            shortcut("-M","alt","-k","F10","-m","alt")
            wait(lambda: len(notifications.calls) >= 2)
            assert notifications.calls == [("KeyJaya - Unicode", 0), ("KeyJaya - No diacritics", 57)], notifications.calls
            assert json.loads(config.read_text())["mode"] == "plain"
            click("Disable shortcut")
            wait(unassigned)
            assert bindings.read_text() == baseline
            shortcut("-M","alt","-k","F10","-m","alt")
            assert json.loads(config.read_text())["mode"] == "plain"
            click("Legacy")
            wait(lambda: json.loads(config.read_text())["mode"] == "balaram")
            assert len(notifications.calls) == 2
            click("Super+Shift+K")
            wait(lambda: current_encoding() == "Super+Shift+K" and "Unassigned" not in encoding_items())
            shortcut(*default_keys)
            wait(lambda: len(notifications.calls) == 3 and notifications.calls[-1] == ("KeyJaya - No diacritics", 57))
            click("Disable shortcut")
            wait(unassigned)
            for label, key in (("auto-correct","spelling"), ("auto-contraction","contractions"),
                               ("auto-italics","italics")):
                click(label)
                wait(lambda: json.loads(config.read_text()).get(key) is True)
            click("Pause conversions")
            wait(lambda: json.loads(config.read_text())["paused"])
            assert tuple(props.Get(sni, "ToolTip")[2:]) == ("KeyJaya — Paused", "")
            assert str(props.Get(sni,"IconName"))==published_icon
            click("Restart KeyJaya")
            wait(lambda: (tmp/"keyjaya/restart").exists() and not json.loads(config.read_text())["paused"])
            # exec replaces this process and registers a new D-Bus connection.
            old = service
            service, path = wait(lambda: watcher.item if watcher.item[0] != old else None)
            item = bus.get_object(service, path)
            menu_path = dbus.Interface(item, "org.freedesktop.DBus.Properties").Get(sni, "Menu")
            menu = dbus.Interface(bus.get_object(service, menu_path), menu_interface)
            _, layout = menu.GetLayout(0, -1, ["label"])
            labels = {label: item_id for item_id, label in menu_items(layout)}
            wait(unassigned)
            shortcut(*default_keys)
            assert bindings.read_text() == baseline and json.loads(config.read_text())["mode"] == "plain"
            assert len(notifications.calls) == 3
            print("PASS occupied default, Unassigned status, disable, manual encoding, restoration and restart", flush=True)
            click("Quit KeyJaya")
            assert proc.wait(timeout=3) == 0 and json.loads(config.read_text())["paused"]
            # Hand the private bus to the real drawer when the stock host is installed.
            subprocess.run(["swaymsg", "-s", socket, "bar mode invisible"], check=True, env=env,
                           stdout=subprocess.DEVNULL)
            wait(lambda: work_top() == 0)
            watcher.remove_from_connection()
            bus.release_name(watch)
            from test_drawer import check_drawer
            check_drawer(sys.argv[1], env, tmp, socket)
        finally:
            if proc.poll() is None:
                proc.terminate()
                with contextlib.suppress(subprocess.TimeoutExpired):
                    proc.wait(timeout=2)
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            sway.terminate();sway.wait(timeout=3)
    print("PASS real StatusNotifierItem registration, exported menu, encoding, pause, controller restart and quit")


if __name__ == "__main__":
    run()
