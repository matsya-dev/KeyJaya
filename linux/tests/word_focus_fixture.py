"""Private native-messaging registration and Hyprland-shaped IPC for the offline Chromium test."""
import hashlib
import json
import os
from pathlib import Path
import socket
import shutil
import sys
import threading

from word_focus_host import FakeCompositor, ORIGIN


def register_host(root, extension, manifest_path, binary):
    # In this private profile an unpacked extension's ID is derived from its
    # staging path. Adapt only that ID, then run the production binary and
    # native-messaging protocol unmodified.
    if not root.name.startswith("keyjaya-direct-") or Path(os.environ["XDG_RUNTIME_DIR"])!=root/"run":
        raise ValueError("expected a disposable keyboard test session")
    manifest=json.loads(manifest_path.read_text())
    assert manifest["allowed_origins"]==[ORIGIN] and binary.is_file()
    origin="chrome-extension://"+hashlib.sha256(os.fsencode(extension.resolve())).hexdigest()[:32].translate(
        str.maketrans("0123456789abcdef","abcdefghijklmnop"))+"/"
    docs=root/"profile/NativeMessagingHosts"; docs.mkdir(parents=True,exist_ok=True)
    wrapper=root/("staged-"+manifest["name"])
    wrapper.write_text("#!"+sys.executable+"\nimport os,sys\n"
        +f"if len(sys.argv)!=2 or sys.argv[1]!={origin!r}: sys.exit(1)\n"
        +f"os.execv({os.fspath(binary)!r},[{os.fspath(binary)!r},{ORIGIN!r}])\n")
    wrapper.chmod(0o700)
    manifest.update(path=str(wrapper),allowed_origins=[origin])
    (docs/(manifest["name"]+".json")).write_text(json.dumps(manifest))


def manifest_file(source,package,host):
    if package:
        return Path(package).parent/"etc/chromium/native-messaging-hosts"/(host+".json")
    return source/"packaging"/(host+".json")


def install_lookup(root,extension,source,build,package=None):
    if package:
        binary=Path(package)/"lib/keyjaya/keyjaya-word-lookup"
    elif build:
        # Install the *built* lookup under a prefix with the real repository
        # dictionary. Its executable-relative data path works on a clean CI
        # container with no KeyJaya already present on the host.
        binary=root/"lookup/lib/keyjaya/keyjaya-word-lookup"
        binary.parent.mkdir(parents=True)
        shutil.copy2(build/"dict/keyjaya-word-lookup",binary)
        (root/"lookup/share").symlink_to(root/"staging",target_is_directory=True)
    else:
        binary=Path("/usr/lib/keyjaya/keyjaya-word-lookup")
    register_host(root,extension,manifest_file(source,package,"org.keyjaya.word_lookup"),binary)


def install(stack, root, extension, source, package, send_keys):
    # Isolate everything under the fresh browser profile. No real compositor
    # or native-host registration is read, written or replaced.
    if not root.name.startswith('keyjaya-direct-') or Path(os.environ['XDG_RUNTIME_DIR'])!=root/'run':
        raise ValueError('expected a disposable keyboard test session')
    root=root.resolve()
    legacy=os.environ.get('HYPRLAND_INSTANCE_SIGNATURE')
    assert not legacy
    os.environ['HYPRLAND_INSTANCE_SIGNATURE']='fixture'
    shell=FakeCompositor(root/'run/hypr/fixture')
    def shortcut(command):
        for mods,key,keys in [('CTRL SHIFT','Left',(29,42,105)),('SHIFT','Left',(42,105)),
                              ('CTRL SHIFT','Up',(29,42,103)),('SHIFT','Right',(42,106)),
                              ('CTRL','z',(29,44)),('CTRL','i',(29,23)),('','Right',(106,)),('','BackSpace',(14,))]:
            expected=f'/dispatch hl.dsp.send_shortcut({{mods="{mods}",key="{key}",window="address:0x1234"}})'
            if command==expected.encode():
                threading.Thread(target=send_keys,args=(keys,),daemon=True).start()
                return
        raise ValueError('unexpected formatter command')
    shell.on_shortcut=shortcut
    launcher=Path(os.environ["XDG_DATA_HOME"])/"chromium-webapps/word-window"
    launcher.mkdir(parents=True)
    launcher.joinpath("manifest.json").write_text("{}")
    launcher_id=hashlib.sha256(os.fsencode(launcher)).hexdigest()[:32].translate(
        str.maketrans("0123456789abcdef","abcdefghijklmnop"))
    shell.state["class"]=f"chrome-{launcher_id}-Default"
    stack.callback(shell.close)
    clients=[]
    def accept():
        while not shell.stopped:
            try: s,_=shell.events.accept()
            except socket.timeout: continue
            except OSError: return
            clients.append(s); shell.clients.append(s)
    threading.Thread(target=accept,daemon=True).start()
    bins=(Path(package)/'lib/keyjaya/keyjaya-word-focus-host' if package else source/'packaging/keyjaya-word-focus-host')
    register_host(root,extension,manifest_file(source,package,"org.keyjaya.word_focus"),bins)
    return shell


def focus_record(root,effective=False):
    try:
        import time
        pid,expiry,detected,*applied=(root/'run/keyjaya-word-focus-v1').read_text().split()
        if int(expiry)>time.monotonic_ns() and int(pid)>0:
            return (applied[0] if applied else detected) if effective else detected
    except (OSError,ValueError): pass
    return None
