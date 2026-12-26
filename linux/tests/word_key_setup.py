"""Test adding/removing the Word shortcuts without changing existing Omarchy bindings."""
from pathlib import Path
import runpy
import unittest

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/keyjaya-setup-word-keys"))
edit, keys = api["edit"], api["KEYS"]


class WordKeys(unittest.TestCase):
    def test_roundtrip(self):
        for old in (b"", b"-- my shortcuts", b"-- my shortcuts\r\n"):
            new = edit(old, True, [])
            self.assertIn(b"keyjaya-word-selection --from-copy word", new)
            self.assertIn(b"keyjaya-word-selection --from-copy letter", new)
            own = [{"key":k,"modmask":65,"description":v[0]} for k,v in keys.items()]
            self.assertEqual(edit(new, True, own), new)
            self.assertEqual(edit(new, False, own), old)

    def test_migrates_only_unmodified_old_block(self):
        baseline = b"-- pre-existing bindings\n"
        previous = baseline + api["block"](automatic=True)
        active = [{"key":k,"modmask":65,"description":v[0]} for k,v in keys.items()]
        self.assertEqual(edit(previous, True, active), baseline + api["block"]())
        self.assertEqual(edit(previous, False, active), baseline)
        with self.assertRaises(ValueError):
            edit(previous.replace(b"keyjaya-word-selection word", b"my-custom-command"), True, active)

    def test_conflicts(self):
        with self.assertRaises(ValueError):
            edit(b"", True, [{"key":"j","modmask":65,"description":"My shortcut"}])
        changed = edit(b"", True, []).replace(b"cycle", b"_cycle").replace(b"letter", b"note")
        with self.assertRaises(ValueError):
            edit(changed, False, [])

if __name__ == "__main__":
    unittest.main()
