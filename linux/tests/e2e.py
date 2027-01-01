"""Exercise the actual Fcitx GTK4 / Qt6 modules in a private headless Sway seat."""
import argparse
import contextlib
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time

from passage_regressions import ROMAN, LEGACY
from composer_cases import run_composer
from control_cases import run_control_cases
from editor_cases import run_editor_end, run_plain
from shortcut_cases import run_shortcut_cases
from scripture_cases import UNICODE_REFERENCES, run_scripture_cases
from terminal_cases import run_terminal

WORD_FILES = ("conversion.dat", "conversion.idx", "cycle.dat", "cycle.idx",
              "sanskrit-morphology.dat", "sanskrit-morphology.idx", "english.hash", "common-aliases.tsv",
              "english-corrections.idx", "english-corrections.dat", "contractions.hash", "book-compounds.tsv", "bbt-roman-names.tsv",
              "scripture.idx", "scripture.dat")


def wait_for(check, description, timeout=8):
    last = None
    start = time.monotonic()
    while time.monotonic() - start < timeout:
        last = check()
        if last:
            return last
        time.sleep(0.04)
    raise AssertionError(f"Timed out waiting for {description}")


def session(build, toolkit, root, suite, experimental):
    run = root / "run"
    state = root / "field.json"
    children = {}

    @contextlib.contextmanager
    def background(name, argv):
        with (root / (name + ".log")).open("w+") as log:
            proc = sp.Popen(argv, stdout=log, stderr=sp.STDOUT)
            children[name] = proc
            try:
                yield proc
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=2)
                except sp.TimeoutExpired:
                    proc.kill()
                    proc.wait()
                children.pop(name, None)

    def check_alive():
        for name, proc in children.items():
            if proc.poll() is not None:
                raise RuntimeError(f"{name} exited with {proc.returncode}")

    def snapshot():
        check_alive()
        return json.loads(state.read_text()) if state.exists() else {}

    def expect(**fields):
        def matches():
            current = snapshot()
            return all(current.get(k) == v for k, v in fields.items())
        wait_for(matches, fields)

    def wait_text(predicate, description):
        def matches():
            text = snapshot().get("text")
            return text if text is not None and predicate(text) else None
        return wait_for(matches, description)

    def change_character(offset):
        # Ask the widget itself to replace the specified character with '#'.
        # No Fcitx or keyboard event is involved in this edit.
        command = state.with_name(state.name + ".edit")
        tmp = command.with_suffix(".tmp-edit")
        tmp.write_text(str(offset))
        tmp.replace(command)

    def keys(*args):
        sp.run(["wtype", *args], check=True, timeout=3)

    def tap(key):
        keys("-P", key, "-M", "ctrl", "-s", "45", "-p", key, "-m", "ctrl")

    def chord(key):
        # wtype separates physical Control_L events from the modifier mask.
        # Deliver both so the IM sees the tap candidate and the toolkit sees Ctrl+C.
        keys("-P", "Control_L", "-M", "ctrl", "-s", "25", "-k", key,
             "-s", "25", "-p", "Control_L", "-m", "ctrl")

    def clipboard():
        read = sp.run(["wl-paste", "--no-newline"], capture_output=True, timeout=2)
        return read.stdout.decode() if read.returncode == 0 else None

    config = root / "sway.conf"
    config.write_text("xwayland disable\noutput HEADLESS-1 mode 1024x768\n")
    probe = build / "tests" / "clients" / f"keyjaya-{toolkit}-probe"

    with contextlib.ExitStack() as stack:
        bg = lambda name, argv: stack.enter_context(background(name, argv))
        bg("sway", ["sway", "-c", str(config)])
        def socket():
            check_alive()
            return next((p.name for p in run.glob("wayland-*") if p.is_socket()), None)
        os.environ["WAYLAND_DISPLAY"] = wait_for(socket, "private Wayland socket")
        if toolkit in ("foot", "ghostty", "chatgpt"):
            sway_socket = wait_for(lambda: next(run.glob("sway-ipc.*.sock"), None), "private Sway IPC")
            os.environ["SWAYSOCK"] = str(sway_socket)
        # Keep a virtual keyboard on this otherwise device-free seat while the
        # short-lived wtype senders come and go.
        bg("keyboard", ["wtype", "-s", "85000"])
        modules = "keyboard,dbus,dbusfrontend,keyjaya"
        trace = "key_trace=5"
        if toolkit in ("foot", "ghostty", "chatgpt"):
            modules += ",wayland,waylandim"
            trace += ",wayland=5"  # Inspect the private seat's preedit, before pressing Enter.
        bg("fcitx", ["fcitx5", "-D", "-k", "--disable", "all",
                     "--enable", modules, "--verbose", trace])
        wait_for(lambda: sp.run(["fcitx5-remote", "--check"], capture_output=True,
                                timeout=2).returncode == 0, "private Fcitx")
        if prefix := os.environ.get("KEYJAYA_TEST_PREFIX"):
            # Stock modules come from the host. Prove KeyJaya and its data
            # came from the extracted package, even if a live install exists.
            prefix = Path(prefix)
            files = [prefix / "lib/fcitx5/libkeyjaya.so"]
            files.extend(prefix / "share/fcitx5/keyjaya" / name for name in WORD_FILES)
            maps = Path(f"/proc/{children['fcitx'].pid}/maps")
            def using_install():
                mappings = maps.read_text()
                return all(f" {f.resolve()}\n" in mappings for f in files)
            wait_for(using_install, f"Fcitx to load the installed addon and word tables in {prefix}")
        def start_editor(name, argv):
            proc = bg(name, argv)
            if toolkit == "qt" and os.environ["QT_IM_MODULE"] == "keyjaya":
                module = (Path(os.environ["QT_PLUGIN_PATH"]) / "platforminputcontexts" /
                          "libkeyjayaplatforminputcontextplugin.so").resolve()
                maps = Path(f"/proc/{proc.pid}/maps")
                wait_for(lambda: f" {module}\n" in maps.read_text(),
                         f"{name} to load the tested Qt module from {module}")
            return proc

        def wait_input_context(program):
            # Widget focus can precede Fcitx's asynchronous D-Bus connection.
            # Observe a harmless modifier down and up through the private IC;
            # it leaves no document contents or KeyJaya undo history.
            fcitx_log = root / "fcitx.log"
            start = fcitx_log.stat().st_size
            def round_trip():
                with fcitx_log.open("rb") as log:
                    log.seek(start)
                    lines = log.read().decode(errors="replace").splitlines()
                events = [line for line in lines if "Shift_R" in line and
                          (line.endswith("program: " + program) or
                           (toolkit == "gtk" and line.endswith("program: ")))]
                if all(any(f"Release:{release} " in e for e in events) for release in (0, 1)):
                    return True
                keys("-P", "Shift_R", "-s", "20", "-p", "Shift_R")
                return False
            wait_for(round_trip, f"{program} to send a complete key tap to Fcitx")

        if toolkit == "chatgpt":
            run_composer(root, bg, keys, tap, chord, wait_for)
            return
        if toolkit in ("foot", "ghostty"):
            try:
                run_terminal(build, root, suite, bg, keys, tap, chord, wait_for, wait_input_context,
                             ghostty=os.environ.get("KEYJAYA_TEST_GHOSTTY"))
            finally:
                for sock in run.glob("keyjaya-*/codex-*/tmux"):
                    sp.run(["tmux", "-S", str(sock), "kill-server"], capture_output=True)
            return
        if suite == "plain":
            run_plain(root, run, start_editor, keys, tap, chord, wait_for, wait_input_context)
            print("PASS Plain: word, letter, and short-trigger conversions at document end, and undo",
                  flush=True)
            return
        start_editor("probe", [str(probe), str(state), *(["--multiline"] if suite == "editor-end" else [])])
        expect(focused=True, text="")
        def replace_field(text):
            chord("a")
            keys("-d", "12", text)
            expect(text=text, caret=len(text), selection="")

        def arrows(key, n, shift=False):
            args = ["-M", "shift"] if shift else []
            for _ in range(n):
                args.extend(("-k", key))
            if shift:
                args.extend(("-m", "shift"))
            if args:
                keys(*args)

        def position(text, n):
            keys("-k", "Home")
            arrows("Right", n)
            expect(text=text, caret=n, selection="")

        def select(text, anchor, caret):
            position(text, anchor)
            arrows("Right" if caret > anchor else "Left", abs(caret-anchor), shift=True)
            lo, hi = sorted((anchor, caret))
            expect(text=text, selection=text[lo:hi])

        if suite == "passages":
            def passage_mode(mode):
                config = Path(os.environ["XDG_CONFIG_HOME"]) / "keyjaya" / "control.json"
                config.parent.mkdir(exist_ok=True)
                tmp = config.with_suffix(".tmp")
                tmp.write_text(json.dumps(dict(version=1,mode=mode,paused=False,wordKey="ControlLeft",letterKey="Backquote")))
                tmp.replace(config)
            for original, output, mode in (("Çré Kåñëa — raja!", "Śrī Kṛṣṇa — rāja!", "unicode"),
                                           ("Śrī Kṛṣṇa — rāṃa!", "Çré Kåñëa — räàa!", "balaram"),
                                           ("K and rāja", "Krsna and raja", "plain"),
                                           ("Krishna, rāja and räja", "Kṛṣṇa, rāja and rāja", "auto")):
                passage_mode(mode)
                prefix, suffix = "Before [", "] after"
                source = prefix + original + suffix
                for backspace in (True, False):
                    replace_field(source)
                    select(source, len(prefix + original), len(prefix))
                    chord("c")
                    expect(text=source,selection=original)
                    assert clipboard()==original
                    tap("Control_L")
                    expect(text=prefix + output + suffix, selection="", caret=len(prefix + output))
                    if backspace:
                        keys("-k", "BackSpace")
                    else:
                        chord("z")
                    expect(text=source)
            def paste(text):
                sp.run(["wl-copy", "--", text], check=True, stdout=sp.DEVNULL, stderr=sp.DEVNULL)
                chord("a")
                chord("v")
                expect(text=text, selection="")

            passage_mode("unicode")
            for source, wanted in [*ROMAN, LEGACY]:
                paste(source)
                chord("a")
                tap("Control_L")
                expect(text=wanted, caret=len(wanted), selection="")
                keys("-k", "BackSpace")
                expect(text=source)
                paste(wanted)
                chord("a")
                tap("Control_L")
                expect(text=wanted, selection=wanted)
                paste(wanted + " raja")
                chord("a")
                tap("Control_L")
                expect(text=wanted + " rāja", selection="", caret=len(wanted) + 5)

            for source, first in (("Gita","Gītā"),("Radhe","Rādhe"),("das","dās"),
                                  ("Vasistha","Vasiṣṭha"),("gurukula","gurukula")):
                paste(source)
                tap("Control_L")
                expect(text=first)
                if first == source:
                    tap("Control_L")
                    expect(text="gurukūla")
                keys("-k", "BackSpace")
                expect(text=source)
            if toolkit == "gtk" or os.environ["QT_IM_MODULE"] == "keyjaya":
                state = root / "passages-multiline.json"
                start_editor("multiline", [str(probe), str(state), "--multiline"])
                expect(focused=True, text="")
                for original, output, mode in (("Çré Kåñëa\nräja!", "Śrī Kṛṣṇa\nrāja!", "unicode"),
                                              ("Śrī Kṛṣṇa\nrāṃa!", "Çré Kåñëa\nräàa!", "balaram")):
                    passage_mode(mode)
                    source = prefix + original + suffix
                    for backwards in (False, True):
                        chord("a")
                        first, last = source.split("\n")
                        keys(first)
                        keys("-k", "Return")
                        keys(last)
                        expect(text=source)
                        chord("Home")
                        arrows("Right", len(prefix + original) if backwards else len(prefix))
                        arrows("Left" if backwards else "Right", len(original), shift=True)
                        expect(selection=original)
                        tap("Control_L")
                        expect(text=prefix + output + suffix, caret=len(prefix + output), selection="")
                        if backwards:
                            chord("z")
                        else:
                            keys("-k", "BackSpace")
                        expect(text=source)
                passage_mode("unicode")
                source = "\n".join(row[0] for row in ROMAN[3:5])
                wanted = "\n".join(row[1] for row in ROMAN[3:5])
                paste(source)
                chord("a")
                tap("Control_L")
                expect(text=wanted, selection="", caret=len(wanted))
                keys("-k", "BackSpace")
                expect(text=source)
            if toolkit == "qt" and os.environ["QT_IM_MODULE"] == "keyjaya":
                passage_mode("auto")
                state = root / "passage-fonts.json"
                start_editor("mixed-fonts",[str(probe),str(state),"--passage-fonts"])
                source = "raja K / räja raja K / rāja"
                expect(focused=True,selection=source)
                wait_input_context(probe.name)
                tap("Control_L")
                result = "räja Kåñëa / räja rāja Kṛṣṇa / rāja"
                expect(text=result,selection="",caret=len(result),italic="rāja Kṛṣṇa / rāja")
                keys("-k","BackSpace")
                expect(text=source,italic="raja K / rāja")
                passage_mode("balaram")
                state = root / "mixed-prose.json"
                start_editor("mixed-prose",[str(probe),str(state),"--mixed-prose"])
                source = "José vis-à-vis déjà vu raja"
                expect(focused=True,selection=source)
                wait_input_context(probe.name)
                tap("Control_L")
                expect(text="José vis-à-vis déjà vu räja",legacy="   vu räja")
                keys("-k","BackSpace")
                expect(text=source,legacy="")
            print(f"PASS {toolkit}: both passage encodings, immediate Backspace and Ctrl+Z")
            return

        if suite == "references":
            for ref, passage in UNICODE_REFERENCES:
                replace_field(ref)
                tap("Control_L")
                expect(text=passage, caret=len(passage), selection="")
                keys("-k", "BackSpace")
                expect(text=ref, caret=len(ref), selection="")

            state = root / "formatted.json"
            bg("formatted", [str(probe), str(state), "--formatted"])
            prefix, suffix = "See ", " (note)"
            def check(value):
                expect(focused=True, text=prefix + value + suffix, caret=len(prefix + value),
                       selection="", italic="(note)")
            check("")
            wait_input_context(probe.name)
            for ref, passage in UNICODE_REFERENCES:
                keys(ref)
                check(ref)
                tap("Control_L")
                check(passage)
                keys("-k", "BackSpace")
                check(ref)
                tap("Control_L")
                check(passage)
                keys(" and")
                check(passage + " and")
                keys("-k", "BackSpace")
                check(passage + " an")
                keys(" ")
                prefix += passage + " an "
            return
        if suite == "controls":
            run_control_cases(build,keys,tap,expect,replace_field,position)
            print(f"PASS {toolkit}: live encoding, pause and shortcut settings",flush=True)
            return

        if suite == "editor-end":
            wait_input_context(probe.name)
            run_editor_end(keys, tap, chord, arrows, expect, toolkit)
            print(f"PASS {toolkit}: end-of-document word, letter, and short-trigger conversions and undo",
                  flush=True)
            return

        if suite == "scripture":
            for multiline in (False, True):
                if multiline:
                    state = root / "multiline.json"
                    bg("multiline", [str(probe), str(state), "--multiline"])
                    expect(focused=True, text="")
                run_scripture_cases(keys, tap, expect, replace_field, position, select,
                                    multiline, toolkit, wait_text, change_character)
            print(f"PASS {toolkit}: scripture verses, translations, ranges, citations,"
                  " Backspace undo, and invalid references", flush=True)
            return

        if suite == "shortcuts":
            def expect_copy(text):
                wait_for(lambda: clipboard() == text, f"native copy of {text!r}")
            run_shortcut_cases(keys, tap, chord, expect, replace_field, position, select,
                               expect_copy, experimental)
            # Exercise the multiline widgets with a caret inside a paragraph
            # whose full range is reported by both input modules.
            state = root / "multiline.json"
            bg("multiline", [str(probe), str(state), "--multiline"])
            expect(focused=True, text="")
            replace_field("this SP.")
            position("this SP.", 3)
            keys("-k", "grave")
            expect(text="thīs SP.", caret=3)
            keys("-k", "BackSpace")
            expect(text="this SP.", caret=3)
            position("this SP.", 7)
            tap("Control_L")
            expect(text="this Śrīla Prabhupāda.", caret=len("this Śrīla Prabhupāda"))
            keys("-k", "BackSpace")
            expect(text="this SP.", caret=7)
            replace_field("before K.")
            position("before K.", len("before K"))
            tap("Control_L")
            expect(text="before Kṛṣṇa.", caret=len("before Kṛṣṇa"))
            keys("-k", "BackSpace")
            expect(text="before K.", caret=len("before K"))
            print(f"PASS {toolkit}: backtick cycles, short triggers, native Ctrl chords, literal input, and undo", flush=True)
            return

        keys("-d", "30", "Krishna")
        expect(text="Krishna", caret=7, selection="")
        chord("c")
        # A following printable key witnesses completion of the shortcut and
        # catches an erroneous conversion even with no selected text.
        keys(".")
        expect(text="Krishna.")
        keys("-k", "BackSpace")
        expect(text="Krishna", caret=7)
        tap("Control_L")
        expect(text="Kṛṣṇa", caret=5, selection="")

        # Start with a different clipboard owner/content to exclude stale reads.
        bg("clipboard-seed", ["wl-copy", "--foreground", "KeyJaya clipboard sentinel"])
        wait_for(lambda: clipboard() == "KeyJaya clipboard sentinel", "seeded clipboard")
        chord("a")
        expect(text="Kṛṣṇa", selection="Kṛṣṇa")
        chord("c")
        wait_for(lambda: clipboard() == "Kṛṣṇa", "native copy of the selected text")
        # wl-copy exits normally after the widget claims the selection.
        children.pop("clipboard-seed", None)
        expect(text="Kṛṣṇa", selection="Kṛṣṇa")
        replace_field("sastra")
        tap("Control_L")
        expect(text="śāstra", caret=6, selection="")

        replace_field("prefix darsana")
        tap("Control_L")
        expect(text="prefix darśana", caret=14, selection="")

        # This word is outside the curated vocabulary. Its first and second
        # spellings exercise the indexed lexicon and morphology tables.
        replace_field("Adhoksaja")
        for spelling in ("Adhokṣaja", "Adhokṣajā", "Adhoksaja"):
            tap("Control_L")
            expect(text=spelling, caret=len(spelling), selection="")

        # Identical adjacent words exercise location tracking. Cycle in the
        # first one with untouched text on either side, then start on the next.
        replace_field("word Rama Rama")
        for _ in range(5):
            keys("-k", "Left")
        expect(text="word Rama Rama", caret=9, selection="")
        for spelling in ("Rāma", "Ramā", "Rāmā", "Rama", "Rāma"):
            tap("Control_L")
            expect(text=f"word {spelling} Rama", caret=9, selection="")
        keys("-k", "End")
        expect(text="word Rāma Rama", caret=14)
        tap("Control_L")
        expect(text="word Rāma Rāma", caret=14, selection="")
        tap("Control_L")
        expect(text="word Rāma Ramā", caret=14, selection="")

        for unchanged in ("qzxvunknown", "the"):
            replace_field(unchanged)
            tap("Control_L")
            keys(".")
            expect(text=unchanged + ".", caret=len(unchanged) + 1, selection="")
        source = "Krishna and Krishna!"
        replace_field(source)
        position(source, source.rindex("Krishna") + 2)
        tap("Control_L")
        expect(text="Krishna and Kṛṣṇa!", caret=len("Krishna and Kṛṣṇa"), selection="")
        keys("-k", "BackSpace")
        expect(text=source, selection="")

        # One undo after multiple taps restores the original typed spelling.
        replace_field("Rama")
        for spelling in ("Rāma", "Ramā", "Rāmā"):
            tap("Control_L")
            expect(text=spelling, caret=4)
        keys("-k", "BackSpace")
        expect(text="Rama", caret=4)
        keys("-k", "BackSpace")
        expect(text="Ram", caret=3)

        passage = "Rama,  the Krishna 24 / sastra and Govardhana"
        converted = "Rāma,  the Kṛṣṇa 24 / śāstra and Govardhana"
        before, after = "Śrī | ", " | Krishna"
        source = before + passage + after
        for reverse in (False, True):
            replace_field(source)
            lo, hi = len(before), len(before + passage)
            select(source, hi if reverse else lo, lo if reverse else hi)
            tap("Control_L")
            expect(text=before + converted + after, selection="", caret=len(before + converted))
            keys("-k", "BackSpace")
            expect(text=source)

        # A whole-word selection starts the same spelling cycle as a caret.
        replace_field("Rama and Rama.")
        select("Rama and Rama.", 13, 9)
        for spelling in ("Rāma", "Ramā"):
            tap("Control_L")
            expect(text="Rama and " + spelling + ".", caret=13, selection="")
        keys("-k", "BackSpace")
        expect(text="Rama and Rama.", caret=13)

        # Once a cycle is already back at its original, Backspace is native.
        replace_field("Rama")
        for spelling in ("Rāma", "Ramā", "Rāmā", "Rama"):
            tap("Control_L")
            expect(text=spelling)
        keys("-k", "BackSpace")
        expect(text="Ram")

        # A selected prefix of an unselected longer word is not a whole word.
        replace_field("RamaSuffix")
        select("RamaSuffix", 0, 4)
        tap("Control_L")
        keys("-k", "BackSpace")
        expect(text="Suffix", caret=0, selection="")

        # Returning to the same text/caret by navigating must not revive undo.
        replace_field("Krishna")
        tap("Control_L")
        expect(text="Kṛṣṇa", caret=5)
        keys("-k", "Left", "-k", "Right", "-k", "BackSpace")
        expect(text="Kṛṣṇ", caret=4)

        # Returning to the same text by typing and erasing also expires undo.
        replace_field("Rama")
        tap("Control_L")
        expect(text="Rāma", caret=4)
        keys("x")
        expect(text="Rāmax")
        keys("-k", "BackSpace")
        expect(text="Rāma")
        keys("-k", "BackSpace")
        expect(text="Rām")

        # Switch focus away and back while the converted spelling is still
        # visible. The next Backspace must belong to the native editor.
        replace_field("Krishna")
        tap("Control_L")
        expect(text="Kṛṣṇa", caret=5)
        other_state = root / "other-field.json"
        with background("other-field", [str(probe), str(other_state)]):
            wait_for(lambda: other_state.exists() and json.loads(
                other_state.read_text()).get("focused"), "second editor to own focus")
            expect(focused=False)
        expect(focused=True, text="Kṛṣṇa", caret=5)
        keys("-k", "BackSpace")
        expect(text="Kṛṣṇ")
        # Some multiline IM clients expose just one paragraph even when the
        # active selection crosses several. Exercise the real widget query.
        state = root / "multiline.json"
        bg("multiline", [str(probe), str(state), "--multiline"])
        expect(focused=True, text="")
        left, right = "One Rama here", "Krishna now"
        document = left + "\n" + right
        keys(left)
        keys("-k", "Return")
        keys(right)
        expect(text=document)

        def multiline_select(anchor, caret):
            chord("Home")
            arrows("Right", anchor)
            arrows("Right" if caret > anchor else "Left", abs(caret-anchor), shift=True)
            start, end = sorted((anchor, caret))
            expect(text=document, selection=document[start:end])

        # A range away from either paragraph edge works on both toolkits.
        multiline_select(4, 8)
        tap("Control_L")
        expect(text=document.replace("Rama", "Rāma"), selection="")
        keys("-k", "BackSpace")
        expect(text=document)
        lo, hi = 4, len(left) + 1 + len("Krishna")
        for anchor, caret in ((lo, hi), (hi, lo)):
            multiline_select(anchor, caret)
            tap("Control_L")
            if toolkit == "gtk":
                expect(text="One Rāma here\nKṛṣṇa now", selection="")
                keys("-k", "BackSpace")
                expect(text=document)
            else:
                # Copy confirms that the selection survived the Ctrl tap and
                # that the original cross-paragraph text was left in place.
                chord("c")
                wait_for(lambda: clipboard() == document[lo:hi], "unchanged multiline selection")
                expect(text=document, selection=document[lo:hi])
        print(f"PASS {toolkit}: caret and selected-text conversion, guarded Backspace undo,"
              " dictionary cycles and native Ctrl+C", flush=True)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("build", type=Path)
    p.add_argument("toolkit", choices=("gtk", "qt", "foot", "ghostty", "chatgpt"))
    p.add_argument("--ghostty", type=Path, help="path to the dedicated Ghostty executable")
    p.add_argument("--suite", choices=("editing", "shortcuts", "controls", "passages", "references", "scripture", "editor-end", "plain",
                                      "terminal", "bash", "codex", "typasya"), default="editing")
    p.add_argument("--experimental", action="store_true", help="test the opt-in experimental build")
    p.add_argument("--qt-editor", action="store_true", help="use the KeyJaya Qt input module")
    p.add_argument("--session", type=Path, help=argparse.SUPPRESS)
    opts = p.parse_args()
    build = opts.build.resolve()
    if (opts.toolkit in ("foot", "ghostty")) != (opts.suite in ("terminal", "bash", "codex", "typasya")):
        p.error("Choose a terminal for terminal test suites")
    if opts.toolkit == "ghostty" and opts.suite != "codex":
        p.error("The dedicated Ghostty launcher runs Codex")
    if opts.qt_editor and opts.toolkit != "qt":
        p.error("--qt-editor applies only to Qt")
    if opts.suite == "plain" and (opts.toolkit != "qt" or not shutil.which("plain")):
        p.error("Plain requires the installed Qt Plain editor")
    if opts.session:
        session(build, opts.toolkit, opts.session, opts.suite, opts.experimental)
        return
    for binary in ("sway", "dbus-run-session", "wtype", "fcitx5", "fcitx5-remote",
                   "wl-copy", "wl-paste"):
        if not shutil.which(binary):
            raise SystemExit(f"Missing required test program: {binary}")

    with tempfile.TemporaryDirectory(prefix="keyjaya-") as tmp:
        root = Path(tmp)
        for name in ("home", "run", "config", "cache", "data", "state", "stage"):
            (root / name).mkdir(mode=0o700)
        stage = root / "stage"
        prefix = os.environ.get("KEYJAYA_TEST_PREFIX")
        if prefix:
            if opts.experimental:
                p.error("KEYJAYA_TEST_PREFIX tests the release package")
            prefix = Path(prefix).resolve()
            if (prefix / "usr").is_dir():
                prefix = prefix / "usr"  # A package extraction or DESTDIR.
            share, addons = prefix / "share", prefix / "lib/fcitx5"
            required = [addons / "libkeyjaya.so", share / "fcitx5/addon/keyjaya.conf"]
            required.extend(share / "fcitx5/keyjaya" / name for name in WORD_FILES)
            for path in required:
                if not path.is_file():
                    raise SystemExit(f"Missing release artifact: {path}")
        else:
            # Do not run cmake --install in parallel tests: it writes a shared
            # install manifest. Share the immutable data needed by this build.
            src = Path(__file__).resolve().parents[1]
            share = addons = stage
            (stage / "fcitx5/addon").mkdir(parents=True)
            shutil.copy(src / "addon/keyjaya.conf", stage / "fcitx5/addon/")
            shutil.copy(build / "addon/libkeyjaya.so", stage)
            pack = stage / "fcitx5/keyjaya"
            pack.mkdir()
            for name in WORD_FILES:
                (pack / name).symlink_to(src / "data/upstream" / name)
        env = dict(PATH=os.environ["PATH"], LANG="C.UTF-8", HOME=str(root / "home"),
                   XDG_RUNTIME_DIR=str(root / "run"), XDG_CONFIG_HOME=str(root / "config"),
                   XDG_CACHE_HOME=str(root / "cache"), XDG_STATE_HOME=str(root / "state"),
                   XDG_DATA_HOME=str(root / "data"), XDG_DATA_DIRS=f"{share}:/usr/share",
                   FCITX_ADDON_DIRS=f"{addons}:/usr/lib/fcitx5", GTK_IM_MODULE="fcitx",
                   QT_IM_MODULE="fcitx",
                   GDK_BACKEND="wayland", GSK_RENDERER="cairo",
                   GTK_A11Y="none", QT_QPA_PLATFORM="wayland", XDG_SESSION_TYPE="wayland",
                   WLR_BACKENDS="headless", WLR_RENDERER="pixman", WLR_LIBINPUT_NO_DEVICES="1")
        if prefix:
            env["KEYJAYA_TEST_PREFIX"] = str(prefix)
        if opts.toolkit == "ghostty":
            ghostty = opts.ghostty or shutil.which("ghostty")
            if not ghostty:
                p.error("Provide --ghostty PATH")
            binary = Path(ghostty).resolve()
            share = binary.parents[1] / "share"
            env.update(KEYJAYA_TEST_GHOSTTY=str(binary), GHOSTTY_RESOURCES_DIR=str(share / "ghostty"),
                       TERMINFO_DIRS=f"{share}/terminfo:/usr/share/terminfo", LIBGL_ALWAYS_SOFTWARE="1",
                       GSK_RENDERER="gl")
        if opts.experimental or opts.qt_editor:
            plugins = prefix / "lib/qt6/plugins" if prefix else build / "qt/plugins"
            module = plugins / "platforminputcontexts/libkeyjayaplatforminputcontextplugin.so"
            if not module.is_file():
                raise SystemExit(f"Missing Qt editor module: {module}")
            env.update(QT_PLUGIN_PATH=str(plugins), QT_IM_MODULE="keyjaya")
        # This private bus needs no activatable desktop services. Omitting
        # servicedirs also keeps portal helpers out of the headless session.
        bus = root / "session.conf"
        bus.write_text("""<busconfig>
  <type>session</type><listen>unix:tmpdir=/tmp</listen>
  <policy context="default">
    <allow own="*"/><allow send_destination="*"/><allow receive_sender="*"/>
  </policy>
</busconfig>""")
        status = sp.run(["dbus-run-session", f"--config-file={bus}", "--",
                         sys.executable, __file__, str(build),
                         opts.toolkit, "--suite", opts.suite, "--session", tmp,
                         *(["--experimental"] if opts.experimental else []),
                         *(["--qt-editor"] if opts.qt_editor else [])], env=env).returncode
        if status:
            for file in sorted(root.glob("*.log")) + sorted(root.glob("*.json")):
                print(f"--- {file.name} ---", file=sys.stderr)
                print(file.read_text(errors="replace")[-9000:], file=sys.stderr)
            raise SystemExit(status)


if __name__ == "__main__":
    main()
