"""Check normal Text Editor enable/disable under a disposable HOME."""
from pathlib import Path
import os
import runpy
import shlex
import tempfile
import unittest
from unittest.mock import patch

setup = runpy.run_path(str(Path(__file__).resolve().parents[1] /
                           "packaging/keyjaya-setup-plain"))["setup"]


class PlainSetup(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name) / "user home"
        self.data = self.home / "data"
        self.shim = self.data / "keyjaya/editor/plain"
        self.entry = self.data / "applications/plain.desktop"
        self.default = self.home / ".local/state/omarchy/defaults/editor"
        self.temp = Path(tmp.name)
        self.stock = self.temp / "stock.desktop"
        self.stock.write_text("[Desktop Entry]\nName=Text Editor\nExec=plain -- %f\nMimeType=text/plain;\n")
        for name in ("keyjaya-plain", "omarchy-launch-editor"):
            program = self.temp / name
            program.write_text("#!/bin/sh\n")
            program.chmod(0o755)
        self.addCleanup(patch.stopall)
        patch.dict(os.environ, HOME=str(self.home), XDG_DATA_HOME=str(self.data), PATH=str(self.temp)).start()

    def change(self, enable):
        setup(enable, launcher=self.temp / "keyjaya-plain", stock=self.stock)

    def test_enable_twice_and_restore_missing_default(self):
        for _ in range(2):
            self.change(True)
            self.assertEqual(self.default.read_text(), str(self.shim) + "\n")
            self.assertTrue(os.access(self.shim, os.X_OK))
            self.assertIn("Name=Text Editor", self.entry.read_text())
            cmd = next(line[5:] for line in self.entry.read_text().splitlines() if line.startswith("Exec="))
            self.assertEqual(shlex.split(cmd), [str(self.shim), "--", "%f"])
        self.change(False)
        self.assertFalse(self.default.exists())
        self.assertFalse(os.path.lexists(self.entry))
        self.assertFalse(self.shim.exists())

    def test_restore_explicit_plain_and_leave_other_choices_alone(self):
        self.default.parent.mkdir(parents=True)
        self.default.write_bytes(b"/usr/bin/plain")
        self.change(True)
        self.change(False)
        self.assertEqual(self.default.read_bytes(), b"/usr/bin/plain")
        self.default.write_text("nvim\n")
        self.change(True)
        self.assertEqual(self.default.read_text(), "nvim\n")
        self.default.write_text("code\n")
        self.change(False)
        self.assertEqual(self.default.read_text(), "code\n")

    def test_custom_desktop_preserved(self):
        self.entry.parent.mkdir(parents=True)
        self.entry.write_text("user override")
        with self.assertRaises(SystemExit):
            self.change(True)
        self.assertEqual(self.entry.read_text(), "user override")
        self.assertFalse(self.default.exists())
        self.change(False)
        self.assertEqual(self.entry.read_text(), "user override")


if __name__ == "__main__":
    unittest.main()
