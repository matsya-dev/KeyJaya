"""Read the actual draft in a private Foot window, with Bash or the offline Codex CLI."""
import os
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
from personal_trigger_cases import personal_trigger_cases


def run_terminal(build, root, suite, bg, keys, tap, chord, wait_for, wait_input_context, ghostty=None):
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
    prefix = os.environ.get("KEYJAYA_TEST_PREFIX")
    module_dir = Path(prefix) / "lib/keyjaya" if prefix else build / "addon/bash"
    module = module_dir / "keyjaya_bash.so"
    shell_rc = root / "bashrc"
    shell_rc.write_text("PS1='keyjaya-test> '\nunset PROMPT_COMMAND\n")
    with_parent = suite == "codex" and module.is_file() and not ghostty
    if suite == "bash" or with_parent:
        with shell_rc.open("a") as f:
            f.write(f"enable -f {shlex.quote(str(module))} keyjaya_bash && keyjaya_bash || exit 1\n")
    command = ["bash", "--noprofile", "--rcfile", str(shell_rc), "-i"]
    prompt = "keyjaya-test> "
    if suite == "typasya":
        program = shutil.which("typasya")
        if not program:
            raise ValueError("Typasya is required for this integration test")
        site = (next((Path(prefix) / "lib").glob("python*/site-packages")) if prefix
                else build / "addon/terminal")
        with shell_rc.open("a") as f:
            f.write("start_typasya_test() { env PYTHONPATH=" + shlex.quote(str(site)) + " "
                    + shlex.quote(program) + '; }\n')
    if suite == "codex":
        home = root / "codex"
        home.mkdir(mode=0o700)
        os.environ["CODEX_HOME"] = str(home)
        (home / "config.toml").write_text(
            'model = "test"\nmodel_provider = "test"\ncheck_for_update_on_startup = false\n'
            '[model_providers.test]\nname = "Test"\nbase_url = "http://127.0.0.1:9/v1"\n'
            f'wire_api = "responses"\n[projects."{work}"]\ntrust_level = "trusted"\n'
            '[tui]\nclose_command_center_on_chat_switch = false\n'
        )
        # Use the real system CLI when present. Bypass any account-selector
        # wrapper. The network namespace has no network and the test has a fresh
        # home, no credentials and an unused local-only model endpoint.
        codex = "/usr/bin/codex" if Path("/usr/bin/codex").exists() else shutil.which("codex")
        if not codex:
            raise ValueError("Codex CLI is required for --suite codex")
        launcher = Path(prefix) / "bin/keyjaya-codex" if prefix else build / "addon/terminal/keyjaya-codex"
        test_bin = root / "bin"
        test_bin.mkdir()
        offline = test_bin / "codex"
        offline.write_text("#!/bin/sh\nexec unshare --map-current-user --net -- "
                           + shlex.quote(codex) + ' "$@"\n')
        offline.chmod(0o700)
        site = (next((Path(prefix) / "lib").glob("python*/site-packages")) if prefix
                else build / "addon/terminal")
        cli = ["env", "PYTHONPATH=" + str(site), "PATH=" + str(test_bin) + ":" + os.environ["PATH"],
               str(launcher)]
        if ghostty:
            # Exercise the desktop's argument shape and default fullscreen composer.
            # The test's codex executable still starts the offline namespace.
            account = shutil.which("omarchy-agent-account-exec")
            cli.extend(["--launch-command", *([account, "codex"] if account else [str(offline)]),
                        "--approve-for-me", "-c", "tui.auto_recap=false", "--no-daemon"])
            # New Ghostty surfaces open an ordinary interactive shell. Launch
            # Codex there by its normal name, just as in the desktop preview.
            home_dir = Path.home()
            (home_dir / ".bash_profile").write_text('source "$HOME/.bashrc"\n')
            (home_dir / ".bashrc").write_text("PS1='KJ-test> '\n[[ ${TERM_PROGRAM:-} == ghostty ]] && alias codex=" +
                                             shlex.quote(shlex.join(cli)) + "\n")
        else:
            cli.extend(["--no-daemon", "--no-alt-screen"])
        if with_parent:
            with shell_rc.open("a") as f:
                f.write("start_test_codex() { " + shlex.join(cli) + "; }\n")
        else:
            command = cli
        prompt = "› "
    foot = ["foot", "-c", str(config), "-D", str(work), *command]
    if ghostty:
        gtk_path = ((Path(prefix) / "lib/keyjaya") if prefix else build / "addon/terminal") / "gtk"
        first_window = bg("ghostty", ["env", f"TMPDIR={root}", "FCITX_ENABLE_SYNC_MODE=1",
                                      "GTK_IM_MODULE=keyjaya-ghostty", f"GTK_PATH={gtk_path}",
                                      "PATH=" + str(test_bin) + ":" + os.environ["PATH"],
                                      ghostty, "--gtk-single-instance=false", "--class=org.omarchy.codex",
                                      "--keybind=f5=new_tab", "--keybind=f6=new_split:right",
                                      "--keybind=f7=previous_tab", "--keybind=f8=next_tab",
                                      "--keybind=f9=goto_split:left", "--keybind=f10=goto_split:right",
                                      "--keybind=f12=write_screen_file:copy",
                                      f"--working-directory={work}", "-e", *command])
    else:
        first_window = bg("foot", foot)
        wait_input_context("foot")

    def panes():
        return set((root / "run/keyjaya-ghostty").glob("codex-*/tmux"))

    def viewport(sock=None):
        if ghostty:
            sock = sock or next(iter(panes()), None)
            if not sock:
                return ""
            return subprocess.run(["tmux", "-S", str(sock), "capture-pane", "-p", "-t", "codex:0.0"],
                                  capture_output=True, text=True).stdout
        screen.unlink(missing_ok=True)
        keys("-k", "F12")
        wait_for(screen.exists, "Foot viewport snapshot")
        return screen.read_text()

    def has_sidebar(rows):
        return any("Command Center" in line.partition("│")[0] for line in rows if "│" in line)

    def chat_rows(rows):
        return [line.partition("│")[2].removeprefix(" ").rstrip() for line in rows if "│" in line]

    def draft(sock=None):
        # Only the most recent prompt matters, in particular after Ctrl+C.
        rows = viewport(sock).splitlines()
        if suite == "codex" and has_sidebar(rows):
            rows = chat_rows(rows)
        lines = [l.lstrip()[len(prompt):].rstrip() for l in rows
                 if l.lstrip().startswith(prompt) or l.strip() == prompt.strip()]
        return lines[-1] if lines else None

    def expect_draft(value):
        try:
            wait_for(lambda: draft() == value, f"{suite} editable draft {value!r}")
        except AssertionError as error:
            raise AssertionError(f"{error}; private terminal screen: {viewport().strip()!r}") from error

    def ready():
        text = viewport()
        if suite != "codex":
            return prompt in text
        return "OpenAI Codex" in text and re.search(r"^\s*› ", text, re.M)
    if with_parent:
        wait_for(lambda: "keyjaya-test>" in viewport(), "parent Bash prompt")
        keys("K")
        tap("Control_L")
        wait_for(lambda: "keyjaya-test> Kṛṣṇa" in viewport(), "direct conversion in parent Bash")
        chord("u")
        keys("start_test_codex", "-k", "Return")
    wait_for(ready, f"{suite} interactive input", timeout=20)
    log = root / "fcitx.log"

    if suite == "typasya":
        keys("start_typasya_test", "-k", "Return")
        wait_for(lambda: "Ctrl+R retry" in viewport(), "Typasya quote field")
        def visible(prefix):
            def matches():
                return any(line.lstrip().startswith(prefix) for line in viewport().splitlines())
            wait_for(matches, "Typasya drawing " + repr(prefix))
        keys("K")
        tap("Control_L")
        visible("Kṛṣṇa")
        keys("-k", "BackSpace", "x")
        visible("Kx")
        chord("r")
        keys("raja")
        tap("Control_L")
        visible("rāja")
        tap("Control_L")
        visible("rājā")
        keys("-k", "BackSpace", "x")
        visible("rajax")
        chord("r")
        keys("s", "-k", "grave")
        visible("ṣ")
        keys("-k", "grave")
        visible("ś")
        keys("-k", "BackSpace", "x")
        visible("sx")
        chord("c")
        keys("returned")
        expect_draft("returned")
        print("PASS Typasya word/letter cycles, Backspace undo and Ctrl+C exit", flush=True)
        return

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

    if suite == "bash":
        def ctrl_conversion(word, expected):
            if word:
                keys(word)
            tap("Control_L")
            expect_draft(expected)

        def backspace(expected):
            keys("-k", "BackSpace")
            expect_draft(expected)

        ctrl_conversion("K", "Kṛṣṇa")
        backspace("K")
        chord("u")
        ctrl_conversion("raja", "rāja")
        ctrl_conversion("", "rājā")
        backspace("raja")
        keys("-k", "space", "s", "-k", "grave")
        expect_draft("raja ṣ")
        keys("-k", "grave")
        expect_draft("raja ś")
        backspace("raja s")
        keys("-k", "grave", "x", "-k", "BackSpace")
        expect_draft("raja ṣ")
        backspace("raja")
        chord("c")
        expect_draft("")
        keys("K")
        chord("c")
        keys("fresh")
        expect_draft("fresh")
        chord("u")
        ctrl_conversion("echo K", "echo Kṛṣṇa")
        keys("-k", "Return")
        wait_for(lambda: "Kṛṣṇa" in viewport().splitlines() and draft() == "",
                 "single Enter executed the converted line")

        keys("x", "-k", "grave")
        expect_draft("x`")
        chord("u")
        keys("s", "-k", "grave", " [raja].", "-k", "Left", "-k", "Left", "-k", "Left")
        ctrl_conversion("", "ṣ [rāja].")
        keys("-k", "BackSpace", "X")
        expect_draft("ṣ [rajXa].")
        chord("u")
        chord("k")
        keys("K")
        tap("Control_L")
        keys("!")
        expect_draft("Kṛṣṇa!")
        chord("u")
        keys("s")
        chord("v")
        keys("-k", "grave")
        expect_draft("s`")

        chord("u")
        keys("K", "-P", "Control_R", "-M", "ctrl", "-P", "Control_L",
             "-p", "Control_L", "-p", "Control_R", "-m", "ctrl")
        expect_draft("K")
        settings = Path(os.environ["XDG_CONFIG_HOME"]) / "keyjaya/control.json"
        settings.parent.mkdir(exist_ok=True)
        settings.write_text(json.dumps(dict(version=1, mode="plain", paused=False,
                                            wordKey="ControlLeft", letterKey="Backquote")))
        ctrl_conversion("", "Krsna")
        backspace("K")
        keys(" raja", "-k", "grave")
        expect_draft("K raja`")

        settings.unlink()
        chord("u")
        keys("enable -d keyjaya_bash", "-k", "Return")
        keys("K")
        tap("Control_L")
        keys("-k", "grave")
        expect_draft("K`")
        chord("u")
        keys("source " + shlex.quote(str(shell_rc)), "-k", "Return")
        ctrl_conversion("K", "Kṛṣṇa")
        second_window = bg("foot-second", foot)
        second_prompt = Path(os.environ["XDG_RUNTIME_DIR"]) / "keyjaya-bash" / str(second_window.pid)
        wait_for(second_prompt.is_socket, "second Bash prompt")
        expect_draft("")
        ctrl_conversion("raja", "rāja")
        subprocess.run(["swaymsg", "-q", f"[pid={first_window.pid}] focus"], check=True)
        expect_draft("Kṛṣṇa")
        backspace("Kṛṣṇ")
        subprocess.run(["swaymsg", "-q", f"[pid={second_window.pid}] focus"], check=True)
        expect_draft("rāja")
        print("PASS Bash immediate word/letter cycles, caret, undo, literal backtick, "
              "Ctrl+C, single Enter, mode switch, reload and focused window", flush=True)
        return

    if suite == "codex":
        keys("K")
        tap("Control_L")
        expect_draft("Kṛṣṇa")
        keys("-k", "BackSpace")
        expect_draft("K")
        chord("c")
        keys("raja")
        tap("Control_L")
        expect_draft("rāja")
        tap("Control_L")
        expect_draft("rājā")
        keys("-k", "BackSpace")
        expect_draft("raja")
        keys("-k", "space", "s", "-k", "grave")
        expect_draft("raja ṣ")
        keys("-k", "grave")
        expect_draft("raja ś")
        keys("-k", "BackSpace")
        expect_draft("raja s")
        keys("-k", "grave", "x", "-k", "BackSpace")
        expect_draft("raja ṣ")
        keys("-k", "BackSpace")
        expect_draft("raja")
        chord("c")
        keys("x", "-k", "grave")
        expect_draft("x`")
        chord("c")
        keys("raja.", "-k", "Left", "-k", "Left")
        tap("Control_L")
        expect_draft("rāja.")
        keys("-k", "BackSpace", "X")
        expect_draft("rajXa.")
        chord("c")
        keys("-d", "8", "a word " * 18 + "raja")
        tap("Control_L")
        wait_for(lambda: "rāja" in viewport(), "conversion on a wrapped Codex prompt")
        keys("-k", "BackSpace", "X")
        wait_for(lambda: "rajaX" in viewport(), "undo on a wrapped Codex prompt")
        chord("c")
        print("PASS Codex direct conversions, cycles, guarded undo and native Ctrl+C", flush=True)
        if ghostty:
            # Exercise the application's sidebar in one terminal surface. It has
            # its own selection arrow and can take focus away from the chat.
            subprocess.run(["swaymsg", "-q", "output HEADLESS-1 mode 1440x900"], check=True)
            def sidebar():
                return has_sidebar(viewport().splitlines())

            def chat_lines():
                return chat_rows(viewport().splitlines())

            def expect_chat(value):
                wait_for(lambda: "› " + value in chat_lines(), f"Command Center chat draft {value!r}")

            chord("x")
            keys("a")
            wait_for(sidebar, "Command Center session list")
            keys("-k", "Return")
            keys("K")
            expect_chat("K")
            tap("Control_L")
            expect_chat("Kṛṣṇa")
            keys("-k", "BackSpace")
            expect_chat("K")
            keys(" raja")
            tap("Control_L")
            expect_chat("K rāja")
            tap("Control_L")
            expect_chat("K rājā")
            keys("-k", "BackSpace", " s", "-k", "grave")
            expect_chat("K raja ṣ")
            keys("-k", "grave")
            expect_chat("K raja ś")
            keys("-k", "BackSpace", "!")
            expect_chat("K raja s!")
            chord("c")
            keys("-d", "4", "some text " * 25 + "raja.")
            keys("-k", "Left", "-k", "Left")
            tap("Control_L")
            wait_for(lambda: any(line.startswith("  ") and line.endswith("rāja.") for line in chat_lines()),
                     "conversion on a wrapped Command Center chat row")
            keys("-k", "BackSpace", "X")
            wait_for(lambda: any(line.endswith("rajXa.") for line in chat_lines()),
                     "undo restored the original mid-word caret")
            chord("c")
            keys("K")
            expect_chat("K")
            chord("x")
            keys("a")
            wait_for(lambda: any("Command Center" in line and "^g" in line for line in viewport().splitlines()),
                     "sidebar owns keyboard focus")
            tap("Control_L")
            expect_chat("K")
            keys("-k", "Escape")
            wait_for(lambda: not sidebar(), "close Command Center")
            expect_draft("K")
            chord("c")
            print("PASS Command Center chat, cycles, wrapped caret, Backspace undo and sidebar focus", flush=True)
            first, = panes()
            sources = [first]
            def expect_all(*expected):
                try:
                    wait_for(lambda: [draft(sock) for sock in sources] == list(expected),
                             f"independent Codex drafts {expected!r}")
                except AssertionError as error:
                    raise AssertionError(f"{error}; observed {[draft(sock) for sock in sources]!r}") from error

            def start_surface(key, *background, command_center=False):
                keys("-k", key)
                def surface_screen():
                    subprocess.run(["wl-copy", "--clear"], check=True)
                    keys("-k", "F12")
                    result = subprocess.run(["wl-paste", "-n"], text=True, capture_output=True)
                    path = Path(result.stdout.strip())
                    return path.read_text() if path.is_relative_to(root) and path.is_file() else ""
                wait_for(lambda: "KJ-test>" in surface_screen(), "focused Ghostty shell prompt")
                # This surface still belongs to Bash. No gesture can edit Codex
                # behind it, including a formerly focused split in the same tab.
                tap("Control_L")
                keys("-k", "grave", "-k", "BackSpace")
                expect_all(*background)
                keys("codex agents" if command_center else "codex", "-k", "Return")
                try:
                    sock = wait_for(lambda: next(iter(panes() - set(sources)), None), "new private Codex pane")
                except AssertionError as error:
                    raise AssertionError(f"{error}; focused test surface: {surface_screen()!r}") from error
                if command_center:
                    def session_list_focused():
                        return any("Command Center" in row.partition("│")[0] and "^g" in row.partition("│")[0]
                                   for row in viewport(sock).splitlines() if "│" in row)
                    wait_for(session_list_focused, "direct Command Center launch")
                    # An offline account can start with an empty session list.
                    keys("n")
                    wait_for(lambda: has_sidebar(viewport(sock).splitlines()) and not session_list_focused(),
                             "new chat focused beside Command Center")
                wait_for(lambda: draft(sock) is not None and "OpenAI Codex" in viewport(sock), "Codex ready")
                sources.append(sock)

            keys("One K")
            expect_all("One K")
            chord("x")
            keys("a")
            wait_for(sidebar, "Command Center in first Ghostty tab")
            keys("-k", "Return")
            expect_all("One K")
            start_surface("F5", "One K")
            keys("Two raja")
            tap("Control_L")
            expect_all("One K", "Two rāja")
            tap("Control_L")
            expect_all("One K", "Two rājā")
            keys("-k", "BackSpace", " s")
            expect_all("One K", "Two raja s")
            start_surface("F6", "One K", "Two raja s")
            keys("Three K")
            tap("Control_L")
            expect_all("One K", "Two raja s", "Three Kṛṣṇa")
            keys("-k", "BackSpace")
            expect_all("One K", "Two raja s", "Three K")
            keys(" s")
            expect_all("One K", "Two raja s", "Three K s")
            keys("-k", "F9", "-k", "grave")
            expect_all("One K", "Two raja ṣ", "Three K s")
            keys("-k", "grave")
            expect_all("One K", "Two raja ś", "Three K s")
            keys("-k", "BackSpace")
            expect_all("One K", "Two raja s", "Three K s")
            keys("-k", "F7")
            tap("Control_L")
            expect_all("One Kṛṣṇa", "Two raja s", "Three K s")
            keys("-k", "F8", "-k", "F10")
            chord("c")
            keys("fresh")
            expect_all("One Kṛṣṇa", "Two raja s", "fresh")
            keys("-k", "F7", "-k", "BackSpace")
            expect_all("One Kṛṣṇ", "Two raja s", "fresh")
            print("PASS focused conversions, cycles, undo and Ctrl+C across two tabs and a split", flush=True)
            background = ("One Kṛṣṇ", "Two raja s", "fresh")
            start_surface("F5", *background, command_center=True)
            keys("K")
            expect_all(*background, "K")
            tap("Control_L")
            expect_all(*background, "Kṛṣṇa")
            keys("-k", "BackSpace")
            expect_all(*background, "K")
            print("PASS direct Command Center launch, conversion and undo with other chats open", flush=True)
            return
    else:
        keys("K")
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
    expect_draft("word Kṛṣṇa s ṣ")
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
    if suite == "codex" and with_parent:
        controls.unlink(missing_ok=True)
        endpoint = Path(os.environ["XDG_RUNTIME_DIR"]) / "keyjaya-bash" / str(first_window.pid)
        codex_endpoint = endpoint.stat()
        chord("c")
        keys("/quit")
        expect_draft("/quit")
        keys("-k", "Return")
        wait_for(lambda: endpoint.is_socket() and endpoint.stat().st_ctime_ns != codex_endpoint.st_ctime_ns
                 and "keyjaya-test>" in viewport(),
                 "return to Bash after quitting Codex")
        keys("K")
        tap("Control_L")
        wait_for(lambda: "keyjaya-test> Kṛṣṇa" in viewport(), "Bash conversions restored after Codex")
    print(f"PASS {suite}: real Foot prompt, short trigger, backtick, undo, native shortcut and cancellation", flush=True)
