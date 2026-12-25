"""Run the installed native messaging protocol and actual addon focus probe with private compositor sockets."""
import contextlib
import hashlib
import json
import os
from pathlib import Path
import select
import socket
import struct
import subprocess as sp
import sys
import tempfile
import threading
import time
import unittest

SRC=Path(__file__).resolve().parents[1]
HOST=SRC/'packaging/keyjaya-word-focus-host'
ORIGIN='chrome-extension://bbhieakoiaichiopembhhleabgmladdp/'
HEADER=struct.Struct('=I')
DEFAULT={'version':1,'mode':'auto','paused':False,'wordKey':'ControlLeft','letterKey':'Backquote'}


class FakeCompositor:
    """Implements activewindow and its focus event stream inside the test dir."""
    def __init__(self,base):
        base.mkdir(parents=True)
        self.state={'address':'0x1234','pid':123,'class':'chromium',
                    'title':'private test page','mapped':True,'hidden':False,'xwayland':False}
        self.command=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); self.command.bind(str(base/'.socket.sock'))
        self.command.listen(2); self.command.settimeout(.10); self.stopped=False
        self.events=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM); self.events.bind(str(base/'.socket2.sock'))
        self.events.listen(2); self.events.settimeout(1); self.clients=[]
        self.format_commands=[]
        self.on_shortcut=None
        self.worker=threading.Thread(target=self.serve,daemon=True); self.worker.start()

    def serve(self):
        while not self.stopped:
            try: c,_=self.command.accept()
            except socket.timeout: continue
            except OSError: return
            with c:
                command=c.recv(255)
                if command==b'j/activewindow':
                    c.sendall(json.dumps(self.state).encode())
                elif command.startswith(b'/dispatch '):
                    self.format_commands.append(command)
                    if self.on_shortcut: self.on_shortcut(command)
                    c.sendall(b'ok')

    def close(self):
        self.stopped=True; self.worker.join(.5); self.command.close(); self.events.close()
        for client in self.clients: client.close()


class FocusHost(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.build=tempfile.TemporaryDirectory(prefix='keyjaya-focus-bld-')
        cls.probe=Path(cls.build.name)/'probe'
        sp.run(['c++','-std=c++20','-Wall','-Wextra','-Werror',str(SRC/'addon/wordfocus_test.cpp'),'-o',cls.probe],check=True)
    @classmethod
    def tearDownClass(cls): cls.build.cleanup()

    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='kjwf-'); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.env=dict(os.environ,XDG_RUNTIME_DIR=self.tmp.name,
                     HYPRLAND_INSTANCE_SIGNATURE='fixture',XDG_CONFIG_HOME=str(self.root/'config'))
        self.record=self.root/'keyjaya-word-focus-v1'
        self.hypr=FakeCompositor(self.root/'hypr/fixture'); self.addCleanup(self.hypr.close)
    def host(self):
        p=sp.Popen([sys.executable,HOST,ORIGIN],stdin=sp.PIPE,stdout=sp.PIPE,env=self.env)
        def cleanup():
            p.stdin.close(); p.wait(timeout=3); p.stdout.close()
        self.addCleanup(cleanup); c,_=self.hypr.events.accept(); self.hypr.clients.append(c)
        return p,c
    def send(self,p,msg):
        b=json.dumps(msg).encode(); p.stdin.write(HEADER.pack(len(b))+b); p.stdin.flush()
    def read(self,p):
        assert select.select([p.stdout],[],[],2)[0]
        n=HEADER.unpack(p.stdout.read(4))[0]; return json.loads(p.stdout.read(n))
    def claim(self,p,detected='unknown'):
        self.send(p,{'focused':True,'detected':detected}); result=self.read(p); self.assertTrue(result['active']); return result
    def query(self):
        return sp.check_output([self.probe,self.root],text=True).strip()

    def test_focus_config_blur(self):
        p,_=self.host()
        self.assertEqual(self.query(),'inactive')
        self.assertEqual(self.claim(p,'balaram')['settings'],DEFAULT)
        pid,expiry,mode,effective=self.record.read_text().split()
        self.assertEqual(int(pid),p.pid); self.assertGreater(int(expiry),time.monotonic_ns()); self.assertEqual(mode,'balaram'); self.assertEqual(effective,'balaram')
        self.send(p,{'focused':True,'detected':'balaram','effective':'unicode'}); self.read(p)
        self.assertEqual(self.record.read_text().split()[2:],['balaram','unicode'])
        cfg=self.root/'config/keyjaya/control.json'; cfg.parent.mkdir(parents=True)
        chosen={**DEFAULT,'mode':'balaram','paused':True,'wordKey':'ControlRight','letterKey':'F8'}
        cfg.write_text(json.dumps({**chosen,'arbitrary':'private data'}))
        self.assertEqual(self.claim(p,'unicode')['settings'],chosen)
        chosen.update(wordKey="Ctrl+F9",letterKey="Alt+L")
        cfg.write_text(json.dumps(chosen))
        self.assertEqual(self.claim(p,'unicode')['settings'],chosen)
        self.assertEqual(self.query(),'active')
        self.send(p,{'focused':False}); self.assertFalse(self.read(p)['active'])
        self.assertEqual(self.query(),'inactive'); self.assertFalse(self.record.exists())
    def test_compositor_focus_changes_even_before_notification(self):
        p,_=self.host(); self.claim(p)
        self.hypr.state['address']='0x5678' # same chromium class, same title; different window
        self.assertEqual(self.query(),'inactive'); p.wait(timeout=1); self.assertFalse(self.record.exists())
    def test_format_command_requires_current_lease_and_enabled_italics(self):
        p,_=self.host();self.claim(p)
        self.send(p,{'command':'italic'});self.claim(p)
        self.assertFalse(self.hypr.format_commands)
        cfg=self.root/'config/keyjaya/control.json';cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({**DEFAULT,'italics':True}))
        self.send(p,{'command':'italic'});self.claim(p)
        command=b'/dispatch hl.dsp.send_shortcut({mods="CTRL",key="i",window="address:0x1234"})'
        self.assertEqual(self.hypr.format_commands,[command])
        self.hypr.state['address']='0x5678'
        self.send(p,{'command':'italic'})
        self.assertEqual(self.query(),'inactive')
        self.assertEqual(self.hypr.format_commands,[command])
    def test_undo_works_with_italics_off_and_stops_on_focus_change(self):
        p,_=self.host(); self.claim(p)
        command=b'/dispatch hl.dsp.send_shortcut({mods="",key="BackSpace",window="address:0x1234"})'
        self.send(p,{'command':'undo-remove-selection'}); self.claim(p)
        self.assertEqual(self.hypr.format_commands,[command])
        self.hypr.state['address']='0x5678'
        self.send(p,{'command':'undo-remove-selection'})
        self.assertEqual(self.query(),'inactive')
        self.assertEqual(self.hypr.format_commands,[command])
    def test_focus_away_and_back(self):
        p,c=self.host(); self.claim(p)
        c.sendall(b'activewindowv2>>4321\nactivewindowv2>>1234\n')
        self.assertFalse(self.read(p)['active']); self.assertEqual(self.query(),'inactive')
    def test_title_change_disarms(self):
        p,_=self.host(); self.claim(p); self.hypr.state['title']='second page'
        self.assertEqual(self.query(),'inactive')
    def test_expiry_illegal_and_disconnected(self):
        p,_=self.host(); self.claim(p); time.sleep(1.85); self.assertEqual(self.query(),'inactive')
        p,_=self.host(); self.send(p,{'focused':True,'detected':'document text'})
        self.assertFalse(self.read(p)['active'])
        p,_=self.host(); self.claim(p); p.stdin.close(); p.wait(timeout=1)
        self.assertEqual(self.query(),'inactive')
    def test_unrelated_window_and_caller(self):
        self.hypr.state['class']='org.gnome.TextEditor'
        p,_=self.host(); self.send(p,{'focused':True}); self.assertFalse(self.read(p)['active'])
        self.assertEqual(self.query(),'inactive')
        r=sp.run([sys.executable,HOST,'chrome-extension://bad/'],input=b'',env=self.env,stdout=sp.PIPE,timeout=1)
        self.assertNotEqual(r.returncode,0); self.assertFalse(r.stdout)
    def test_word_document_popup_settings_and_focus(self):
        self.env['XDG_DATA_HOME']=str(self.root/'data')
        launcher=self.root/'data/chromium-webapps/word-window'
        launcher.mkdir(parents=True)
        launcher.joinpath('manifest.json').write_text('{}')
        ext=hashlib.sha256(os.fsencode(launcher)).hexdigest()[:32].translate(
            str.maketrans('0123456789abcdef','abcdefghijklmnop'))
        cfg=self.root/'config/keyjaya/control.json';cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({**DEFAULT,'mode':'balaram','italics':True}))
        self.hypr.state['class']=f'chrome-{ext}-Default'
        p,_=self.host()
        self.assertTrue(self.claim(p,'balaram')['settings']['italics'])
        self.assertEqual(self.query(),'active')
        self.hypr.state['class']='chrome-'+'a'*32+'-Default'
        self.assertEqual(self.query(),'inactive')
        p,_=self.host();self.send(p,{'focused':True});self.assertFalse(self.read(p)['active'])

    def test_record_permissions_and_bounds(self):
        self.record.write_bytes(b'1 99999999999999999 invalid\n')
        self.assertEqual(self.query(),'inactive'); self.record.chmod(0o600)
        self.assertEqual(self.query(),'inactive')
        self.record.unlink(); self.record.symlink_to('/dev/null'); self.assertEqual(self.query(),'inactive')
    def test_second_host_cannot_be_cleared_by_first(self):
        a,_=self.host(); self.claim(a)
        b,_=self.host(); self.claim(b)
        self.send(a,{'focused':False}); self.assertFalse(self.read(a)['active'])
        self.assertEqual(self.query(),'active')
        self.send(b,{'focused':False}); self.assertFalse(self.read(b)['active']); self.assertEqual(self.query(),'inactive')


if __name__=='__main__': unittest.main()
