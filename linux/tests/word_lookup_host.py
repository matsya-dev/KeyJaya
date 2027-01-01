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
    assert not lookup("Vyasa-puja")["italic"] and not lookup("Prabhupada")["italic"]
    assert word("1,020th") == ["one thousand twentieth"]
    assert word("Vyasa‑puja") == ["Vyāsa‑pūjā"]
    assert word("qzzzx") == []
    citation = "\n\nŚrī Caitanya-caritāmṛta 1.17.1-200"
    for suffix, length in (("R", 15392), ("VTR", 46384)):
        passage = lookup("CC1.17.1-200" + suffix, "reference")["passage"]
        assert passage.endswith(citation) and len(passage) == length + len(citation)
    assert lookup("CC1.999.1R", "reference") == {"passage": ""}
    def styled_reference(ref):
        runs=lookup(ref,"styledReference")["runs"]
        assert "".join(text for text,_ in runs)==lookup(ref,"reference")["passage"]
        return runs
    verse=lookup("BG1.1","reference")["passage"]
    translation=lookup("BG1.1T","reference")["passage"]
    assert styled_reference("BG1.1VTR")==[[verse,True],["\n\n"+translation+"\n\nBhagavad-gītā 1.1",False]]
    assert [s for s,i in styled_reference("BG18.1TR") if i]==["tyāga","sannyāsa"]
    assert [s for s,i in styled_reference("BG12.10TR") if i]==["bhakti-yoga"]
    assert styled_reference("CC1.999.1R")==[]
    for suffix in ("R","VTR"):
        runs=styled_reference("CC1.17.1-200"+suffix)
        assert runs[0][1] and not runs[-1][1] and runs[-1][0].endswith(citation)
    assert lookup(["balaram","balaram","Kåñëa","rāja","raja","K"], "words") == ["Kåñëa","räja","räja","Kåñëa"]
    assert lookup(["unicode","unicode","Kåñëa","Kṛṣṇa","raja","café","mañana"], "words") == ["Kṛṣṇa","Kṛṣṇa","rāja","café","mañana"]
    assert lookup(["unicode","plain","mañana","café","pañca","räjä"], "words") == ["mañana","café","panca","raja"]
    assert word("Kauravas")[0] == "Kauravas"
    assert lookup(["unknown","unicode","kñatriya","puruña","Kurukñetra","pañca","yajña","sañjaya"],
                  "words") == ["kṣatriya","puruṣa","Kurukṣetra","pañca","yajña","sañjaya"]
    assert lookup(["balaram","unicode","zzäñçé"],"words") == ["zzāṣśī"]
    assert lookup(["unicode","balaram","José","vis-à-vis","déjà","mañana","pañca","yajña","sañjaya"],
                  "words") == ["José","vis-à-vis","déjà","mañana","païca","yajïa","saïjaya"]
    assert lookup(["balaram","plain","räja","K","rāja"], "words") == ["raja","Krsna","raja"]
    for source,expected in (("unicode","rāja"),("balaram","räja"),("plain","raja")):
        styled = lookup(["balaram",source,"raja","räja","guru","and","K","SP","Guru","Vyasa-puja","guru‑bhakti"], "styledWords")
        assert styled[:4] == [[expected,True],[expected,True],["guru",True],["and",False]]
        assert [italic for text,italic in styled[4:]] == [False,False,False,False,True]
    for data in (b'{"styledWords":["unicode","unicode","two--words"]}', b'{"styledWords":["unicode","unicode","raja-"]}',
                 b'{"words":["unicode","auto","raja"]}', b'{"words":["unicode","unicode","two words"]}',
                 b'{"words":["bogus","unicode","raja"]}', b'{"words":[]}', b'{"reference":"CC1.17.1-201R"}', b'{"reference":"xx"}', b'{}', b'[]', b'{"token":null}', b'{"token":"raja","text":"other"}',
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
