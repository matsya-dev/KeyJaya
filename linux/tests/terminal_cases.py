"""Read the actual draft in a private Foot window, with Bash or the offline Codex CLI."""
import os
import json
from pathlib import Path
import re
import shutil
import time
from personal_trigger_cases import personal_trigger_cases


def run_terminal(build, root, suite, bg, keys, tap, chord, wait_for, wait_input_context):
    work = root / "work"
    work.mkdir()
    screen = root / "screen"
    # This binding takes a snapshot of Foot's cell grid. It does not read system
    # clipboard data or use the Fcitx state as a substitute for application text.
    config = root / "foot.ini"
    config.write_text(
        '[main]\nfont=monospace:size=12\n[key-bindings]\n'
        f'pipe-visible=[sh -c "cat > {screen}.tmp && mv {screen}.tmp {screen}"] F12\n'
    )
    if suite == "terminal":
        shell_rc = root / "bashrc"
        shell_rc.write_text("PS1='keyjaya-test> '\nunset PROMPT_COMMAND\n")
        command = ["bash", "--noprofile", "--rcfile", str(shell_rc), "-i"]
        prompt = "keyjaya-test> "
    else:
        home = root / "codex"
        home.mkdir(mode=0o700)
        os.environ["CODEX_HOME"] = str(home)
        (home / "config.toml").write_text(
            'model = "test"\nmodel_provider = "test"\ncheck_for_update_on_startup = false\n'
            '[model_providers.test]\nname = "Test"\nbase_url = "http://127.0.0.1:9/v1"\n'
            f'wire_api = "responses"\n[projects."{work}"]\ntrust_level = "trusted"\n'
        )
        # Use the real system CLI when present. Bypass any account-selector
        # wrapper. The network namespace has no network and the test has a fresh
        # home, no credentials and an unused local-only model endpoint.
        codex = "/usr/bin/codex" if Path("/usr/bin/codex").exists() else shutil.which("codex")
        if not codex:
            raise ValueError("Codex CLI is required for --suite codex")
        command = ["unshare", "--map-current-user", "--net", "--", codex, "--no-daemon", "--no-alt-screen"]
        prompt = "› "
    bg("foot", ["foot", "-c", str(config), "-D", str(work), *command])
    wait_input_context("foot")

    def viewport():
        screen.unlink(missing_ok=True)
        keys("-k", "F12")
        wait_for(screen.exists, "Foot viewport snapshot")
        return screen.read_text()

    def draft():
        # Only the most recent prompt matters, in particular after Ctrl+C.
        lines = [l.lstrip()[len(prompt):].rstrip() for l in viewport().splitlines()
                 if l.lstrip().startswith(prompt)]
        return lines[-1] if lines else None

    def expect_draft(value):
        wait_for(lambda: draft() == value, f"{suite} editable draft {value!r}")

    def ready():
        text = viewport()
        if suite == "terminal":
            return prompt in text
        return "OpenAI Codex" in text and re.search(r"^\s*› ", text, re.M)
    wait_for(ready, f"{suite} interactive input", timeout=20)
    log = root / "fcitx.log"

    def preedit(value, offset):
        # Do not issue Enter unless the compositor has received this exact
        # preedit from the tested addon; Enter belongs to KeyJaya at this point.
        pattern = f'set_preedit_string("{value}",'
        def has_preedit():
            with log.open("rb") as f:
                f.seek(offset)
                return pattern.encode() in f.read()
        wait_for(has_preedit, f"Foot preedit {value!r}")

    def compose():
        offset = log.stat().st_size
        keys("-M", "ctrl", "-M", "shift", "-k", "j", "-m", "shift", "-m", "ctrl")
        preedit("[KeyJaya]", offset)
        return offset

    # A native left-Ctrl tap and a grave are inert/literal until explicitly
    # requested. Use only ordinary editing keys here, never Enter.
    keys("-d", "35", "K")
    tap("Control_L")
    keys("-k", "grave")
    expect_draft("K`")
    keys("-k", "BackSpace", "-k", "BackSpace")
    keys("-d", "40", "word ")
    # K, s+grave and undo in a single draft. A later ASCII keystroke proves
    # that the UTF-8 commit reached the editable prompt without submitting it.
    start = compose()
    keys("K")
    tap("Control_L")
    preedit("Kṛṣṇa", start)
    before_undo = log.stat().st_size
    keys("-k", "BackSpace")
    preedit("K", before_undo)
    tap("Control_L")
    preedit("Kṛṣṇa", before_undo)
    keys("-k", "space", "-k", "s", "-k", "grave")
    preedit("Kṛṣṇa ṣ", start)
    before_undo = log.stat().st_size
    keys("-k", "BackSpace")
    preedit("Kṛṣṇa s", before_undo)
    keys("-k", "space", "-k", "s", "-k", "grave")
    preedit("Kṛṣṇa s ṣ", start)
    keys("-k", "Return")
    time.sleep(0.12)
    keys("-k", "x")
    expect_draft("word Kṛṣṇa s ṣx")
    # Escape drops only the new composition, preserving all application text.
    start = compose()
    keys("K")
    tap("Control_L")
    preedit("Kṛṣṇa", start)
    keys("-k", "Escape", "-k", "y")
    expect_draft("word Kṛṣṇa s ṣxy")
    if suite == "terminal":
        # Ctrl+C must still deliver SIGINT to interactive Readline when a draft
        # is active. The new, empty shell prompt can accept our marker.
        start = compose()
        keys("K")
        preedit("K", start)
        chord("c")
        keys("-d", "40", "interrupt-ok")
        expect_draft("interrupt-ok")
    else:
        # Codex uses Ctrl+A (Home) and not a shell's SIGINT behavior. Verify a
        # native chord while a composition is active without submitting a turn.
        start = compose()
        keys("K")
        preedit("K", start)
        chord("a")
        keys("-k", "z")
        expect_draft("zword Kṛṣṇa s ṣxy")
        # The first Ctrl+C with nonempty Codex input clears the composer.
        # It must reach Codex even while a separate KeyJaya draft is visible.
        start = compose()
        keys("K")
        preedit("K", start)
        chord("c")
        keys("-d", "40", "still-editing")
        expect_draft("still-editing")
    controls = Path(os.environ["XDG_CONFIG_HOME"]) / "keyjaya/control.json"
    controls.parent.mkdir(exist_ok=True)
    controls.write_text(json.dumps(dict(version=1,mode="plain",paused=False,wordKey="ControlLeft",letterKey="Backquote")))
    prefix = draft()
    start = compose()
    keys("K");tap("Control_L");preedit("Krsna",start)
    keys("-k","BackSpace");preedit("K",start)
    tap("Control_L");keys("-k","space","raja");tap("Control_L");keys("-k","grave")
    preedit("Krsna raja`",start)
    keys("-k","Return")
    expect_draft(prefix+"Krsna raja`")
    controls.write_text(json.dumps(dict(version=1,mode="unicode",paused=False,wordKey="Ctrl+F9",letterKey="Alt+L")))
    prefix=draft()
    start=compose()
    keys("K","-M","ctrl","-k","F9","-m","ctrl");preedit("Kṛṣṇa",start)
    keys("-k","space","s","-M","alt","-k","l","-m","alt");preedit("Kṛṣṇa ṣ",start)
    keys("-k","Return");expect_draft(prefix+"Kṛṣṇa ṣ")
    if suite == "terminal":
        keys("-M", "ctrl", "-k", "u", "-m", "ctrl")
        expect_draft("")
        def check_personal(key, unicode, legacy, plain):
            for mode, output in (("unicode", unicode), ("balaram", legacy), ("plain", plain)):
                controls.write_text(json.dumps(dict(version=1, mode=mode, paused=False,
                                                    wordKey="ControlLeft", letterKey="Backquote")))
                start = compose()
                keys(key); tap("Control_L")
                if output is not None:
                    preedit(output, start)
                    start = log.stat().st_size
                    keys("-k", "BackSpace")
                    preedit(key, start)
                    tap("Control_L")
                keys("x")
                preedit((output or key)+"x", start)
                keys("-k", "Return")
                expect_draft((output or key)+"x")
                keys("-M", "ctrl", "-k", "u", "-m", "ctrl")
                expect_draft("")
        personal_trigger_cases(build, check_personal)
    print(f"PASS {suite}: real Foot prompt, short trigger, backtick, undo, native shortcut and cancellation", flush=True)
