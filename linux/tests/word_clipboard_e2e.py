#!/usr/bin/env python3
"""Copy a real Chromium rich-text selection on an isolated Wayland clipboard."""
import argparse
import base64
import contextlib
import hashlib
import http.server
import json
import os
from pathlib import Path
import select
import shutil
import signal
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from urllib.parse import urlsplit


FIXTURE = """<!doctype html><meta charset="utf-8"><title>KeyJaya fixture</title>
<div contenteditable id="editor"></div>
<script>
const editor = document.getElementById("editor");
function prepare(markup, id) {
    editor.innerHTML = markup;
    editor.focus();
    const r = document.createRange();
    const walker = document.createTreeWalker(editor, NodeFilter.SHOW_TEXT);
    const nodes = [];
    while (walker.nextNode()) nodes.push(walker.currentNode);
    r.setStart(nodes[0], 0);
    r.setEnd(nodes.at(-1), nodes.at(-1).length);
    const s = getSelection();
    s.removeAllRanges();
    s.addRange(r);
    document.title = "Prepared fixture " + id;
}
const run = (font, text) => '<span data-contrast="auto" lang="EN-US" class="TextRun SCXW123 BCX0" style="font-family:' +
    font + '"><span class="NormalTextRun SCXW123 BCX0">' + text + '</span></span>';
const cases = {
    F2: run("ScaGoudy", "K"), F3: run("Aptos", "K"), F4: run("ScaGoudy", "S") + run("Aptos", "P"),
    F5: run("ScaGoudy", "s"), F6: run("Aptos", "s"),
    F7: '<span style="font-family:ScaGoudy">K</span>', F8: run("ScaGoudy","K"),
};
editor.addEventListener("copy", e => {
    if (!editor.querySelector(".TextRun")) return; // Exercise Chromium's default copying too.
    e.clipboardData.setData("text/html", editor.innerHTML);
    e.clipboardData.setData("text/plain", getSelection().toString());
    e.preventDefault();
});
addEventListener("keydown", e => {
    if (e.key in cases) { e.preventDefault(); prepare(cases[e.key], e.key); }
});
editor.addEventListener("input", () => {
    const parent = getSelection().anchorNode?.parentElement;
    document.title = "Edited fixture " + editor.textContent + " / " +
                     (parent ? getComputedStyle(parent).fontFamily : "");
});
window.onload = () => prepare(cases.F2, "F2");
</script>"""


def wait_for(pred, description, timeout=12):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if val := pred():
            return val
        time.sleep(.04)
    raise RuntimeError("Timed out waiting for " + description)


def private(root, args):
    run = root / "run"
    procs = []
    log = (root / "test.log").open("w")
    def bg(argv):
        p = subprocess.Popen(argv, stdout=log, stderr=log, start_new_session=True)
        procs.append(p)
        return p
    def stop():
        for p in reversed(procs):
            try: os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError: pass
        for p in reversed(procs):
            try: p.wait(timeout=2)
            except subprocess.TimeoutExpired:
                os.killpg(p.pid, signal.SIGKILL)
                p.wait()
        log.close()
    with contextlib.ExitStack() as stack:
        stack.callback(stop)
        (root / "sway.conf").write_text("xwayland disable\noutput HEADLESS-1 mode 1024x768\n")
        bg(["sway", "-c", str(root / "sway.conf")])
        wayland = wait_for(lambda: next((p for p in run.glob("wayland-*") if p.is_socket()), None), "private compositor")
        os.environ["WAYLAND_DISPLAY"] = wayland.name
        os.environ["SWAYSOCK"] = str(wait_for(lambda: next(run.glob("sway-ipc*.sock"),None), "private Sway socket"))
        # Every clipboard read after this point addresses our newly created
        # compositor. Never borrow the parent WAYLAND_DISPLAY or session bus.
        bg(["wtype","-s","85000"])
        # A disposable server on loopback supplies the fixture. Only this fresh
        # Chromium process resolves the test origin to that server. No system
        # DNS, trust store, browser profile, or Microsoft site is modified.
        class FixtureServer(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path != "/fixture": self.send_error(404); return
                data = FIXTURE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            def log_message(self, *unused): pass
        priv, cert = root/"cert.key", root/"cert.pem"
        cmd = ["openssl","req","-new","-x509","-newkey","ec","-pkeyopt",
               "ec_paramgen_curve:P-256","-keyout",str(priv),"-out",str(cert),
               "-noenc","-subj","/CN=KeyJaya offline test","-days","1"]
        subprocess.run(cmd,check=True,stdout=log,stderr=log)
        pub = subprocess.check_output(["openssl","pkey","-in",str(priv),"-pubout","-outform","DER"])
        spki = base64.b64encode(hashlib.sha256(pub).digest()).decode()
        server=http.server.ThreadingHTTPServer(("127.0.0.1",0), FixtureServer)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.load_cert_chain(cert,priv)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        stack.callback(server.server_close)
        stack.callback(server.shutdown)
        fixture_host = "word.cloud.microsoft"
        chrome = shutil.which("chromium") or shutil.which("google-chrome")
        bg([chrome, "--ozone-platform=wayland", "--no-first-run", "--no-default-browser-check",
            "--disable-background-networking", "--disable-sync", "--disable-extensions",
            "--disable-component-update", "--disable-dev-shm-usage", "--disable-gpu",
            "--password-store=basic", "--user-data-dir=" + str(root/"profile"),
            "--no-proxy-server", "--ignore-certificate-errors-spki-list=" + spki,
            f"--host-resolver-rules=MAP {fixture_host} 127.0.0.1:{server.server_port}, MAP * ~NOTFOUND",
            f"--app=https://{fixture_host}/fixture"])
        def title():
            tree = json.loads(subprocess.check_output(["swaymsg","-r","-t","get_tree"]))
            def find(n):
                if n.get("focused") and (n.get("app_id") or n.get("window_properties")):
                    return n.get("name") or ""
                for child in n.get("nodes",[]) + n.get("floating_nodes",[]):
                    item = find(child)
                    if item: return item
                return ""
            return find(tree)
        def input_(*keys):
            subprocess.run(["wtype",*keys],check=True,timeout=3)
        def clipboard(mime):
            cmd = ["wl-paste", "--no-newline","--type",mime]
            result = subprocess.run(cmd, stderr=subprocess.DEVNULL, capture_output=False,
                                    stdout=subprocess.PIPE, timeout=2)
            return result.stdout.decode() if not result.returncode else ""
        wait_for(lambda: "Prepared fixture F2" in title(), "Chromium with a selected letter")
        def subprocess_args():
            return {"stdin":subprocess.PIPE,"stdout":subprocess.PIPE,"stderr":log,"bufsize":0}
        def send(handle, payload):
            handle.stdin.write(payload)
            handle.stdin.flush()
        def read_header(handle):
            if not select.select([handle.stdout],[],[],4)[0]:
                raise AssertionError("No response to clipboard offer request")
            return handle.stdout.readline().decode().strip().split()
        cases = (("F2","K","ScaGoudy","Kåñëa"), ("F3","K","Aptos","Kṛṣṇa"),
                 ("F4","SP",None,None), ("F5","s","ScaGoudy","ñ"), ("F6","s","Aptos","ṣ"),
                 ("F7","K","ScaGoudy",None), ("F8","K","ScaGoudy","Kåñëa"))
        def start_offer(*options):
            handle = subprocess.Popen([args.offer, *options], start_new_session=True, **subprocess_args())
            procs.append(handle)
            assert read_header(handle) == ["READY"]
            return handle
        def ctrl_key(key):
            # A real Left Ctrl press, modifier mask, letter and releases on this
            # private seat. No clipboard synthesis, page JS or helper triggers the copy.
            input_("-P","Control_L","-M","ctrl","-s","20","-k",key,
                   "-s","20","-p","Control_L","-m","ctrl")
        def test_copy(binding, text, font, expected, existing):
            # Make every copy observable including two adjacent cases with the same text.
            subprocess.run(["wl-copy","--clear"],check=True)
            input_("-k",binding)
            wait_for(lambda: f"Prepared fixture {binding}" in title(), "fixture selection " + binding)
            handle = None
            if args.offer and not existing:
                handle = start_offer()
                send(handle, b"ARM\n")
                assert read_header(handle) == ["ARMED"]
            ctrl_key("c")
            wait_for(lambda: clipboard("text/plain") == text, "Chromium to publish selection")
            html = wait_for(lambda: clipboard("text/html"), "Chromium formatted clipboard")
            if font: assert font in html
            else: assert "ScaGoudy" in html and "Aptos" in html
            # Compare the bounded native helper's bytes with what this isolated
            # Wayland clipboard advertised. The application itself produced the
            # input selection, source URL and HTML using its native Ctrl+C.
            if existing:
                # Match the copy-first bindings: at process startup a fully
                # formed offer already exists. There is no ARM or second Ctrl+C.
                handle = start_offer("--from-copy")
            if handle:
                send(handle, b"CAPTURE\n")
                kind, size = read_header(handle)
                assert kind == "SOURCE" and int(size) <= 4096, (kind,size)
                source = handle.stdout.read(int(size)).decode()
                assert urlsplit(source).hostname == fixture_host and urlsplit(source).scheme == "https"
                send(handle, b"READ\n")
                kind, html_n, plain_n = read_header(handle)
                assert kind == "OFFER" and int(html_n) <= 65536 and int(plain_n) <= 256
                assert handle.stdout.read(int(html_n)).decode() == html
                assert handle.stdout.read(int(plain_n)).decode() == text
            if not args.parser: return
            action = "letter" if binding in ("F5","F6") else "word"
            result = subprocess.run(["node",args.parser,action],capture_output=True,text=True,
                                    input=json.dumps({"html":html,"plain":text}),timeout=4)
            if expected is None:
                assert result.returncode != 0, "Mixed fonts and unrelated rich editors must not be edited"
                if handle: handle.terminate()
                return
            assert result.returncode == 0, result.stderr
            output = json.loads(result.stdout)
            assert output["text"] == expected and output["font"] == font, output
            if handle:
                # The Word driver supplies plain Unicode or legacy code points.
                # The selected application range already has the desired font.
                rich, plain = b"", output["text"].encode()
                if binding == "F8":
                    # Some application took ownership between our READ and SET.
                    # The helper must leave the intervening selection in place.
                    subprocess.run(["wl-copy","private test replacement"],check=True)
                    wait_for(lambda: clipboard("text/plain") == "private test replacement", "intervening clipboard owner")
                send(handle, f"SET {len(rich)} {len(plain)}\n".encode() + rich + plain)
                if binding == "F8":
                    assert handle.wait(timeout=3) != 0 and clipboard("text/plain") == "private test replacement"
                    return
                assert read_header(handle) == ["SET"]
                ctrl_key("v")
                wait_for(lambda: f"Edited fixture {expected} / {font}" in title(), "converted text and font in Chromium")
        for existing in ((False, True) if args.offer else (False,)):
            for case in cases:
                test_copy(*case, existing)
            if existing:
                # Even a second valid Word selection from the very same origin
                # must not be substituted for the explicit copy seen at startup.
                input_("-k","F2")
                wait_for(lambda: "Prepared fixture F2" in title(), "original Word selection")
                ctrl_key("c")
                wait_for(lambda: clipboard("text/plain") == "K", "original Word offer")
                handle = start_offer("--from-copy")
                input_("-k","F6")
                wait_for(lambda: "Prepared fixture F6" in title(), "another Word selection")
                ctrl_key("c")
                wait_for(lambda: clipboard("text/plain") == "s", "second valid Word offer")
                html = clipboard("text/html")
                assert "Aptos" in html and "NormalTextRun" in html
                send(handle, b"CAPTURE\n")
                assert read_header(handle) == [], "Returned a source for a different copy"
                assert handle.wait(timeout=3) != 0
                assert clipboard("text/plain") == "s" and clipboard("text/html") == html
            name = "copy first (--from-copy)" if existing else "fresh copy (ARM)"
            print("PASS private Chromium " + name + (", conversion" if args.parser else "") +
                  (" and native paste into the original font" if args.parser and args.offer else ""), flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--offer",type=lambda p: str(Path(p).resolve()),help="native KeyJaya clipboard offer executable")
    p.add_argument("--parser",type=lambda p: str(Path(p).resolve()),help="KeyJaya clipboard parser JavaScript file")
    p.add_argument("--private", type=Path, help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.private:
        private(args.private, args)
        return
    with tempfile.TemporaryDirectory(prefix="keyjaya-copied-font-") as d:
        root=Path(d)
        for name in ("run","home","state","cache","config","data"):
            (root/name).mkdir(mode=0o700)
        env=dict(PATH=os.defpath + ":/usr/local/bin", HOME=str(root/"home"), LANG="C.UTF-8",
                 XDG_RUNTIME_DIR=str(root/"run"),XDG_CONFIG_HOME=str(root/"config"),
                 XDG_STATE_HOME=str(root/"state"),XDG_CACHE_HOME=str(root/"cache"),
                 XDG_DATA_HOME=str(root/"data"),XDG_SESSION_TYPE="wayland",
                 WLR_BACKENDS="headless",WLR_RENDERER="pixman",WLR_LIBINPUT_NO_DEVICES="1")
        bus=root/"bus.conf"
        bus.write_text('<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>'
                       '<policy context="default"><allow own="*"/><allow send_destination="*"/>'
                       '<allow receive_sender="*"/></policy></busconfig>')
        proc=subprocess.run(["dbus-run-session","--config-file="+str(bus),"--",sys.executable,
                             __file__,"--private",str(root),
                             *(["--offer",args.offer] if args.offer else []),
                             *(["--parser",args.parser] if args.parser else [])],env=env)
        if proc.returncode:
            log=root/"test.log"
            if log.exists(): print(log.read_text(errors="replace")[-2000:],file=sys.stderr)
            raise SystemExit(proc.returncode)


if __name__ == "__main__":
    main()
