"""End-of-document conversions in native multiline widgets and in Plain."""
import json
import os
from pathlib import Path
import runpy
import shlex
import shutil
import subprocess
import time


def run_editor_end(keys, tap, chord, arrows, expect, toolkit):
    # Begin with a genuinely empty field. No sentinel, space, or punctuation
    # follows either target when Ctrl or the backtick is pressed.
    keys("-d", "30", "Krishna")
    expect(text="Krishna", caret=7, selection="")
    tap("Control_L")
    expect(text="Kṛṣṇa", caret=5, selection="")
    keys("-k", "BackSpace")
    expect(text="Krishna", caret=7, selection="")
    chord("a")
    keys("-k", "BackSpace")
    expect(text="", caret=0, selection="")

    keys("s")
    keys("-k", "grave")
    expect(text="ṣ", caret=1, selection="")
    keys("-k", "BackSpace")
    expect(text="s", caret=1, selection="")

    # A one-character input remains unconverted until a separate Left Ctrl tap.
    chord("a")
    keys("K")
    expect(text="K", caret=1, selection="")
    tap("Control_L")
    expect(text="Kṛṣṇa", caret=5, selection="")
    keys("-k", "BackSpace")
    expect(text="K", caret=1, selection="")

    # A second paragraph starts its own surrounding-text window in Qt.
    keys("-k", "Return")
    keys("Krishna")
    expect(text="K\nKrishna", caret=9, selection="")
    tap("Control_L")
    expect(text="K\nKṛṣṇa", caret=7, selection="")
    keys("-k", "BackSpace")
    expect(text="K\nKrishna", caret=9, selection="")

    # QPlainTextEdit can report only its current paragraph, even for a native
    # selection stretching outside it. Choose the caret at a paragraph end
    # in *both* orientations; both ends have an otherwise convertible word.
    if toolkit == "qt":
        first, second = "One Krishna", "Two Rama"
        document = first + "\n" + second
        for anchor, caret in ((4, len(document)), (len(document), len(first))):
            chord("a")
            keys(first)
            keys("-k", "Return")
            keys(second)
            expect(text=document, caret=len(document), selection="")
            chord("Home")
            arrows("Right", anchor)
            arrows("Right" if caret > anchor else "Left", abs(caret-anchor), shift=True)
            lo, hi = sorted((anchor, caret))
            expect(text=document, caret=caret, selection=document[lo:hi])
            tap("Control_L")
            if os.environ.get("QT_IM_MODULE") == "keyjaya":
                replacement = document[lo:hi].replace("Krishna","Kṛṣṇa").replace("Rama","Rāma")
                expect(text=document[:lo]+replacement+document[hi:],caret=lo+len(replacement),selection="")
                keys("-k","BackSpace")
                expect(text=document)
            else:
                # A stock input module must never convert a truncated selection.
                keys("-k","BackSpace")
                expect(text=document[:lo]+document[hi:],caret=lo,selection="")


def run_plain(root, run, bg, keys, tap, chord, wait_for, wait_input_context):
    # Every file, app config and keyboard event belongs to the private seat.
    note = root / "untitled-test.txt"
    note.write_text("")
    os.environ["QT_QUICK_BACKEND"] = "software"
    os.environ["SWAYSOCK"] = str(wait_for(lambda: next(run.glob("sway-ipc*.sock"), None),
                                          "private Sway IPC socket"))
    # Start from the regular user selection with a stock Qt environment. A
    # test-only Qt plugin path selects the exact staged .so built for this run.
    prefix = os.environ.get("KEYJAYA_TEST_PREFIX")
    bin_dir = Path(prefix) / "bin" if prefix else Path(__file__).resolve().parents[1] / "packaging"
    setup = runpy.run_path(str(bin_dir / "keyjaya-setup-plain"))["setup"]
    setup(True, launcher=bin_dir / "keyjaya-plain")
    if shutil.which("omarchy-launch-editor"):
        # Same Plain selection as Super+Shift+N, using --inline to retain the
        # editor PID so the harness can validate its exact Qt plugin mapping.
        args = ["omarchy-launch-editor", "--inline", str(note)]
    else:
        desktop = Path(os.environ["XDG_DATA_HOME"]) / "applications/plain.desktop"
        command = next(line[5:] for line in desktop.read_text().splitlines() if line.startswith("Exec="))
        args = [str(note) if arg == "%f" else arg for arg in shlex.split(command)]
    bg("plain", ["env", "QT_IM_MODULE=fcitx", "QT_IM_MODULES=fcitx", *args])

    def focused_plain():
        def focused(node):
            if node.get("focused") and "plain" in str(node.get("app_id", "")).lower():
                return True
            return any(focused(child) for child in node.get("nodes", []) + node.get("floating_nodes", []))
        return focused(json.loads(subprocess.check_output(["swaymsg", "-t", "get_tree", "-r"])))

    wait_for(focused_plain, "Plain to focus the temporary document")
    wait_input_context("plain")
    for typed, key, result in (("Krishna", "Control_L", "Kṛṣṇa"), ("s", "grave", "ṣ"),
                               ("K", "Control_L", "Kṛṣṇa")):
        for undo in (False, True):
            chord("a")
            keys("-k", "BackSpace")
            keys("-d", "20", typed)
            if key == "Control_L":
                tap(key)
            else:
                keys("-k", key)
            if undo:
                # Saving first would cancel the KeyJaya undo.
                time.sleep(.15)
                keys("-k", "BackSpace")
            expected = typed if undo else result
            chord("s")
            wait_for(lambda: note.read_text().removesuffix("\n") == expected,
                     f"Plain to save {expected!r} at the end of a document")
    controls = Path(os.environ["XDG_CONFIG_HOME"])/"keyjaya/control.json"
    controls.parent.mkdir(exist_ok=True)
    controls.write_text(json.dumps(dict(version=1,mode="unicode",paused=False,wordKey="Ctrl+F9",letterKey="Alt+L")))
    for text, modifier, key, expected in (("raja","ctrl","F9","rāja"),("s","alt","l","ṣ")):
        chord("a"); keys("-d","20",text)
        keys("-M",modifier,"-k",key,"-m",modifier)
        chord("s")
        wait_for(lambda:note.read_text().removesuffix("\n")==expected,f"Plain to save {expected!r} with recorded shortcut")
