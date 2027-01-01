"""Optional KeyJaya integration for a foreground terminal text field."""
from dataclasses import dataclass, field as attribute
import os
from pathlib import Path
import re
import secrets
import select
import socket
import stat
import subprocess
import sys


@dataclass(frozen=True)
class Field:
    text: str
    caret: int
    revision: object
    limit: int | None = attribute(default=None, compare=False)

    def replaced(self, start, end, value, caret):
        return Field(self.text[:start] + value + self.text[end:], caret, self.revision, self.limit)


@dataclass
class Change:
    start: int
    original: str
    original_caret: int
    shown: str
    choices: list
    index: int
    action: str
    field: Field


def _terminal(allow_ghostty):
    if not sys.platform.startswith("linux") or not sys.stdin.isatty():
        return
    if os.tcgetpgrp(sys.stdin.fileno()) != os.getpgrp():
        return
    pid = os.getppid()
    while pid > 1:
        proc = Path("/proc") / str(pid)
        name = (proc / "comm").read_text().strip()
        if name == "ghostty" and allow_ghostty and (proc / "exe").resolve().name == "ghostty":
            return pid, proc
        if name == "foot":
            args = (proc / "cmdline").read_bytes().split(b'\0')[1:]
            if (proc / "exe").resolve().name != "foot":
                return
            for raw in args:
                if raw.startswith(b"--server"):
                    return
                if raw.startswith(b"-") and not raw.startswith(b"--"):
                    option = re.search(b"[cofwWtTaDpdls]", raw[1:])
                    if option and option.group() == b"s":
                        return
            return pid, False
        if name.startswith(("tmux", "sshd", "screen")):
            return
        pid = int((proc / "stat").read_text().rsplit(")", 1)[1].split()[1])


def open_prompt(*, allow_ghostty=False):
    """Return None when this terminal cannot register an unambiguous input field."""
    try:
        terminal = _terminal(allow_ghostty)
        run = Path(os.environ.get("XDG_RUNTIME_DIR", ""))
        if not terminal or not run.is_absolute():
            return
        pid, ghostty = terminal
        module = Path(__file__).resolve()
        helper = module.with_name("keyjaya-terminal-choices")
        if not helper.is_file() and module.parent.name == "site-packages":
            helper = module.parents[2] / "keyjaya/keyjaya-terminal-choices"
        if not os.access(helper, os.X_OK):
            return
        directory = run / ("keyjaya-ghostty" if ghostty else "keyjaya-bash")
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            return
        if ghostty:
            if os.environ.get("GTK_IM_MODULE") != "keyjaya-ghostty":
                # Retain the earlier dedicated single-surface launcher.
                args = (ghostty / "cmdline").read_bytes().split(b'\0')[1:]
                options = args[:args.index(b"-e")] if b"-e" in args else []
                if b"--gtk-single-instance=false" not in options or b"--class=org.omarchy.codex" not in options:
                    return
                return Prompt(directory / str(pid), helper, single_surface=ghostty)
            token = secrets.token_hex(12)
            prompt = Prompt(directory / f"{pid}-{token}.sock", helper, ghostty=True)
            registered = False
            try:
                # Push and pop the title on this tty only. Ghostty associates
                # its own widget with the socket before the composer starts.
                os.write(1, f"\x1b[22;2t\x1b]2;KeyJaya-setup-{token}\x1b\\".encode())
                if select.select([prompt.server], [], [], 1)[0]:
                    with prompt.server.accept()[0] as peer:
                        peer.settimeout(.1)
                        registered = peer.recv(1) == b"G"
            except OSError:
                pass
            try:
                os.write(1, b"\x1b[23;2t")
            except OSError:
                registered = False
            if registered:
                return prompt
            prompt.close()
            return
        return Prompt(directory / str(pid), helper)
    except (OSError, ValueError):
        return


class Prompt:
    def __init__(self, path, helper, ghostty=False, single_surface=None):
        self.server = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        try:
            self.server.bind(str(path))
            self.identity = path.stat()
            self.server.listen(2)
            self.server.setblocking(False)
        except BaseException:
            self.server.close()
            raise
        self.path = path
        self.helper = helper
        self.last = None
        self.ghostty = ghostty
        self.active = (path.with_name(path.name.split("-", 1)[0] + ".active") if ghostty else None)
        self.single_surface = single_surface

    def foreground(self):
        if os.tcgetpgrp(0) != os.getpgrp():
            return False
        if self.active:
            try:
                return self.active.readlink() == Path(self.path.name)
            except OSError:
                return False
        if not self.single_surface:
            return True
        try:
            children = {pid for task in (self.single_surface / "task").iterdir()
                        for pid in (task / "children").read_text().split()}
            ttys = {int((Path("/proc") / pid / "stat").read_text().rsplit(")", 1)[1].split()[4])
                    for pid in children}
            return ttys - {0} == {os.fstat(0).st_rdev}
        except (OSError, ValueError):
            return False

    def close(self):
        self.server.close()
        try:
            if self.path.stat().st_ino == self.identity.st_ino:
                self.path.unlink()
        except FileNotFoundError:
            pass

    def invalidate(self):
        self.last = None

    def plan(self, field, action):
        previous = self.last if self.last and self.last.field == field else None
        if action == "U":
            if previous:
                return previous, previous.original, previous.original_caret
            return
        if action not in ("W", "L", "w", "l"):
            return
        if action.islower():
            previous = None
        action = action.upper()
        if previous and previous.action == action == "W":
            return previous, previous.choices[previous.index], None

        if action == "L":
            if not field.caret:
                return
            start, end = field.caret - 1, field.caret
        else:
            for match in re.finditer(r"(?<!\w)[A-Za-z0-9]+(?!\w)", field.text):
                if match.start() <= field.caret <= match.end():
                    start, end = match.span()
                    break
            else:
                return
        source = field.text[start:end]
        proc = subprocess.run([self.helper, action], input=source, text=True,
                              capture_output=True, timeout=.09)
        choices = [s for s in proc.stdout.splitlines() if s and s.isprintable()]
        if proc.returncode or not choices:
            return
        change = Change(start, source, field.caret, source, choices, 0, action, field)
        if previous and previous.action == action == "L":
            change.original, change.original_caret = previous.original, previous.original_caret
        return change, choices[0], None

    def poll(self, snapshot, replace, *, ready=None):
        """Serve one Fcitx gesture on the application's own event loop."""
        try:
            peer, _ = self.server.accept()
        except BlockingIOError:
            return
        with peer:
            try:
                peer.settimeout(.10)
                action = peer.recv(1).decode("ascii")
                if not self.foreground():
                    self.invalidate()
                    return
                field = (ready or snapshot)()
                if field is None:
                    self.invalidate()
                    return
                plan = self.plan(field, action)
                if not plan:
                    self.invalidate()
                    return
                change, value, caret = plan
                end = change.start + len(change.shown)
                caret = change.start + len(value) if caret is None else caret
                updated = field.replaced(change.start, end, value, caret)
                if field.limit is not None and len(updated.text) > field.limit:
                    return
                peer.sendall(b"Y")
                if peer.recv(1) != b"!":
                    return
                if not self.foreground() or snapshot() != field:
                    self.invalidate()
                    peer.sendall(b"N")
                    return
                if replace(field, change.start, end, value, caret) is False:
                    self.invalidate()
                    peer.sendall(b"N")
                    return
                change.shown = value
                change.field = updated
                change.index = (change.index + 1) % len(change.choices)
                self.last = None if action == "U" else change
                peer.sendall(b"D")
            except (OSError, ValueError, subprocess.SubprocessError):
                self.invalidate()
