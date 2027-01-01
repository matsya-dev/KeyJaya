#!/usr/bin/python3
"""Test desktop binding edits in a disposable Omarchy profile."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

LABEL = "Cycle KeyJaya encoding"
BASE = "-- Personal shortcuts\n"
DEFAULT = "Shift+Super+K"


def desktop_fixture(env, home):
    tools = home / "test-bin"
    tools.mkdir()
    shutil.copy2(__file__, tools / "hyprctl")
    (tools / "hyprctl").chmod(0o755)
    config = Path(env["XDG_CONFIG_HOME"]) / "hypr/bindings.lua"
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(BASE)
    return {**env, "HOME": str(home), "PATH": f"{tools}:{env['PATH']}",
            "HYPRLAND_INSTANCE_SIGNATURE": "private-test", "OMARCHY_PATH": str(home / "omarchy"),
            "XDG_STATE_HOME": str(home / "state")}


def hyprctl():
    config = Path(os.environ["XDG_CONFIG_HOME"]) / "hypr/bindings.lua"
    if "configerrors" in sys.argv:
        if config.with_suffix(".invalid").exists():
            print("Test reload error")
    elif "binds" in sys.argv:
        active = []
        for keys, label, _ in re.findall(r'^\s*o\.bind\("([^"]+)", "([^"]+)", "([^"]+)"\)', config.read_text(), re.M):
            *mods, key = keys.split(" + ")
            mask = sum({"SUPER":64, "CTRL":4, "SHIFT":1, "ALT":8}[m] for m in mods)
            code = int(key[5:]) if key.startswith("code:") else 0
            active.append(dict(keycode=code, key="" if code else key, modmask=mask, description=label))
        print(json.dumps(active))
    elif "reload" in sys.argv and os.environ.get("KEYJAYA_TEST_SWAY_SOCKET"):
        # The UI test uses a private Sway compositor for actual keystrokes.
        # Install the same shortcut there when the Omarchy fixture reloads.
        socket = os.environ["KEYJAYA_TEST_SWAY_SOCKET"]
        last = config.with_suffix(".sway-shortcut")
        def sway(command):
            result = json.loads(subprocess.check_output(["swaymsg", "-s", socket, "-r", command]))
            assert all(r["success"] for r in result), result
        if last.exists():
            sway("unbindsym " + last.read_text())
            last.unlink()
        pattern = r'o\.bind\("([^"]+)", "Cycle KeyJaya encoding", "([^"]+)"\)'
        for spec, command in re.findall(pattern, config.read_text()):
            *mods, key = spec.split(" + ")
            modifiers = {"SUPER":"Mod4", "ALT":"Mod1", "CTRL":"Ctrl", "SHIFT":"Shift"}
            chord = "+".join([*(modifiers[m] for m in mods), key.lower() if len(key) == 1 else key])
            sway(f"bindsym {chord} exec {command}")
            last.write_text(chord)
    elif "reload" not in sys.argv:
        raise ValueError(sys.argv)


class EncodingShortcut(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        self.env = desktop_fixture(dict(os.environ, XDG_CONFIG_HOME=str(self.home / ".config")), self.home)
        self.path = self.home / ".config/hypr/bindings.lua"

    def setup_key(self, *args, success=True):
        result = subprocess.run([helper, *args], env=self.env, text=True, capture_output=True, timeout=8)
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return result.stdout.strip()

    def test_fresh_rebind_restart_and_restore(self):
        self.assertEqual(self.setup_key("install-encoding-default"), DEFAULT)
        original = self.path.read_bytes()
        self.assertEqual(self.setup_key("set-encoding", "Alt+F10", "76"), "Alt+F10")
        self.assertNotIn(b"SHIFT + SUPER + K", self.path.read_bytes())
        self.assertEqual(self.setup_key("install-encoding-default"), "Alt+F10")
        self.assertEqual(self.setup_key("set-encoding", DEFAULT), DEFAULT)
        self.assertEqual(self.path.read_bytes(), original)
        self.path.write_text(BASE)
        self.assertEqual(self.setup_key("install-encoding-default"), "")
        self.assertEqual(self.path.read_text(), BASE)

    def test_conflicts_and_failed_reload(self):
        conflict = BASE + 'o.bind("ALT + code:76", "My shortcut", "my-app")\n'
        self.path.write_text(conflict)
        self.setup_key("install-encoding-default")
        original = self.path.read_bytes()
        self.setup_key("set-encoding", "Alt+F10", "76", success=False)
        self.assertEqual(self.path.read_bytes(), original)
        self.path.with_suffix(".invalid").touch()
        self.setup_key("set-encoding", "Super+F11", "95", success=False)
        self.assertEqual(self.path.read_bytes(), original)

    def test_default_taken_and_existing_personal_binding(self):
        line = f'o.bind("SUPER + SHIFT + K", "{LABEL}", "{self.home}/.local/bin/keyjaya-cycle-encoding")\n'
        self.path.write_text(BASE + line.replace(LABEL, "My shortcut"))
        before = self.path.read_bytes()
        self.assertEqual(self.setup_key("install-encoding-default"), "")
        self.assertEqual(self.path.read_bytes(), before)
        self.path.write_text(BASE + line)
        self.assertEqual(self.setup_key("install-encoding-default"), DEFAULT)
        self.assertEqual(self.path.read_text().count("o.bind("), 1)
        self.assertNotIn(".local/bin/keyjaya-cycle", self.path.read_text())

    def test_packaged_helper_adopts_a_managed_preview_binding(self):
        self.setup_key("set-encoding", "Alt+F10", "76")
        configured = self.path.read_text()
        installed = str(helper.with_name("keyjaya-cycle-encoding"))
        preview = str(self.home / ".local/bin/keyjaya-cycle-encoding")
        assert configured.count(installed) == 2
        self.path.write_text(configured.replace(installed, preview))
        self.assertEqual(self.setup_key("install-encoding-default"), "Alt+F10")
        self.assertEqual(self.path.read_text(), configured)

    def test_disable_releases_only_the_owned_binding(self):
        external = 'o.bind("SUPER + SHIFT + K", "Another app", "my-app")\n'
        self.path.write_text(BASE + external)
        self.setup_key("set-encoding", "Alt+F10", "76")
        with self.path.open("a") as stream:
            stream.write("-- added later\n")
        self.assertEqual(self.setup_key("disable-encoding"), "")
        self.assertEqual(self.path.read_text(), BASE + external + "-- added later\n")
        self.assertEqual(self.setup_key("disable-encoding"), "")
        self.assertEqual(self.setup_key("install-encoding-default"), "")
        self.setup_key("set-encoding", DEFAULT, success=False)
        self.assertEqual(self.setup_key("set-encoding", "Super+F11"), "Super+F11")
        self.assertIn(external, self.path.read_text())

    def test_opt_out_when_default_taken(self):
        self.path.write_text(BASE + 'o.bind("SUPER + SHIFT + K", "Another app", "my-app")\n')
        original = self.path.read_bytes()
        self.setup_key("disable-encoding")
        self.assertEqual(self.path.read_bytes(), original)
        self.path.write_text(BASE)  # The other app later releases the default.
        self.assertEqual(self.setup_key("install-encoding-default"), "")
        self.assertEqual(self.path.read_text(), BASE)
        self.assertEqual(self.setup_key("set-encoding", DEFAULT), DEFAULT)

    def test_disable_legacy_binding_and_rollback(self):
        legacy = f'o.bind("SUPER + SHIFT + K", "{LABEL}", "{self.home}/.local/bin/keyjaya-cycle-encoding")\n'
        self.path.write_text(BASE + legacy)
        self.setup_key("disable-encoding")
        self.assertEqual(self.path.read_text(), BASE)
        self.assertEqual(self.setup_key("install-encoding-default"), "")
        self.setup_key("set-encoding", DEFAULT)
        original = self.path.read_bytes()
        self.path.with_suffix(".invalid").touch()
        self.setup_key("disable-encoding", success=False)
        self.assertEqual(self.path.read_bytes(), original)

    def test_word_shortcut_conflict(self):
        control = self.home / ".config/keyjaya/control.json"
        control.parent.mkdir()
        control.write_text(json.dumps({"wordKey":"Ctrl+F9", "mode":"plain"}))
        self.setup_key("set-encoding", "Ctrl+F9", "75", success=False)
        self.assertEqual(self.path.read_text(), BASE)

    @unittest.skipUnless(shutil.which("Hyprland") and Path("/usr/share/omarchy/default/hypr/helpers.lua").exists(),
                         "Omarchy configuration checker unavailable")
    def test_omarchy_accepts_generated_bindings(self):
        config = self.path.with_name("hyprland.lua")
        config.write_text('dofile("/usr/share/omarchy/default/hypr/bootstrap.lua")\n'
                          'require("default.hypr.helpers")\nrequire("hypr.bindings")\n')
        env = dict(self.env, XDG_RUNTIME_DIR=str(self.home), OMARCHY_PATH="/usr/share/omarchy")
        for name in ("WAYLAND_DISPLAY", "DISPLAY", "DBUS_SESSION_BUS_ADDRESS", "SWAYSOCK"):
            env.pop(name, None)
        for args in (("install-encoding-default",), ("set-encoding", "Alt+F10", "76")):
            self.setup_key(*args)
            result = subprocess.run(["Hyprland", "--verify-config", "--config", config], env=env,
                                    capture_output=True, text=True, timeout=6, check=True)
            self.assertIn("config ok", result.stdout + result.stderr)


if __name__ == "__main__":
    if Path(sys.argv[0]).name == "hyprctl":
        hyprctl()
    else:
        helper = Path(sys.argv.pop(1)).resolve()
        unittest.main()
