"""Run offline pacman transactions and start the installed tray in isolated profiles."""
import json
import os
from pathlib import Path
import re
import shutil
import struct
import subprocess
import time


PACKAGE = "fcitx5-keyjaya"
DEFAULTS = dict(version=1, mode="auto", wordKey="ControlLeft", letterKey="Backquote",
                paused=False, spelling=False, contractions=False, italics=False)


def output(*args, **kwargs):
    return subprocess.check_output(args, text=True, **kwargs).strip()


def install(root, archive, expected):
    db = root / "var/lib/pacman"
    cache = root / "var/cache/pacman/pkg"
    db.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    conf = root / "pacman.conf"
    conf.write_text("[options]\nArchitecture = auto\nLocalFileSigLevel = Optional\n")
    options = ["--config", conf, "--root", root, "--dbpath", db, "--cachedir", cache,
               "--logfile", root / "pacman.log"]
    assert output("pacman", "-Qp", archive) == f"{PACKAGE} {expected}", archive

    # The test binaries run against the host libraries. Have pacman resolve the
    # archive's constraints using those actual installed dependency versions.
    metadata = output("bsdtar", "-xOf", archive, ".PKGINFO")
    deps = [re.split(r"[<>=]", line.removeprefix("depend = "))[0]
            for line in metadata.splitlines() if line.startswith("depend = ")]
    installed = output("pacman", "-Q", *deps).splitlines()
    versions = [arg for entry in installed
                for arg in ("--assume-installed", entry.replace(" ", "="))]
    subprocess.run(["fakeroot", "--", "pacman", *options, "-U", "--noconfirm",
                    *versions, archive], check=True)
    assert output("pacman", *options, "-Q", PACKAGE) == f"{PACKAGE} {expected}"
    subprocess.run(["pacman", *options, "-Qk", PACKAGE], check=True)
    version = expected.split("-")[0]
    assert output(root / "usr/bin/keyjaya-tray", "--version") == f"KeyJaya tray {version}"
    direct = root / "usr/share/keyjaya/word-direct"
    manifest = json.loads((direct / "manifest.json").read_bytes())
    assert manifest["version"] == version
    assert {p.name for p in direct.glob("worker-*.js")} == {manifest["background"]["service_worker"]}
    assert f"Version={version}" in (root / "usr/share/fcitx5/addon/keyjaya.conf").read_text().splitlines()


def tray_start(root, home):
    runtime = home / "run"
    runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
    env = dict(PATH=os.defpath, LANG="C.UTF-8", HOME=str(home), XDG_CONFIG_HOME=str(home / ".config"),
               XDG_RUNTIME_DIR=str(runtime), XDG_DATA_DIRS=f"{root}/usr/share:/usr/share",
               QT_QPA_PLATFORM="offscreen", DBUS_SESSION_BUS_ADDRESS=f"unix:path={runtime}/no-desktop-bus")
    tray = root / "usr/bin/keyjaya-tray"
    with subprocess.Popen([tray, "--autostart"], env=env) as process:
        try:
            deadline = time.monotonic() + 6
            while not (runtime / "keyjaya/tray.sock").is_socket():
                if process.poll() is not None or time.monotonic() >= deadline:
                    raise RuntimeError(f"Packaged tray did not start for {home.name}")
                time.sleep(.04)
            return json.loads(output(tray, "--status", env=env))
        finally:
            process.terminate()
            process.wait(timeout=5)


def trigger_snapshot(root, home):
    # Use the same native subscription as Word, then close stdin after the
    # request so the helper exits after sending its initial snapshot.
    helper = root / "usr/lib/keyjaya/keyjaya-word-lookup"
    request = b'{"watchTriggers":true}'
    frame = struct.pack("=I", len(request)) + request
    env = {**os.environ, "HOME":str(home), "XDG_CONFIG_HOME":str(home / ".config")}
    reply = subprocess.check_output([helper, "chrome-extension://bbhieakoiaichiopembhhleabgmladdp/"],
                                    input=frame, env=env, timeout=8)
    assert len(reply) >= 4 and struct.unpack("=I", reply[:4])[0] == len(reply)-4
    return dict(json.loads(reply[4:])["triggers"])


def optional_bytes(path):
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return None


def check_installations(work, package, version, previous, settings):
    fresh = work / "fresh"
    install(fresh, package, version)
    fresh_home = fresh / "home/new-user"
    assert tray_start(fresh, fresh_home) == DEFAULTS
    assert trigger_snapshot(fresh, fresh_home) == {}
    print("PASS fresh pacman install, component versions and first tray startup", flush=True)
    if previous is None:
        print("Upgrade scenario omitted: provide a previous release with --upgrade-from.", flush=True)
        return

    upgrade = work / "upgrade"
    previous_version = output("pacman", "-Qp", previous).split()[1]
    assert previous_version in ("0.4.1-1", "0.5.0-1", "0.5.1-1", "0.6.0-1"), previous_version
    install(upgrade, previous, previous_version)
    shutil.copytree(upgrade / "usr/share/keyjaya/word-direct", work / "previous-extension")
    custom = {**DEFAULTS, "mode":"balaram", "wordKey":"Ctrl+F9", "letterKey":"Alt+L", "contractions":True}
    overrides = {"SG7":"Śrī Guru", "MD":"Existing override", "SP":None}
    profiles = {"custom": (json.dumps(custom).encode(), json.dumps(overrides, ensure_ascii=False).encode())}
    if settings is not None:
        profiles["desktop-copy"] = (settings.read_bytes(), optional_bytes(settings.with_name("short-triggers.json")))

    before = {}
    for name, (control_bytes, trigger_bytes) in profiles.items():
        home = upgrade / "home" / name
        config = home / ".config/keyjaya"
        config.mkdir(parents=True, mode=0o700)
        for filename, contents in (("control.json", control_bytes), ("short-triggers.json", trigger_bytes)):
            if contents is not None:
                path = config / filename
                path.write_bytes(contents)
                path.chmod(0o600)
        before[name] = tray_start(upgrade, home)
        supplied = json.loads(control_bytes)
        assert before[name] == {key:supplied.get(key, default) for key, default in DEFAULTS.items()}, name
        if previous_version in ("0.5.1-1", "0.6.0-1"):
            assert trigger_snapshot(upgrade, home) == (json.loads(trigger_bytes) if trigger_bytes is not None else {}), name

    install(upgrade, package, version)
    assert f"[ALPM] upgraded {PACKAGE} ({previous_version} -> {version})" in (upgrade / "pacman.log").read_text()
    if previous_version in ("0.5.1-1", "0.6.0-1"):
        script = "process.stdout.write(JSON.stringify(require(process.argv[1]).triggers))"
        old = json.loads(output("node", "-e", script, work / "previous-extension/encoding-data.js"))
        current = json.loads(output("node", "-e", script, upgrade / "usr/share/keyjaya/word-direct/encoding-data.js"))
        assert old and all(current.get(key) == value for key, value in old.items())
        print(f"PASS all {len(old)} bundled {previous_version} triggers preserved in Unicode and Legacy", flush=True)
    for name, (control_bytes, trigger_bytes) in profiles.items():
        home = upgrade / "home" / name
        config = home / ".config/keyjaya"
        after = tray_start(upgrade, home)
        triggers = trigger_snapshot(upgrade, home)
        assert (config / "control.json").read_bytes() == control_bytes, name
        assert optional_bytes(config / "short-triggers.json") == trigger_bytes, name
        assert triggers == (json.loads(trigger_bytes) if trigger_bytes is not None else {}), name
        assert after == before[name], name
        print(f"PASS {previous_version} upgrade ({name}): settings and triggers preserved byte-for-byte, "
              f"mode={after['mode']}, word={after['wordKey']}, letter={after['letterKey']}, "
              f"trigger entries={len(triggers)}", flush=True)
    return upgrade
