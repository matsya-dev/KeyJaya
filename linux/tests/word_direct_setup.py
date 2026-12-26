"""Reversible one-extension changes for this system's Omarchy Chromium launcher."""
import os
from pathlib import Path
import runpy
import unittest
import tempfile
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch

api = runpy.run_path(str(Path(__file__).resolve().parents[1] / "packaging/keyjaya-setup-word-direct"))
adjust, ext = api["adjust"], api["EXT"]
flag = os.fsencode("--load-extension=" + ext)


class DirectSetup(unittest.TestCase):
    def test_empty_or_commented_flags(self):
        for old in (b"", b"# arbitrary", b"# arbitrary\n", b"# placed\r\n# contents\r\n",
                    b"# --load-extension=/ignore\n--enable-foo", b"--lang=en #foo\n"):
            enabled = adjust(old, True)
            self.assertEqual(adjust(enabled, True), enabled)
            self.assertIn(flag, enabled)
            self.assertEqual(adjust(enabled, False), old)

    def test_existing_extensions_and_quotes(self):
        for line in (b"--load-extension=/a,/b\n",
                     b"--load-extension='/folder with spaces,/b' --other-flag=hello\r\n",
                     b"--load-extension=/a\\ path,/b --next\n",
                     b'"--load-extension=/a path,/b"\n',
                     b"--load-extension=/old\n--other\n--load-extension=/a,/b"):
            enabled = adjust(line, True)
            self.assertEqual(adjust(enabled, False), line)
            before = [s for s in api["arguments"](os.fsdecode(line)) if s.startswith("--load-extension=")]
            after = [s for s in api["arguments"](os.fsdecode(enabled)) if s.startswith("--load-extension=")]
            self.assertEqual(after[:-1], before[:-1])
            self.assertEqual(after[-1], before[-1] + "," + ext)

    def test_preserve_other_edits_and_remove_exact_path(self):
        changed = adjust(b"--load-extension=/existing\n", True).replace(os.fsencode(ext), os.fsencode(ext + ",/new," + ext + "-extra"))
        output = adjust(changed, False)
        self.assertEqual(api["arguments"](os.fsdecode(output)), ["--load-extension=/existing,/new," + ext + "-extra"])
        self.assertEqual(adjust(b"# --disable-extensions\n", False), b"# --disable-extensions\n")

    def test_new_and_empty_files_remain_distinct(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            extdir = root / "extension"
            extdir.mkdir()
            (extdir / "manifest.json").write_text('{"manifest_version":3}')
            configure = api["configure"]
            config = root / "settings/chromium-flags.conf"
            with patch.dict(configure.__globals__, {"EXT":str(extdir)}), redirect_stdout(StringIO()):
                configure("enable", config)
                self.assertIn(str(extdir).encode(), config.read_bytes())
                configure("disable", config)
                self.assertFalse(config.exists())
                config.touch()
                configure("enable", config)
                configure("disable", config)
                self.assertEqual(config.read_bytes(), b"")
                configure("enable", config)
                config.write_bytes(config.read_bytes() + b"--user-setting\n")
                configure("disable", config)
                self.assertEqual(config.read_bytes(), b"--user-setting\n")

    def test_respect_restrictions_and_env(self):
        for old, env in [(b"--disable-extensions\n", ""), (b"--disable-extensions-except=/other\n", ""),
                         (b"", "--load-extension=/override"), (b"", "--disable-extensions-except=/other")]:
            with self.assertRaises(ValueError):
                adjust(old, True, env)
        self.assertIn(flag, adjust(("--disable-extensions-except=/other," + ext + "\n").encode(), True))

if __name__ == "__main__":
    unittest.main()
