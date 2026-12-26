"""One-shot Word selection orchestration. No live windows, clipboard, or keystrokes."""
from contextlib import contextmanager
import io
import json
import sys
import tempfile
import os
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
PREFIX = Path(os.environ["KEYJAYA_TEST_PREFIX"]).resolve() if "KEYJAYA_TEST_PREFIX" in os.environ else None
if PREFIX and (PREFIX / "usr").is_dir():
    PREFIX /= "usr"
driver = runpy.run_path(str(PREFIX / "bin/keyjaya-word-selection" if PREFIX else ROOT / "packaging/keyjaya-word-selection"))
Refused = driver["Refused"]
LETTER = "Kåñëa "
URL = b"https://onedrive.live.com/an-explicit-fixture"
HTML = (b'<span class="TextRun SCXW123 BCX8" data-contrast="auto" lang="EN-US" style="font-family:ScaGoudy, sans-serif">'
        b'<span class="NormalTextRun SCXW123 BCX8">K</span></span>'
        b'<span class="EOP Selected SCXW123 BCX8" data-ccp-props="{}" style="font-family:ScaGoudy, sans-serif"> </span>')


class Tests(unittest.TestCase):
    def setUp(self):
        tmp=self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch.dict(os.environ,XDG_CONFIG_HOME=tmp))

    def test_paused_before_clipboard_or_focus(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_CONFIG_HOME=tmp):
            d=Path(tmp)/"keyjaya";d.mkdir()
            (d/"control.json").write_text(json.dumps({"version":1,"mode":"balaram","paused":True}))
            self.assertEqual(driver["selection_controls"](),("balaram",True))
            with self.assertRaisesRegex(Refused,"paused"):
                driver["execute"]("word",existing=True,focus_factory=lambda: self.fail("unexpected focus or clipboard access"))

    def perform(self, *, exists=False, inspect=False, raw=URL, plain=b"K ", html=HTML, fail_on=0, fresh=True, kind="word"):
        self.actions, self.checked = [], 0
        acts = self.actions
        class Focus:
            def check(s):
                self.checked += 1
                if self.checked == fail_on:
                    raise Refused("focus lost")
            def copy(s): acts.append("copy")
            def __enter__(s): return s
            def __exit__(s, *exc): pass

        class Offer:
            def send(s, b): acts.append(b)
            def line(s, state): acts.append(state)
            def read_fields(s, state, limits):
                acts.append(state)
                if not fresh:
                    raise Refused("no fresh selection")
                return (raw,) if state == b"SOURCE" else (html, plain)
            def publish(s, b): acts.append(("publish", b))

        @contextmanager
        def session(existing):
            acts.append(("existing", existing))
            yield Offer()

        def convert(action, html, plain):
            parser = PREFIX / "lib/keyjaya/clipboard.js" if PREFIX else ROOT / "word-addin/clipboard.js"
            return driver["convert"](action, html, plain, parser=parser)
        return driver["execute"](kind, existing=exists, inspect=inspect, focus_factory=Focus, session_factory=session, converter=convert)

    def test_desktop_launcher(self):
        check = driver["chromium_window"]
        self.assertTrue(check("chromium"))
        self.assertTrue(check("chrome-word.cloud.microsoft__-Default"))
        self.assertFalse(check("chrome-other.invalid__-Default"))
        self.assertFalse(check("foot"))

    def test_approved_origins(self):
        origin = driver["word_origin"]
        for host in driver["ALLOWED_HOSTS"]:
            self.assertTrue(origin(f"https://{host}:443/word?a=1".encode()))
        for u in [b"http://onedrive.live.com", b"https://onedrive.live.com.example.invalid", b"https://email.office.com",
                  b"https://user@onedrive.live.com", b"https://onedrive.live.com:123", b"https://onedrive.live.com\x00",
                  b"https://onedrive.live.com\\else", b"https://onedrive.live.com:%40", b"not a URL"]:
            self.assertFalse(origin(u), u)

    def test_convert_only_after_fresh_same_origin_selection(self):
        self.assertEqual(self.perform(), "balaram")
        self.assertEqual(self.actions, [("existing",False), b"ARM\n", b"ARMED", "copy", b"CAPTURE\n",
                                       b"SOURCE", b"READ\n", b"OFFER", ("publish",LETTER.encode())])
        self.assertGreaterEqual(self.checked, 4)

    def test_inspect_copy_never_writes_or_needs_focus(self):
        self.assertEqual(self.perform(inspect=True)["text"], LETTER)
        self.assertEqual(self.actions, [("existing",True), b"CAPTURE\n", b"SOURCE", b"READ\n", b"OFFER"])
        self.assertEqual(self.checked, 0)

    def test_existing_copy_explicit_still_requires_focus(self):
        self.perform(exists=True)
        self.assertNotIn("copy", self.actions)
        self.assertIn(("publish",LETTER.encode()), self.actions)
        self.assertGreaterEqual(self.checked,4)

    def test_errors_leave_clipboard_alone(self):
        for kwargs in ({"raw": b"https://unrelated.invalid/"}, {"fresh":False}, {"fail_on":1}, {"fail_on":2},
                       {"fail_on":4}, {"html":b"<p>K</p>"}, {"plain":b"other"},
                       {"plain":b"s", "html":b"<span style='font-family:ScaGoudy'>s</span>", "kind":"letter"}):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(Refused): self.perform(**kwargs)
                self.assertFalse(any(isinstance(v,tuple) and v[0]=="publish" for v in self.actions))
                if "raw" in kwargs: self.assertNotIn(b"READ\n", self.actions)

    def test_focus_switch_away_and_back_is_rejected(self):
        class Events:
            def __init__(self, data): self.data = data
            def recv(self, n):
                if not self.data: raise BlockingIOError()
                data, self.data = self.data, b""
                return data
        for historical, reject in [(b"activewindowv2>>abcd\n", False),
                                   (b"activewindowv2>>1234\nactivewindowv2>>abcd\n", True),
                                   (b"windowtitlev2>>abcd,New document\n", True),
                                   (b"closewindow>>abcd\n", True),
                                   (b"closewindow>>1234\n", False)]:
            with self.subTest(historical=historical):
                f = object.__new__(driver["Focus"])
                f.identity = ("0xabcd", 123, "chromium", "A document")
                f.events, f.buffer = Events(historical), b""
                with patch.dict(f.check.__globals__, {"window": lambda: f.identity}):
                    if reject:
                        with self.assertRaises(Refused): f.check()
                    else: f.check()

    def test_private_status_has_only_allowlisted_stage_and_result(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp):
            path = Path(tmp) / driver["STATUS_NAME"]
            driver["write_status"]("focus", "running")
            self.assertEqual(json.loads(path.read_bytes()), {"stage":"focus","result":"running"})
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            self.assertEqual(len(list(Path(tmp).iterdir())), 1)
            before = path.read_bytes()
            driver["write_status"]("a document title", "ready-balaram")
            driver["write_status"]("convert", "a copied word")
            self.assertEqual(path.read_bytes(), before)
            driver["write_status"]("publish", "ready-unicode")
            self.assertEqual(json.loads(path.read_bytes()), {"stage":"publish","result":"ready-unicode"})

    def test_notification_and_status_contain_format_only(self):
        main = driver["main"]
        def result(kind, *, progress, **flags):
            progress("focus")
            progress("publish")
            return "balaram"
        msgs = []
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp), \
                patch.object(sys, "argv", ["cmd","--from-copy","word"]), \
                patch.dict(main.__globals__, execute=result, message=msgs.append):
            main()
            self.assertEqual(json.loads((Path(tmp) / driver["STATUS_NAME"]).read_bytes()),
                             {"stage":"publish","result":"ready-balaram"})
            self.assertEqual(msgs, [driver["SUCCESS"]["balaram"]])
            self.assertIn("Ctrl+V", msgs[0])
            self.assertNotIn(LETTER.strip(), msgs[0])

    def test_refusal_records_fixed_stage_only_and_inspect_keeps_it(self):
        main = driver["main"]
        def result(kind, *, inspect, progress, **flags):
            progress("clipboard")
            if not inspect:
                raise Refused("No matching Word copy is available.")
            return {"original":"x","text":"y","font":"Sample","mode":"unicode"}
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, XDG_RUNTIME_DIR=tmp), \
                patch.dict(main.__globals__, execute=result, message=lambda text: None):
            with patch.object(sys, "argv", ["cmd","--from-copy","word"]), \
                    patch.object(sys,"stderr",io.StringIO()), self.assertRaises(SystemExit):
                main()
            path = Path(tmp) / driver["STATUS_NAME"]
            original = path.read_bytes()
            self.assertEqual(json.loads(original), {"stage":"clipboard","result":"refused"})
            with patch.object(sys, "argv", ["cmd","--inspect-copy","word"]), patch.object(sys,"stdout",io.StringIO()):
                main()
            self.assertEqual(path.read_bytes(), original)

    def test_publishes_only_plaintext(self):
        class Process:
            stdout = io.BytesIO(b"SET\n")
            stdin = io.BytesIO()
        offer = driver["Offer"](Process)
        offer.publish(LETTER.encode())
        self.assertEqual(Process.stdin.getvalue(), f"SET 0 {len(LETTER.encode())}\n".encode()+LETTER.encode())
        self.assertTrue(offer.published)


if __name__ == "__main__":
    unittest.main()
