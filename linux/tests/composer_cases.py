"""Exercise native Wayland input in a disposable Chromium-based chat composer."""
import json
from pathlib import Path
import subprocess as sp
import time


def run_composer(root, bg, keys, tap, chord, wait_for):
    fixture = Path(__file__).with_name("composer_fixture.html").resolve().as_uri()
    bg("composer", [
        "chromium", "--ozone-platform=wayland", "--enable-wayland-ime",
        "--wayland-text-input-version=3", "--no-first-run", "--no-default-browser-check",
        "--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND",
        "--disable-gpu", "--user-data-dir=" + str(root / "profile"), "--class=chatgpt", fixture,
    ])

    def state():
        nodes = [json.loads(sp.check_output(["swaymsg", "-rt", "get_tree"]))]
        while nodes:
            window = nodes.pop()
            title = window.get("name") or ""
            if window.get("focused") and title.startswith("KJ composer "):
                return json.JSONDecoder().raw_decode(title.removeprefix("KJ composer "))[0]
            nodes.extend(window.get("nodes", []) + window.get("floating_nodes", []))

    def expect(word):
        def matches():
            snapshot = state()
            if snapshot and snapshot[:3] == [word, len(word), ""]:
                return snapshot
        try:
            return wait_for(matches, f"{word!r} with a collapsed caret at its end")
        except AssertionError:
            print("Observed composer state:", state(), flush=True)
            raise

    expect("")
    tap_ctrl = ("-P", "Control_L", "-M", "ctrl", "-s", "25", "-p", "Control_L", "-m", "ctrl")
    for source, second, third in (("gurukula", "gurukūla", "gurukulā"), ("Kauravas", "Kauravāś", "Kauravās")):
        keys("-d", "15", source)
        expect(source)
        # Send both taps on one keyboard without waiting for a client repaint.
        keys(*tap_ctrl, "-s", "10", *tap_ctrl)
        expect(second)
        keys("-k", "BackSpace")
        expect(source)

        # Give the renderer time to acknowledge any redundant input on a slow first tap.
        initial = state()
        tap("Control_L")
        time.sleep(.25)
        after = expect(source)
        assert after[3] == initial[3], (source, initial, after)
        tap("Control_L")
        expect(second)
        tap("Control_L")
        expect(third)
        keys("-k", "BackSpace")
        expect(source)
        chord("a")
        chord("c")
        wait_for(lambda: sp.run(["wl-paste", "--no-newline"], capture_output=True, text=True,
                                timeout=2).stdout == source, "native Ctrl+C in the composer")
        keys("-k", "BackSpace")
        expect("")
    print("PASS chat composer fast and slow cycles, exact caret, Backspace undo and native Ctrl+C", flush=True)
