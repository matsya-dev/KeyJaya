"""Verify isolated per-user TLS, loopback asset serving, same-origin lookup, and removal."""
from functools import partial
import http.client
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
PREFIX = Path(os.environ["KEYJAYA_TEST_PREFIX"]).resolve() if "KEYJAYA_TEST_PREFIX" in os.environ else None
if PREFIX and (PREFIX / "usr").is_dir():
    PREFIX /= "usr"
bin_dir = PREFIX / "bin" if PREFIX else ROOT / "packaging"
setup = bin_dir / "keyjaya-setup-word"
loader = SourceFileLoader("keyjaya_word_server", str(bin_dir / "keyjaya-word-server"))
server = module_from_spec(spec_from_loader(loader.name, loader))
loader.exec_module(server)


def main():
    with tempfile.TemporaryDirectory(prefix="keyjaya-word-test-") as tmp:
        root = Path(tmp)
        env = {**os.environ, "HOME": tmp, "XDG_DATA_HOME": str(root / ".local/share"),
               "XDG_CONFIG_HOME": str(root / ".config"), "XDG_CACHE_HOME": str(root / ".cache")}
        run = partial(subprocess.run, env=env, check=True, capture_output=True, timeout=30)
        run([setup, "--certificate-only"])
        tls_dir = root / ".local/share/keyjaya/word-tls"
        cert, key = tls_dir / "localhost.pem", tls_dir / "localhost.key"
        original = cert.read_bytes()
        assert key.stat().st_mode & 0o777 == 0o600
        assert tls_dir.stat().st_mode & 0o777 == 0o700
        extensions = run(["openssl", "x509", "-in", cert, "-text", "-noout"]).stdout
        assert b"CA:FALSE" in extensions and b"DNS:localhost" in extensions
        db = "sql:" + str(root / ".local/share/pki/nssdb")
        assert b"P,," in run(["certutil", "-L", "-d", db]).stdout
        run([setup, "--certificate-only"])
        assert original == cert.read_bytes()

        assets = root / "www"
        assets.mkdir()
        (assets / "taskpane.html").write_text("<title>KeyJaya TLS test passed</title>")
        (assets / "manifest.xml").write_text("<Manifest />")
        (assets / "unserved.pem").symlink_to(cert)
        helper = root / "lookup"
        helper.write_text("#!/usr/bin/python3\nimport sys\n"
                          "if sys.argv[1:] == ['--trigger-setting']:\n"
                          "    import json\n    print(json.dumps({'QJ7':'Śrī Guru','MD':False}[input()]))\n"
                          "else:\n    assert input() == 'Krishna'\n    print('Kṛṣṇa')\n")
        helper.chmod(0o700)
        marker = b"<title>KeyJaya TLS test passed</title>"
        if PREFIX:
            assets = PREFIX / "share/keyjaya/word"
            installed = str(PREFIX / "lib/keyjaya/keyjaya-word-lookup")
            config = Path(env["XDG_CONFIG_HOME"]) / "keyjaya"
            config.mkdir(exist_ok=True, parents=True)
            (config / "short-triggers.json").write_text('{"QJ7":"Śrī Guru","MD":null}')
            helper.write_text("#!/usr/bin/python3\nimport os,sys\n"
                              f"os.environ['XDG_CONFIG_HOME']={str(config.parent)!r}\n"
                              f"os.execv({installed!r},[{installed!r},*sys.argv[1:]])\n")
            marker = b"<title>KeyJaya for Word</title>"
        client_tls = ssl.create_default_context(cafile=str(cert))
        with server.Server(("127.0.0.1", 0), partial(server.Handler, root=assets)) as srv:
            srv.lookup = str(helper)
            srv.controls = root / "control.json"
            srv.tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            srv.tls.load_cert_chain(cert, key)
            port = srv.server_port
            assert srv.socket.getsockname() == ("127.0.0.1", port)
            worker = Thread(target=srv.serve_forever, daemon=True)
            worker.start()

            def request(method, path, data=None, headers=None):
                conn = http.client.HTTPSConnection("localhost", port, context=client_tls, timeout=4)
                try:
                    conn.request(method, path, data, headers or {})
                    resp = conn.getresponse()
                    body = resp.read()
                    if method in {"GET", "HEAD"} and resp.status == 200:
                        assert resp.getheader("Access-Control-Allow-Origin") == "*"
                    if method == "POST":
                        assert resp.getheader("Access-Control-Allow-Origin") is None
                    return resp.status, body
                finally:
                    conn.close()
            try:
                assert request("GET", "/taskpane.html?test=1") == (200, (assets / "taskpane.html").read_bytes())
                assert request("HEAD", "/manifest.xml") == (200, b"")
                assert request("GET", "/unserved.pem")[0] == 404
                assert request("GET", "/taskpane.html", headers={"Host": "other.invalid"})[0] == 400
                headers = {"Origin": f"https://localhost:{port}", "Content-Type": "application/json"}
                assert request("POST", "/plain-mode", b"{}", headers) == (200, b"false")
                srv.controls.write_text('{"version":1,"mode":"plain"}')
                assert request("POST", "/plain-mode", b"{}", headers) == (200, b"true")
                ok = json.dumps({"token": "Krishna"}).encode()
                status, data = request("POST", "/lookup", ok, headers)
                assert status == 200 and json.loads(data)[0] == "Kṛṣṇa"
                trigger = json.dumps({"token":"QJ7"})
                status, data = request("POST", "/personal-trigger", trigger, headers)
                assert status == 200 and json.loads(data) == "Śrī Guru"
                status, data = request("POST", "/personal-trigger", '{"token":"MD"}', headers)
                assert status == 200 and json.loads(data) is False
                assert request("POST", "/personal-trigger", '{"token":"two words"}', headers)[0] == 400
                assert request("POST", "/personal-trigger", trigger, {**headers, "Origin":"https://example.org"})[0] == 403
                for token in ("", "two words", "K\n", "S" * 97, 1):
                    assert request("POST", "/lookup", json.dumps({"token": token}), headers)[0] == 400
                assert request("POST", "/lookup", ok, {"Content-Type": "application/json"})[0] == 403
                assert request("POST", "/lookup", ok, {**headers, "Content-Type": "text/plain"})[0] == 415
                if "--chromium" in sys.argv:
                    browser = shutil.which("chromium") or shutil.which("google-chrome")
                    argv = [browser, "--headless", "--disable-gpu", "--disable-background-networking",
                            "--disable-extensions", "--no-first-run", "--disable-sync",
                            "--proxy-server=http://127.0.0.1:9", "--proxy-bypass-list=localhost",
                            f"--user-data-dir={root / 'browser'}", "--dump-dom",
                            f"https://localhost:{port}/taskpane.html"]
                    # Keep real session services out of this disposable browser profile.
                    env.update(DBUS_SESSION_BUS_ADDRESS="unix:path=/dev/null")
                    untrusted = root / "untrusted"
                    untrusted.mkdir()
                    untrusted_env = {**env, "HOME": str(untrusted),
                                     "XDG_DATA_HOME": str(untrusted / ".local/share"),
                                     "XDG_CONFIG_HOME": str(untrusted / ".config")}
                    untrusted_argv = [arg if not arg.startswith("--user-data-dir=") else
                                      f"--user-data-dir={untrusted / 'browser'}" for arg in argv]
                    rejected = run(untrusted_argv, env=untrusted_env)
                    assert marker not in rejected.stdout
                    assert (b"ERR_CERT_AUTHORITY_INVALID" in rejected.stdout or
                            b"net_error -202" in rejected.stderr), rejected.stderr[-1200:]
                    result = run(argv)
                    assert marker in result.stdout, result.stdout[-1000:]
                    print("Disposable Chromium profile accepted the pinned localhost leaf certificate.")
            finally:
                srv.shutdown()
                worker.join()
        run([setup, "--certificate-only", "--remove"])
        assert not cert.exists() and not key.exists()
        assert b"KeyJaya Word" not in run(["certutil", "-L", "-d", db]).stdout
    print("PASS local Word TLS, asset service, token lookup and removal")


if __name__ == "__main__":
    main()
