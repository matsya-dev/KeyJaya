"""Verify the Hyprland focus query and commit handshake without touching the desktop."""
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import unittest

from word_focus_host import FakeCompositor


class BashFocus(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="kj-bash-test-")
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.hypr = FakeCompositor(root / "hypr" / "fixture")
        self.addCleanup(self.hypr.close)
        self.env = dict(os.environ, XDG_RUNTIME_DIR=str(root), HYPRLAND_INSTANCE_SIGNATURE="fixture")
        self.env.pop("SWAYSOCK", None)
        directory = root / "keyjaya-bash"
        directory.mkdir(mode=0o700)
        self.shell = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
        self.addCleanup(self.shell.close)
        self.shell.bind(str(directory / str(self.hypr.state["pid"])))
        self.shell.listen()
        self.shell.settimeout(2)

    def request(self, *args):
        client = subprocess.Popen([PROBE, *args], env=self.env)
        self.addCleanup(client.wait, timeout=2)
        return client

    def test_active_prompt(self):
        client = self.request()
        with self.shell.accept()[0] as peer:
            self.assertEqual(peer.recv(1), b"W")
            peer.sendall(b"Y")
            self.assertEqual(peer.recv(1), b"!")
            peer.sendall(b"D")
        self.assertEqual(client.wait(timeout=2), 0)

    def test_focus_changed_before_edit(self):
        client = self.request()
        with self.shell.accept()[0] as peer:
            self.assertEqual(peer.recv(1), b"W")
            self.hypr.state["pid"] += 1
            peer.sendall(b"Y")
            self.assertEqual(peer.recv(1), b"")
        self.assertEqual(client.wait(timeout=2), 1)

    def test_other_window_focused(self):
        self.hypr.state["pid"] += 1
        self.assertEqual(self.request().wait(timeout=2), 1)

    def test_field_changed_during_redraw(self):
        client = self.request()
        with self.shell.accept()[0] as peer:
            self.assertEqual(peer.recv(1), b"W")
            peer.sendall(b"Y")
            self.assertEqual(peer.recv(1), b"!")
            peer.sendall(b"N")
        self.assertEqual(client.wait(timeout=2), 1)

    def ghostty_surfaces(self):
        directory = Path(self.env["XDG_RUNTIME_DIR"]) / "keyjaya-ghostty"
        directory.mkdir(mode=0o700)
        prefix = str(self.hypr.state["pid"])
        listeners = []
        for i in range(2):
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            self.addCleanup(listener.close)
            listener.bind(str(directory / f"{prefix}-{i}.sock"))
            listener.listen()
            listener.settimeout(1)
            listeners.append(listener)
        return directory / (prefix + ".active"), *listeners

    def test_only_selected_surface_receives_gesture(self):
        active, first, second = self.ghostty_surfaces()
        active.symlink_to(Path(second.getsockname()).name)
        client = self.request("ghostty")
        with second.accept()[0] as peer:
            self.assertEqual(peer.recv(1), b"W")
            peer.sendall(b"Y")
            self.assertEqual(peer.recv(1), b"!")
            peer.sendall(b"D")
        self.assertEqual(client.wait(timeout=2), 0)
        first.setblocking(False)
        with self.assertRaises(BlockingIOError):
            first.accept()

    def test_unregistered_surface(self):
        self.ghostty_surfaces()
        self.assertEqual(self.request("ghostty").wait(timeout=2), 1)

    def test_surface_switch_before_commit(self):
        active, first, second = self.ghostty_surfaces()
        active.symlink_to(Path(first.getsockname()).name)
        client = self.request("ghostty")
        with first.accept()[0] as peer:
            self.assertEqual(peer.recv(1), b"W")
            active.unlink()
            active.symlink_to(Path(second.getsockname()).name)
            peer.sendall(b"Y")
            self.assertEqual(peer.recv(1), b"")
        self.assertEqual(client.wait(timeout=2), 1)


if __name__ == "__main__":
    PROBE = sys.argv.pop(1)
    unittest.main()
