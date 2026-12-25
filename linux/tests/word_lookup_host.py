"""Test binary framing and ranked results with the same local executable as Word."""
import json
import os
from pathlib import Path
import select
import shutil
import struct
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'chrome-extension://bbhieakoiaichiopembhhleabgmladdp/'


def verify(exe):
    def run(data, *args):
        return subprocess.run([exe, *args], input=data, capture_output=True, timeout=6)
    def frame(data):
        return struct.pack("=I", len(data)) + data
    def lookup(token, key="token"):
        p = run(frame(json.dumps({key: token}).encode()), ORIGIN)
        assert p.returncode == 0 and p.stderr == b''
        assert len(p.stdout) >= 4 and struct.unpack("=I", p.stdout[:4])[0] == len(p.stdout)-4
        return json.loads(p.stdout[4:])
    def word(token):
        return lookup(token)["candidates"]
    for token, expected in (("raja",["rāja","rājā"]),("Raja",["Rāja","Rājā"]),("Krishna",["Kṛṣṇa"])):
        ranked = word(token)
        assert ranked[:len(expected)] == expected, (token, ranked)
        assert run((token+'\n').encode()).stdout.decode().splitlines() == ranked
    assert lookup("guru")["italic"] and not lookup("Krishna")["italic"]
    assert not lookup("Vyasa-puja")["italic"]
    assert word("1,020th") == ["one thousand twentieth"]
    assert word("Vyasa‑puja") == ["Vyāsa‑pūjā"]
    assert word("qzzzx") == []
    citation = "\n\nŚrī Caitanya-caritāmṛta 1.17.1-200"
    for suffix, length in (("R", 15392), ("VTR", 46384)):
        passage = lookup("CC1.17.1-200" + suffix, "reference")["passage"]
        assert passage.endswith(citation) and len(passage) == length + len(citation)
    assert lookup("CC1.999.1R", "reference") == {"passage": ""}
    for data in (b'{"reference":"CC1.17.1-201R"}', b'{"reference":"xx"}', b'{}', b'[]', b'{"token":null}', b'{"token":"raja","text":"other"}',
                 b'{"token":"one word"}', b'{"token":"raja\\u0000"}', b'{"token":"raja"}{}', b'{'):
        p = run(frame(data), ORIGIN)
        assert p.returncode and p.stdout == b'' and p.stderr == b'', data
    for data in (b'',b'\x01',struct.pack("=I",2000),struct.pack("=I",100)+b'{}'):
        assert run(data,ORIGIN).returncode != 0
    assert run(frame(b'{"token":"raja"}'), 'chrome-extension://'+'z'*32+'/').returncode != 0
    with tempfile.TemporaryDirectory() as config:
        env = {**os.environ, "XDG_CONFIG_HOME":config}
        cfg = Path(config) / "keyjaya"
        cfg.mkdir()
        file = cfg / "short-triggers.json"
        def replace(raw):
            tmp = cfg / "new.json"
            tmp.write_text(raw)
            tmp.replace(file)
        def personal(key):
            return subprocess.run([exe, "--personal-trigger"], input=key+"\n", text=True,
                                  capture_output=True, env=env, timeout=3)
        with subprocess.Popen([exe, ORIGIN], stdin=subprocess.PIPE, stdout=subprocess.PIPE, env=env) as watcher:
            def snapshot():
                assert select.select([watcher.stdout], [], [], 3)[0], "No trigger snapshot"
                size, = struct.unpack("=I", watcher.stdout.read(4))
                return json.loads(watcher.stdout.read(size))["triggers"]
            try:
                watcher.stdin.write(frame(b'{"watchTriggers":true}'))
                watcher.stdin.flush()
                assert snapshot() == []
                replace('{"Z7":"Śrī Guru!"}')
                assert snapshot() == [["Z7", "Śrī Guru!"]]
                assert personal("Z7").stdout == "Śrī Guru!"
                assert personal("z7").stdout == "" and personal("x y").returncode != 0
                replace('{"MD":null,"Z7":"Śrī Guru!"}')
                assert snapshot() == [["MD", None], ["Z7", "Śrī Guru!"]]
                for key, expected in (("MD", False), ("Z7", "Śrī Guru!"), ("SP", None)):
                    out = subprocess.check_output([exe,"--trigger-setting"],input=key+"\n",text=True,env=env)
                    assert json.loads(out) == expected
                replace('{"Z7":42}')
                assert not select.select([watcher.stdout], [], [], .35)[0]
                file.unlink()
                assert snapshot() == []
            finally:
                watcher.stdin.close()
                watcher.wait(timeout=3)
    print("PASS ranked local Word lookup, plain CLI parity, bounded native messages and extension origin")


if __name__ == "__main__":
    if len(sys.argv)==3 and sys.argv[2]=="--installed":
        verify(Path(sys.argv[1]).resolve())
    else:
        with tempfile.TemporaryDirectory(prefix="keyjaya-lookup-test-") as base:
            prefix=Path(base)/"usr"
            exe=prefix/"lib/keyjaya/keyjaya-word-lookup";exe.parent.mkdir(parents=True)
            shutil.copy2(sys.argv[1],exe)
            data=prefix/"share/fcitx5/keyjaya";data.parent.mkdir(parents=True)
            data.symlink_to(ROOT/"data/upstream",target_is_directory=True)
            verify(exe)
