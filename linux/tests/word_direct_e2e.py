#!/usr/bin/env python3
"""Test real Word extension keystrokes with a disposable Chromium, Sway, Fcitx and Word-format HTML fixture."""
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
import subprocess as sp
import sys
import tempfile
import threading
import time

from word_clipboard_e2e import wait_for
from personal_trigger_cases import edit_trigger, personal_trigger_cases
from word_dictionary_cases import check_dictionary
from word_direct_cases import run as run_font_cases
from scripture_cases import run_word_references
from word_focus_fixture import install as install_focus_host, install_lookup, focus_record

HERE = Path(__file__).resolve().parent
SRC = HERE.parent
FIXTURE = (HERE/"word_direct_fixture.html").read_bytes() + (HERE/"word_direct_cases.html").read_bytes()
RIBBON = b"""<!doctype html><div role="toolbar"><button id="Italic" aria-pressed="false">Italic</button></div>
<script>addEventListener('message',e=>{
  if(e.origin==='https://word.cloud.microsoft' && typeof e.data==='boolean')
    document.querySelector('button').setAttribute('aria-pressed',String(e.data));
});</script>"""


def run_private(root, args):
    procs = []
    run = root/"run"
    def bg(name, cmd, **kw):
        with (root/(name + ".log")).open("w") as log:
            proc = sp.Popen(cmd, start_new_session=True, stderr=log, **{"stdout":log, **kw})
        procs.append(proc)
        return proc
    def stop():
        # Shut the compositor down last so Fcitx and Chromium can disconnect.
        for p in reversed(procs):
            try: os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError: pass
            try: p.wait(timeout=3)
            except sp.TimeoutExpired: os.killpg(p.pid, signal.SIGKILL); p.wait()
    with contextlib.ExitStack() as stack:
        stack.callback(stop)
        conf = root/"sway.conf"
        conf.write_text('xwayland disable\nfocus_follows_mouse no\nmouse_warping none\noutput HEADLESS-1 mode 1024x768\n')
        bg("sway", ["sway", "-c", str(conf)])
        os.environ["WAYLAND_DISPLAY"] = wait_for(lambda: next((p.name for p in run.glob("wayland-*") if p.is_socket()),None),"private display")
        os.environ["SWAYSOCK"] = str(wait_for(lambda: next(run.glob("sway-ipc*.sock"),None),"private Sway IPC"))
        kb = bg("keyboard", [str(root/"keyboard")], stdin=sp.PIPE,stdout=sp.PIPE,text=True,bufsize=1)
        def read_reply():
            if not select.select([kb.stdout],[],[],5)[0]: raise RuntimeError("Private virtual keyboard timed out")
            return kb.stdout.readline().strip()
        assert read_reply() == "READY"
        keyboard_lock=threading.Lock()
        def ev(k, pressed):
            with keyboard_lock:
                kb.stdin.write(f"{k} {int(pressed)}\n"); kb.stdin.flush()
                assert read_reply() == "OK"
        def tap(k): ev(k, True); time.sleep(.025); ev(k, False)
        def chord(mod,k): ev(mod, True); tap(k); ev(mod, False)
        f = bg("fcitx", ["fcitx5","-D","-k","--disable","all","--enable","keyboard,dbus,dbusfrontend,keyjaya,wayland,waylandim", "--verbose","key_trace=5"])
        wait_for(lambda: sp.run(["fcitx5-remote","--check"],capture_output=True,timeout=2).returncode==0,"private Fcitx")
        so = (Path(os.environ["FCITX_ADDON_DIRS"].split(":")[0])/"libkeyjaya.so").resolve()
        wait_for(lambda: f" {so}\n" in Path(f"/proc/{f.pid}/maps").read_text(),"tested Fcitx KeyJaya addon")

        # The private browser resolves only this host, only to our loopback
        # fixture. The ephemeral certificate pin lives on this command line.
        class Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                payload={"/fixture":FIXTURE,"/ribbon":RIBBON}.get(self.path)
                if payload is None: self.send_error(404); return
                self.send_response(200)
                self.send_header("Content-Type","text/html;charset=utf-8")
                self.send_header("Content-Length",str(len(payload))); self.end_headers()
                self.wfile.write(payload)
            def log_message(self,*args): pass
        key, cert = root/"tls.key",root/"tls.pem"
        sp.run(["openssl","req","-new","-x509","-newkey","ec","-pkeyopt","ec_paramgen_curve:P-256",
                "-keyout",key,"-out",cert,"-noenc","-subj","/CN=Word gesture fixture","-days","1"],
               stdout=sp.DEVNULL,stderr=sp.DEVNULL,check=True)
        pub = sp.check_output(["openssl","pkey","-in",key,"-pubout","-outform","DER"])
        pin = base64.b64encode(hashlib.sha256(pub).digest()).decode()
        class FixtureServer(http.server.ThreadingHTTPServer):
            def handle_error(self, request, client_address):
                # Chromium may discard its preconnected TLS socket on restart.
                if not isinstance(sys.exc_info()[1], (BrokenPipeError, ConnectionResetError)):
                    super().handle_error(request, client_address)
        server = FixtureServer(("127.0.0.1",0),Handler)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); tls.load_cert_chain(cert,key)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        threading.Thread(target=server.serve_forever,daemon=True).start()
        stack.callback(server.server_close); stack.callback(server.shutdown)
        ext = args.extension
        if not ext:
            ext = root/"extension"; shutil.copytree(SRC/"word-direct",ext)
            sp.run([sys.executable, SRC/"dict/generate-corrections.py", ext/"corrections-data.js"],check=True)
            for fn in ("encoding.js","encoding-data.js"): shutil.copyfile(SRC/"word-addin"/fn,ext/fn)
        for fn in json.loads((ext/"manifest.json").read_text())["content_scripts"][0]["js"]:
            assert (ext/fn).is_file(), f"Missing extension script {fn}"
        install_lookup(root,ext,SRC,args.build,os.getenv("KEYJAYA_TEST_PREFIX"))
        format_gate=None
        def formatter_keys(keys):
            gate=format_gate
            if gate and keys==gate[0] and not gate[1].is_set():
                gate[1].set()
                gate[2].wait(1)
            for k in keys: ev(k,True)
            time.sleep(.012)
            for k in reversed(keys): ev(k,False)
        shell=install_focus_host(stack,root,ext,SRC,os.getenv("KEYJAYA_TEST_PREFIX"),formatter_keys) if args.focus_host else None
        host="word.cloud.microsoft"
        command = ["chromium","--ozone-platform=wayland","--no-first-run","--no-default-browser-check",
            "--disable-background-networking","--disable-component-update","--disable-dev-shm-usage","--disable-gpu",
            "--disable-sync","--password-store=basic","--no-proxy-server","--user-data-dir="+str(root/"profile"),
            "--load-extension="+str(ext),"--disable-extensions-except="+str(ext),
            "--ignore-certificate-errors-spki-list="+pin,
            f"--host-resolver-rules=MAP {host} 127.0.0.1:{server.server_port}, MAP word-edit.officeapps.live.com 127.0.0.1:{server.server_port}, MAP * ~NOTFOUND"]
        if args.wayland_ime: command += ["--enable-wayland-ime","--wayland-text-input-version=3"]
        bg("chromium", [*command, f"--app=https://{host}/fixture"])
        def app_windows():
            tree=json.loads(sp.check_output(["swaymsg","-r","-t","get_tree"]))
            nodes=[tree]; found=[]
            while nodes:
                n=nodes.pop()
                if n.get("app_id"): found.append(n)
                nodes.extend(n.get("nodes",[])+n.get("floating_nodes",[]))
            return found
        def app_window():
            return next((w for w in app_windows() if w.get("focused")),{})
        def window_command(id,op):
            res=json.loads(sp.check_output(["swaymsg","-r",f"[con_id={int(id)}] {op}"]))
            assert all(x["success"] for x in res),res
        def app_title(): return app_window().get("name") or ""
        def status():
            t=app_title()
            return json.JSONDecoder().raw_decode(t[3:])[0] if t.startswith("KJ ") else []
        def expect(message, check):
            try:
                return wait_for(lambda: (s if (s := status()) and check(s) else None),message,7)
            except RuntimeError as e:
                logs=(root/"fcitx.log").read_text(errors="replace").splitlines()
                trace=[x for x in logs if "Control_L" in x and "program:" in x][-4:]
                surfaces=[(w["app_id"],w["name"],w["focused"],w["rect"]) for w in app_windows()]
                if args.format_only:
                    print("Private formatter requests:", shell.format_commands,flush=True)
                    ext_id=hashlib.sha256(os.fsencode(ext.resolve())).hexdigest()[:32].translate(
                        str.maketrans("0123456789abcdef","abcdefghijklmnop"))
                    sp.run(["chromium","--ozone-platform=wayland","--user-data-dir="+str(root/"profile"),
                            "--app=chrome-extension://"+ext_id+"/diagnostics.html#inspect"],capture_output=True,timeout=8)
                    time.sleep(1.3);print("Private formatter status:",app_title(),flush=True)
                raise AssertionError(f"{message} — observed fixture state {status()!r}, lease {focus_record(root)!r}, private windows {surfaces}, private Fcitx {trace}") from e
        def content(text, caret, font):
            s=expect(f"{text!r} in {font} with caret {caret}",
                     lambda x: x[:4] == [text, text, caret, font])
            return s
        def focus_editor(force=False):
            old=expect("private fixture window for a pointer click",lambda _:True)
            if not force and old[10] and (not args.focus_host or focus_record(root)):
                return old
            old_clicks=old[9]; due=0; win_id=app_window()["id"]
            def confirmed():
                nonlocal due
                window=next((w for w in app_windows() if w["id"]==win_id),{})
                title=window.get("name","")
                if not title.startswith("KJ "): return False
                s=json.JSONDecoder().raw_decode(title[3:])[0]
                if s[4]!=old[4] or s[:2]!=old[:2]: return False
                if window["focused"] and s[9]>old_clicks and s[10]: return s
                if time.monotonic()>=due:
                    window_command(win_id,"focus")
                    # Sway may focus its workspace briefly after a window closes.
                    # Keep using the exact remaining fixture, including while
                    # no other window is focused, to restore its input surface.
                    r=window["rect"]
                    x,y=r["x"]+int(.74*r["width"]),r["y"]+int(.55*r["height"])
                    kb.stdin.write(f"click {x} {y}\n");kb.stdin.flush()
                    assert read_reply()=="OK"
                    due=time.monotonic()+.35
                return False
            return wait_for(confirmed,"trusted pointer focus on the exact Word fixture",10)
        def reset(sc,font):
            # Chromium publishes the document title before the navigation has
            # fully handed keyboard focus to the loaded frame. Retry only the
            # test page's idempotent reset hotkey while that exact document
            # and previous saved fixture state are still displayed.
            old=focus_editor()
            due=attempts=0
            def fresh(s):
                nonlocal due,attempts
                if s[4]!=old[4]: return False
                if s[5]>old[5]: return s[:4]==["().","().",1,font]
                if s[:2]==old[:2] and time.monotonic()>=due:
                    if attempts: focus_editor(force=True)
                    tap(sc); due=time.monotonic()+.45; attempts+=1
                return False
            expect("fresh fixture",fresh)
            if args.focus_host:
                wait_for(lambda:focus_record(root)==("balaram" if sc==60 else "unicode"),"Word focus lease for reset")
            return content("().",1,font)
        def clipboard():
            r=sp.run(["wl-paste","--no-newline","--type","text/plain"],capture_output=True,timeout=2)
            return r.stdout.decode() if r.returncode==0 else None
        expect("Word fixture editor",lambda x:x[0]=="().")
        if args.focus_host:
            focus_editor()
            wait_for(lambda: focus_record(root)=="balaram","extension's authenticated ScaGoudy lease")
            # Same fixture text and key events. Only a nominated browser IC
            # suppresses the native edit while the extension owns the document.
            for app, response in (("chromium","delegated"),("chrome-word.cloud.microsoft__fixture-Default","delegated"),("gtk-text-editor","native")):
                sp.run([root/"dbus-focus-probe",app,response],check=True)
            print("PASS native Fcitx delegates Word gestures and keeps other apps enabled",flush=True)
            # Real native replies deliver tray settings to the extension.
            # Test file and clipboard live in the isolated account.
            config=root/"config/keyjaya/control.json"
            config.parent.mkdir(exist_ok=True)
            defaults={"version":1,"paused":False,"mode":"auto","wordKey":"ControlLeft","letterKey":"Backquote"}
            def set_controls(**opts):
                cfg={**defaults,**opts}
                tmp=config.with_suffix(".tmp"); tmp.write_text(json.dumps(cfg)); tmp.replace(config)
                # First refresh reads the file and sends a native response.
                # The next heartbeat acknowledges browser-side application.
                marker=run/"keyjaya-word-focus-v1"
                def generation():
                    try: return marker.stat().st_mtime_ns
                    except FileNotFoundError: return 0
                for _ in range(2):
                    old=generation(); wait_for(lambda:generation()>old,"focus settings heartbeat")
                return cfg
            if args.references_only:
                set_controls(mode="auto",italics=True)
                run_word_references(reset, tap, chord, expect)
                return
            if args.personal_only:
                keycodes = {"Q":16, "J":36, "7":8, "M":50, "D":32}
                def check_personal(key, unicode, legacy, plain):
                    for mode, hotkey, font, output in (("auto",60,"ScaGoudy",legacy),
                                                      ("auto",61,"Aptos",unicode),
                                                      ("plain",60,"ScaGoudy",plain)):
                        set_controls(mode=mode)
                        reset(hotkey,font)
                        for char in key:
                            if char.isupper(): chord(42,keycodes[char])
                            else: tap(keycodes[char])
                        content("("+key+").",len(key)+1,font)
                        tap(29)
                        if output is not None:
                            content("("+output+").",len(output)+1,font)
                            tap(14)
                            content("("+key+").",len(key)+1,font)
                        tap(45)
                        content("("+key+"x).",len(key)+2,font)
                edit_trigger(args.build,key="SG7",expansion="Śrī Guru")
                try:
                    set_controls()
                    for type_during_undo in (False,True):
                        chord(29,61)  # Ctrl+F3 opens SG7 as a whole ScaGoudy paragraph.
                        content("SG7",3,"ScaGoudy")
                        tap(29)
                        content("Çré\u00a0Guru",8,"ScaGoudy")
                        if type_during_undo:
                            format_gate=((14,),threading.Event(),threading.Event())
                            try:
                                tap(14)
                                assert format_gate[1].wait(2),"Word never received the selected deletion"
                                chord(42,2)
                            finally:
                                format_gate[2].set()
                                format_gate=None
                        else:
                            tap(14)
                            content("SG7",3,"ScaGoudy")
                            chord(42,2)
                        content("SG7!",4,"ScaGoudy")
                    navigation=status()[4]
                    chord(29,19)
                    expect("saved ScaGoudy trigger and punctuation after reload",
                           lambda s:s[4]>navigation and s[:2]==["SG7!","SG7!"] and s[3]=="ScaGoudy")
                finally:
                    edit_trigger(args.build,old="SG7")
                personal_trigger_cases(args.build,check_personal)
                print("PASS personal trigger edits, encoding, saved text, caret and undo in Word",flush=True)
                return
            set_controls(mode="balaram",italics=True)
            def upright_phrase(s):
                return s[0].replace("\u00a0"," ")=="räja and more" and s[1]==s[0] and "".join(s[11])=="räja"
            for scenario in (66,88):  # Word proofing, then proofing with delayed native selection.
                ev(42,True);chord(56,scenario);ev(42,False)
                expect("fresh ScaGoudy word before proofing",lambda s:s[:3]==["raja","raja",4])
                tap(29)
                expect("italic word before proofing",lambda s:s[12] and s[:3]==["räja","räja",4])
                for keys in ((57,30,49,32),(57,50,24,19,18)):
                    for key in keys:
                        ev(key,True);ev(key,False);time.sleep(.008)
                    time.sleep(.24)
                expect("following text first paints upright",lambda s:upright_phrase(s) and not s[15])
                expect("all three proofed spans return upright with the caret at the end",
                       lambda s:s[15] and upright_phrase(s) and s[2]==13 and not s[14])
                nav=status()[4];chord(29,19)
                expect("only the converted word is saved italic after late proofing",lambda s:s[4]>nav and upright_phrase(s))
                focus_editor()
            print("PASS delayed Word proofing and native selection in ScaGoudy, including save and reload",flush=True)
            chord(56,66)  # Alt+F8 batches successive typing into one Word repaint.
            expect("fresh ScaGoudy word before batched typing",lambda s:s[:3]==["raja","raja",4])
            tap(29)
            expect("confirmed italic word before typing the next words",lambda s:s[12] and s[:3]==["räja","räja",4])
            time.sleep(.22)
            for key in (57,30,49,32,57,50,24,19,18):
                ev(key,True);ev(key,False);time.sleep(.008)
            expect("batched following words are upright, ordered and saved",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and more" and s[1]==s[0] and s[2]==13 and "".join(s[11])=="räja")
            for delay in (.05, .04, .02, 0):
                chord(29,66)
                expect("fresh ScaGoudy word for fast typing",lambda s:s[:3]==["raja","raja",4])
                tap(29)
                time.sleep(delay)
                for key in (57,30,49,32):  # Type " and" without waiting for formatting.
                    ev(key,True);ev(key,False);time.sleep(.008)
                expect(f"fast typing {delay}s after Ctrl preserves the phrase and caret",lambda s:
                       s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                       "".join(s[11])=="räja")
            nav=status()[4];chord(29,19)
            expect("fast conversion retains only the italic word after reopening",lambda s:
                   s[4]>nav and s[0].replace("\u00a0"," ")=="räja and" and "".join(s[11])=="räja")
            focus_editor()
            for command in ((29,42,105),(29,23),(106,)):
                chord(29,66)
                expect("fresh word before an overlapping formatter shortcut",lambda s:s[:3]==["raja","raja",4])
                format_gate=(command,threading.Event(),threading.Event())
                try:
                    tap(29)
                    assert format_gate[1].wait(2), f"Word did not request {command}"
                    for key in (57,23,20,57,23,31):  # " it is" arrives during a known formatter step
                        ev(key,True);ev(key,False)
                finally:
                    format_gate[2].set()
                    format_gate=None
                expect(f"typing during {command} preserves both words and caret",lambda s:
                       s[0].replace("\u00a0"," ")=="räja it is" and s[1]==s[0] and s[2]==10 and
                       "".join(s[11])=="räja")
            chord(29,66)
            expect("fresh word before a copy shortcut",lambda s:s[:3]==["raja","raja",4])
            format_gate=((29,23),threading.Event(),threading.Event())
            try:
                tap(29)
                assert format_gate[1].wait(2)
                tap(57);chord(29,30);chord(29,46)  # Space, then the writer's Ctrl+A and Ctrl+C.
            finally:
                format_gate[2].set()
                format_gate=None
            wait_for(lambda:(clipboard() or "").replace("\u00a0"," ").rstrip()=="räja",
                     "Word receives the user's copy shortcut during formatting")
            expect("a copy chord did not insert letters",lambda s:s[0].replace("\u00a0"," ")=="räja ")
            print("PASS fast typing across dictionary lookup, Word formatting and batched text updates",flush=True)
            for late,gap in ((False,0),(True,.26),(False,.15)):
                if late: ev(42,True)
                chord(29,66)  # Ctrl+F8: hidden ribbon, upright DOM insertion span
                if late: ev(42,False)
                expect("fresh hidden-ribbon ScaGoudy word",lambda s:s[:4]==["raja","raja",4,"ScaGoudy"] and not s[14])
                tap(29)
                expect("italic Balaram word with no ribbon",lambda s:s[:3]==["räja","räja",4] and s[12])
                if late: expect("hidden typing state changed after proofing",lambda s:s[15])
                else: time.sleep(.2)
                for key in (57,30,49,32):
                    tap(key);time.sleep(gap)
                expect("only rāja is italic when the ribbon is unavailable",lambda s:
                       s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                       "".join(s[11])=="räja")
                tap(45)
                expect("next letter follows the upright continuation",lambda s:
                       s[0].replace("\u00a0"," ")=="räja andx" and s[2]==9 and "".join(s[11])=="räja")
            nav=status()[4];chord(29,19)
            expect("ScaGoudy italic range persists after reload",lambda s:s[4]>nav and
                   s[0].replace("\u00a0"," ")=="räja andx" and s[1]==s[0] and "".join(s[11])=="räja")
            focus_editor()
            chord(29,66)
            expect("fresh hidden-ribbon word before a longer continuation",lambda s:s[:3]==["raja","raja",4])
            tap(29)
            expect("hidden typing mode active after conversion",lambda s:s[:3]==["räja","räja",4] and s[14])
            for key in (57,30,49,32,57,50,24,19,18): tap(key)  # " and more"
            expect("entire burst is upright with caret at the end",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and more" and s[2]==13 and "".join(s[11])=="räja" and not s[14])
            chord(29,23);tap(45)
            expect("manual italics takes precedence with a hidden ribbon",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and morex" and s[2]==14 and "".join(s[11])=="räjax")
            print("PASS hidden Word ribbon: ScaGoudy word, upright continuation and delayed proofing",flush=True)
            tap(87)  # F11: upright DOM insertion span, independent Word ribbon state
            expect("fresh upright ribbon fixture",lambda s:s[:3]==["raja","raja",4] and not s[14])
            tap(29)
            expect("converted word with Word's Italic button off",lambda s:s[:3]==["räja","räja",4] and
                   s[11]==["räja"] and s[12] and not s[14] and s[13]==1)
            # The selected-range confirmation can precede the final collapse.
            time.sleep(.25)
            for key in (57,30,49,32): tap(key)
            expect("Word stores an upright space and conjunction",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                   s[11]==["räja"] and not s[14])
            print("PASS Word ribbon typing state, complete italic ScaGoudy word and upright continuation",flush=True)
            chord(29,87)
            expect("fresh delayed repaint fixture",lambda s:s[:3]==["raja","raja",4] and not s[14])
            tap(29)
            expect("restored typing style before delayed proofing",lambda s:s[:3]==["räja","räja",4]
                   and s[11]==["räja"] and not s[14])
            expect("proofing reactivated Word's typing italics",lambda s:s[:3]==["räja","räja",4] and s[15])
            for key in (57,30,49,32): tap(key)
            expect("upright first key after a late Word repaint",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                   s[11]==["räja"] and not s[14])
            chord(56,87)  # The ribbon is in another Word origin in this tab.
            expect("fresh split-frame ribbon fixture",lambda s:s[:3]==["raja","raja",4] and not s[14])
            tap(29)
            time.sleep(.45)
            for key in (57,30,49,32): tap(key)
            expect("upright typing with the Word ribbon in another frame",lambda s:
                   s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                   s[11]==["räja"] and not s[14])
            # Proofing can restore the typing style after the toolbar's initial
            # confirmation, even if the ribbon lives in a different Word frame.
            for delay in (0, .02, .12, .65):
                chord(56,87)
                expect("fresh delayed split-frame fixture",lambda s:s[:3]==["raja","raja",4] and not s[14])
                tap(29)
                expect("remote Word ribbon was reactivated by proofing",lambda s:s[15])
                time.sleep(delay)
                for key in (57,30,49,32): tap(key)
                expect(f"upright continuation {delay}s after a late split-frame repaint",lambda s:
                       s[0].replace("\u00a0"," ")=="räja and" and s[1]==s[0] and s[2]==8 and
                       s[11]==["räja"] and not s[14])
            print("PASS upright space and following letters across four split-frame repaint timings",flush=True)
            # An explicit Ctrl+I at this caret belongs to the writer.
            chord(56,87)
            expect("fresh split-frame word before manual italics",lambda s:s[:3]==["raja","raja",4] and not s[14])
            tap(29)
            expect("Word applied italics before manual shortcut",lambda s:s[:3]==["räja","räja",4] and s[12])
            time.sleep(.25)
            chord(29,23)
            expect("manual Ctrl+I enabled typing italics",lambda s:s[14])
            time.sleep(.2)
            tap(45)
            expect("manual typing style survives ribbon updates",lambda s:s[:3]==["räjax","räjax",5] and
                   "".join(s[11])=="räjax" and s[14])
            tap(65)  # F7 enables a document model which persists only Word keyboard commands.
            expect("fresh model-managed word",lambda s:s[:3]==["raja","raja",4] and not s[12])
            tap(29)
            expect("Word model saved italics",lambda s:s[:3]==["räja","räja",4] and s[12] and s[13]==1)
            time.sleep(.25)  # allow Word's independent proofing repaint
            tap(29)
            expect("cycle after proofing repaint",lambda s:s[:3]==["räjä","räjä",4] and s[12])
            time.sleep(.2)
            tap(14)
            expect("Word model restored spelling and style",lambda s:s[:3]==["raja","raja",4] and not s[12])
            time.sleep(.2)
            tap(29)
            expect("Word model reapplied italics",lambda s:s[:3]==["räja","räja",4] and s[12])
            time.sleep(.2)
            chord(42,2)
            expect("Word model and following punctuation",lambda s:s[:3]==["räja!","räja!",5] and s[12] and s[11]==["räja"])
            print("PASS trusted Word model command, proofing repaint, spelling cycle, style undo and upright punctuation",flush=True)
            set_controls(italics=True)
            for fixture, word in ((65, "räja"), (68, "rāja")):
                tap(fixture)
                expect("fresh upright word", lambda s:s[:3]==["raja","raja",4] and not s[12])
                tap(29)
                expect("auto-italicized word", lambda s:s[:3]==[word,word,len(word)] and s[12])
                time.sleep(.2)  # exercise typing after Word repaints the run
                if fixture == 68:
                    tap(29)
                    word = "rājā"
                    expect("second italic spelling", lambda s:s[:3]==[word,word,len(word)] and s[12])
                    time.sleep(.2)
                for key in (57,30,49,32,57,50,24,19,18):  # " and more"
                    tap(key)
                chord(42,2)
                line = word + " and more!"
                def upright_continuation(s):
                    return ([value.replace("\u00a0"," ") for value in s[:2]] == [line,line] and
                            s[2] == len(line) and s[11] == [word])
                expect("only the converted word is italic in " + line, upright_continuation)
            print("PASS continuing in upright text after ScaGoudy and Unicode conversions",flush=True)
            for fixture,source,converted,was_italic in ((68,"K","Kåñëa",True),(65,"raja","räja",True),(65,"raja","Räja",False)):
                ev(56,True)  # Alt selects the proofing-span fixture
                if was_italic: chord(42,fixture)
                else: tap(fixture)
                ev(56,False)
                marker="\u200b"
                expect("Word insertion marker after "+source,lambda s:s[:3]==[source+marker,source+marker,len(source)+1])
                tap(29)
                def full_word(s):
                    return (s[:3]==[converted+marker,converted+marker,len(converted)] and
                            "".join(s[11])==converted)
                expect("complete italic conversion of "+source,full_word)
                time.sleep(.2)
                if not was_italic:
                    for key in (57,30,49,32): tap(key)
                    expect("upright continuation after split capital",lambda s:
                           s[0].replace("\u00a0"," ")==converted+" and"+marker and s[1]==s[0] and
                           s[2]==len(converted)+4 and "".join(s[11])==converted)
                else:
                    if source=="raja":
                        tap(29)
                        expect("cycle in an italic ScaGoudy word",lambda s:s[:3]==["räjä"+marker,"räjä"+marker,4]
                               and "".join(s[11])=="räjä")
                        time.sleep(.2)
                    tap(14)
                    expect("italic undo of "+source,lambda s:s[:3]==[source+marker,source+marker,len(source)] and
                           "".join(s[11])==source)
            print("PASS italic K and raja at an insertion marker, fragmented capital, whole-word italics and upright continuation",flush=True)
            chord(42,65)  # begin with the source word deliberately typed in italics
            expect("italic source word",lambda s:s[:3]==["raja","raja",4] and s[11]==["raja"] and s[12])
            tap(29)
            expect("converted italic source",lambda s:s[:3]==["räja","räja",4] and s[11]==["räja"])
            tap(45)
            expect("user's own italics continue",lambda s:s[:3]==["räjax","räjax",5] and "".join(s[11])=="räjax")
            chord(29,65)  # Word places the caret in the following upright run
            expect("word before upright punctuation",lambda s:s[:3]==["raja.","raja.",4])
            tap(29)
            expect("styled word before punctuation",lambda s:s[:3]==["räja.","räja.",4] and s[12])
            time.sleep(.2)
            tap(45)
            expect("upright continuation before punctuation",lambda s:s[:3]==["räjax.","räjax.",5] and s[11]==["räja"])
            tap(67)  # F9 starts a model that declines the formatting command.
            expect("declining Word model",lambda s:s[:3]==["raja","raja",4] and not s[12])
            tap(29)
            time.sleep(.85)
            expect("a declined command restores the caret without DOM-only italics",
                   lambda s:s[:3]==["räja","räja",4] and not s[12] and s[11]==[])
            if args.format_only: return
            set_controls()
            reset(60,"ScaGoudy")
        sp.run(["wl-copy","private marker"],check=True)
        for fn,font,word,first,second in ((60,"ScaGoudy","Kåñëa","ñ","ç"),(61,"Aptos","Kṛṣṇa","ṣ","ś")):
            check_dictionary(font,reset,tap,chord,content,expect,clipboard)
            sp.run(["wl-copy","private marker"],check=True)
            reset(fn,font)
            if args.focus_host:
                wait_for(lambda: focus_record(root)==("balaram" if fn==60 else "unicode"),font+" lease")
            chord(42,37); content("(K).",2,font)  # type uppercase K into the empty target
            for keys, releases in (((97,),1), ((97,29),2), ((29,97),2)):
                old=status()[8]
                tap(*keys) if len(keys)==1 else chord(*keys)
                expect("right Ctrl alone or pressed together with left Ctrl",
                       lambda s:s[8]>=old+releases and s[:3]==["(K).","(K).",2])

            old=status()[6]; chord(29,37)
            expect("Word receives ordinary Ctrl+K",lambda s:s[6]>old)
            content("(K).",2,font)
            tap(29); content("("+word+").",1+len(word),font)
            tap(14); content("(K).",2,font)  # exactly one undo
            tap(14); content("().",1,font)  # ordinary delete afterwards
            chord(42,37); tap(29); tap(45)  # x after conversion, before punctuation
            s=content("("+word+"x).",2+len(word),font)
            nav=s[4]; chord(29,19)  # Ctrl+R reloads from the input-committed model
            expect("new document instance",lambda x:x[4]>nav)
            content("("+word+"x).",1,font)
            reset(fn,font); tap(31); content("(s).",2,font)
            tap(41); content("("+first+").",2,font)
            tap(41); content("("+second+").",2,font)
            tap(14); content("(s).",2,font)
            tap(14); content("().",1,font)
            assert clipboard()=="private marker", "Conversion disturbed the private clipboard"
            chord(42,37); content("(K).",2,font)
            chord(42,105); content("(K).",1,font)  # native Shift+Left
            chord(29,46)  # native Ctrl+C
            wait_for(lambda: clipboard()=="K","Ctrl+C to copy selected K")
            expect("Ctrl+C preserves the selected K",lambda s:s[:3]==["(K).","(K).",1])
            sp.run(["wl-copy","private marker"],check=True)
            print(f"PASS {font}: native Left Ctrl, caret, save/reload, letter cycles, Backspace, Ctrl+C, Ctrl+K, Right Ctrl",flush=True)
        run_font_cases(tap, chord, status, expect)
        if args.focus_host:
            reset(61,"Aptos")
            set_controls(mode="balaram",wordKey="ControlRight",letterKey="F8")
            wait_for(lambda:focus_record(root)=="unicode" and focus_record(root,True)=="balaram",
                     "Unicode Word face and active Balaram override")
            chord(42,37); content("(K).",2,"Aptos")
            previous=status()[8]; tap(29)
            expect("unbound Left Ctrl keeps the K",lambda s:s[8]>previous and s[:2]==["(K).","(K)."])
            tap(97); content("(Kåñëa).",6,"Aptos")
            tap(14); content("(K).",2,"Aptos")
            reset(61,"Aptos"); tap(31); tap(66)  # F8
            content("(ñ).",2,"Aptos"); tap(41); content("(ñ`).",3,"Aptos")
            reset(61,"Aptos")
            set_controls(paused=True,mode="unicode")  # includes restoring the default gestures
            chord(42,37); previous=status()[8]; tap(29)
            expect("paused Word leaves K alone",lambda s:s[8]>previous and s[:2]==["(K).","(K)."])
            tap(41); content("(K`).",3,"Aptos")
            reset(60,"ScaGoudy")
            set_controls(mode="balaram",italics=True)
            for sc in (19,30,36,30): tap(sc)
            content("(raja).",5,"ScaGoudy");tap(29);content("(räja).",5,"ScaGoudy")
            expect("Word popup applied italics from the tray",lambda s:s[11]==["räja"])
            tap(14);content("(raja).",5,"ScaGoudy")
            expect("Word popup restored the original style",lambda s:s[11]==[])
            print("PASS launcher popup: physical Left Ctrl, stored Balaram word, italics, caret and Backspace",flush=True)
            tap(64)  # F6 puts the native caret in the final Word paragraph marker.
            expect("proofed Word paragraph",lambda s:s[:3]==["raja\u200b","raja\u200b",4])
            # Require a fresh heartbeat at the marker rather than reusing the
            # preceding run's brief focus lease. The old release expires here.
            time.sleep(2)
            assert focus_record(root)=="balaram"
            tap(29)
            expect("italic Balaram at the end marker",lambda s:s[:3]==["räja\u200b","räja\u200b",4] and s[11]==["räja"])
            chord(42,2)  # Shift+1 types !
            expect("upright punctuation after the proofed word",
                   lambda s:s[:3]==["räja!\u200b","räja!\u200b",5] and s[11]==["räja"])
            print("PASS physical Left Ctrl at a Word paragraph marker and upright punctuation",flush=True)
            set_controls(mode="plain")
            for keycode,font in ((60,"ScaGoudy"),(61,"Aptos")):
                reset(keycode,font)
                wait_for(lambda:focus_record(root,effective=True)=="plain","No diacritics override")
                chord(42,37); tap(29); content("(Krsna).",6,font)
                tap(14); content("(K).",2,font)
                reset(keycode,font); chord(42,31);chord(42,25);tap(29)
                content("(Srila Prabhupada).",17,font)
                reset(keycode,font)
                for key in (19,30,36,30): tap(key)
                tap(29);tap(41);content("(raja`).",6,font)
            print("PASS No diacritics in ScaGoudy and Aptos, short triggers, literal backtick, caret and undo",flush=True)
            set_controls()
            reset(61,"Aptos"); chord(42,37); tap(29); content("(Kṛṣṇa).",6,"Aptos")
            print("PASS tray encoding override, detected/effective status, Right Ctrl/F8, literal backtick, pause/resume",flush=True)
            # Exercise the real settings UI in the private profile. Its buttons
            # set the per-tab override without changing the global Auto choice.
            ext_id=hashlib.sha256(os.fsencode(ext.resolve())).hexdigest()[:32].translate(
                str.maketrans("0123456789abcdef","abcdefghijklmnop"))
            settings_url=f"chrome-extension://{ext_id}/diagnostics.html#inspect"
            fixture_id=app_window()["id"]
            sp.run(["chromium","--ozone-platform=wayland","--user-data-dir="+str(root/"profile"),
                    "--app="+settings_url],stdout=sp.DEVNULL,stderr=sp.DEVNULL,timeout=8,check=True)
            wait_for(lambda: app_title().startswith("KeyJaya inspect | ") and "mode-auto" in app_title(),
                     "settings page connected to this private Word tab")
            wait_for(lambda:focus_record(root) is None,"release editor lease while settings has focus")
            # Standalone settings allow 1.2s for every Word frame to respond
            # before enabling the choice for a single remaining document tab.
            time.sleep(1.35)
            tap(15); tap(15); tap(28)  # Tab to Auto, Tab to Balaram, Enter.
            wait_for(lambda:"mode-balaram" in app_title(),"Balaram per-tab override")
            # Close precisely the settings window. Ctrl+W could race across
            # both Chromium surfaces during the focus transition.
            settings_id=app_window()["id"]
            assert settings_id!=fixture_id and "mode-balaram" in app_title()
            window_command(settings_id,"kill")
            wait_for(lambda: not any(w["id"]==settings_id for w in app_windows()),"settings window closed")
            window_command(fixture_id,"focus")
            expect("focus returned to private Word fixture",lambda s:True)
            reset(61,"Aptos")
            wait_for(lambda:focus_record(root)=="unicode" and focus_record(root,True)=="balaram",
                     "tray distinguishes a Unicode face from this tab's Balaram override")
            chord(42,37); content("(K).",2,"Aptos")
            tap(29); content("(Kåñëa).",6,"Aptos")
            print("PASS global Auto with per-tab Balaram, real detected Unicode, and stored Balaram text",flush=True)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--extension",type=lambda s:Path(s).resolve(),help="complete packaged extension directory")
    p.add_argument("--build",type=lambda s:Path(s).resolve(),help="use this build's Fcitx addon instead of the installed addon")
    p.add_argument("--focus-host",action="store_true",help="exercise real native messaging on the private desktop fixture")
    p.add_argument("--format-only",action="store_true",help="run the Word formatting and spelling-cycle regression")
    p.add_argument("--personal-only",action="store_true",help="run live personal trigger editor cases in Word")
    p.add_argument("--references-only",action="store_true",help="run scripture references in ScaGoudy and Unicode")
    p.add_argument("--wayland-ime",action="store_true",help="also exercise explicitly enabled Wayland text-input-v3")
    p.add_argument("--private",type=Path,help=argparse.SUPPRESS)
    args=p.parse_args()
    if args.format_only or args.personal_only or args.references_only: args.focus_host=True
    if args.personal_only and not args.build: p.error("--personal-only needs --build for the editor test driver")
    if args.private: return run_private(args.private,args)
    with tempfile.TemporaryDirectory(prefix="keyjaya-direct-") as td:
        root=Path(td)
        for n in ("home","config","cache","state","data","run"): (root/n).mkdir(mode=0o700)
        flags=sp.check_output(["pkg-config","--cflags","--libs","wayland-client","xkbcommon"],text=True).split()
        sp.run(["cc","-O2","-Wall","-Wextra","-Werror",HERE/"word_direct_keyboard.c","-o",root/"keyboard",*flags],check=True)
        if args.focus_host:
            flags=sp.check_output(["pkg-config","--cflags","--libs","gio-2.0"],text=True).split()
            sp.run(["cc","-O2","-Wall","-Wextra","-Werror",HERE/"word_focus_dbus.c","-o",root/"dbus-focus-probe",*flags],check=True)
        if prefix := os.getenv("KEYJAYA_TEST_PREFIX"):
            prefix=Path(prefix).resolve()
            if (prefix/"usr").is_dir(): prefix=prefix/"usr"
            addons,share=prefix/"lib/fcitx5",prefix/"share"
            if not args.extension: args.extension=share/"keyjaya/word-direct"
        elif args.build:
            addons=args.build/"addon"; share=root/"staging"
            conf=share/"fcitx5/addon"; conf.mkdir(parents=True)
            shutil.copyfile(SRC/"addon/keyjaya.conf",conf/"keyjaya.conf")
            (share/"fcitx5/keyjaya").symlink_to(SRC/"data/upstream")
        else: addons,share=Path("/usr/lib/fcitx5"),Path("/usr/share")
        env=dict(PATH=os.defpath+":/usr/local/bin",LANG="C.UTF-8",HOME=str(root/"home"),
                 XDG_RUNTIME_DIR=str(root/"run"),XDG_CONFIG_HOME=str(root/"config"),XDG_CACHE_HOME=str(root/"cache"),
                 XDG_STATE_HOME=str(root/"state"),XDG_DATA_HOME=str(root/"data"),XDG_DATA_DIRS=f"{share}:/usr/share",
                 FCITX_ADDON_DIRS=f"{addons}:/usr/lib/fcitx5",GTK_IM_MODULE="fcitx",QT_IM_MODULE="fcitx",
                 XDG_SESSION_TYPE="wayland",WLR_BACKENDS="headless",WLR_RENDERER="pixman",WLR_LIBINPUT_NO_DEVICES="1")
        conf=root/"bus.conf"
        conf.write_text('<busconfig><type>session</type><listen>unix:tmpdir=/tmp</listen>'
                        '<policy context="default"><allow own="*"/><allow send_destination="*"/>'
                        '<allow receive_sender="*"/></policy></busconfig>')
        cmd=["dbus-run-session","--config-file="+str(conf),"--",sys.executable,__file__,"--private",str(root)]
        if args.build: cmd+=["--build",str(args.build)]
        if args.extension: cmd+=["--extension", str(args.extension)]
        if args.format_only: cmd+=["--format-only"]
        if args.personal_only: cmd+=["--personal-only"]
        if args.references_only: cmd+=["--references-only"]
        if args.wayland_ime: cmd+=["--wayland-ime"]
        if args.focus_host: cmd+=["--focus-host"]
        if prefix: env["KEYJAYA_TEST_PREFIX"]=str(prefix)
        res=sp.run(cmd,env=env)
        if res.returncode:
            for name in ("fcitx","chromium","sway","keyboard"):
                log=root/(name+".log")
                if log.exists(): print(log.read_text(errors="replace")[-900:],file=sys.stderr)
            raise SystemExit(res.returncode)

if __name__=="__main__": main()
