"""Drive the actual input method while desktop tray preferences change."""
import json
from pathlib import Path
import os
from personal_trigger_cases import personal_trigger_cases


def run_control_cases(build, keys, tap, expect, replace_field, position):
    home = Path(os.environ["XDG_CONFIG_HOME"]) / "keyjaya"
    home.mkdir(exist_ok=True)
    def config(mode="auto", paused=False, word="ControlLeft", letter="Backquote", **editorial):
        tmp = home / "tmp"
        tmp.write_text(json.dumps(dict(version=1, mode=mode, paused=paused, wordKey=word, letterKey=letter, **editorial)))
        tmp.replace(home/"control.json")
    def setup(text, index):
        replace_field(text); position(text,index)
    config("plain")
    for trigger, expanded in (("K","Krsna"), ("SP","Srila Prabhupada"), ("6G","six Gosvamis"), ("24th","twenty-fourth")):
        setup(trigger+"!",len(trigger)); tap("Control_L")
        expect(text=expanded+"!",caret=len(expanded))
        keys("-k","BackSpace"); expect(text=trigger+"!",caret=len(trigger))
    setup("raja!",4); tap("Control_L"); expect(text="raja!",caret=4)
    keys("-k","grave"); expect(text="raja`!",caret=5)
    config("balaram")
    setup("K!", 1); tap("Control_L"); expect(text="Kåñëa!", caret=5)
    keys("x"); expect(text="Kåñëax!")
    setup("SP!", 1); tap("Control_L"); expect(text="Çréla Prabhupäda!", caret=16)
    keys("-k","BackSpace"); expect(text="SP!")
    setup("s!",1); keys("-k","grave"); expect(text="ñ!",caret=1)
    keys("-k","grave"); expect(text="ç!",caret=1)
    config("unicode", word="ControlRight", letter="F8")
    setup("K!",1); tap("Control_L"); expect(text="K!",caret=1)
    tap("Control_R"); expect(text="Kṛṣṇa!",caret=5)
    setup("s!",1); keys("-k","F8"); expect(text="ṣ!",caret=1)
    setup("s!",1); keys("-k","grave"); expect(text="s`!",caret=2)
    config("unicode",word="Ctrl+F9",letter="Alt+L")
    def word_chord():
        keys("-M","ctrl","-k","F9","-m","ctrl")
    setup("raja!",4); tap("Control_L"); keys("-k","F9"); expect(text="raja!",caret=4)
    word_chord(); expect(text="rāja!",caret=4)
    word_chord(); expect(text="rājā!",caret=4)
    keys("-k","BackSpace"); expect(text="raja!",caret=4)
    setup("s!",1); keys("-M","alt","-k","l","-m","alt"); expect(text="ṣ!",caret=1)
    keys("-k","BackSpace"); expect(text="s!",caret=1)
    config("unicode",letter="Ctrl+L")
    setup("s!",1)
    keys("-P","Control_L","-M","ctrl","-k","l","-p","Control_L","-m","ctrl")
    expect(text="ṣ!",caret=1)
    keys("-k","BackSpace"); expect(text="s!",caret=1)
    config("balaram",paused=True)
    setup("K!",1); tap("Control_L"); expect(text="K!",caret=1)
    setup("s!",1); keys("-k","grave"); expect(text="s`!",caret=2)
    config()
    setup("K!",1); tap("Control_L"); expect(text="Kṛṣṇa!",caret=5)

    # The exact strings are data assertions, including Balaram's stored
    # characters. Test both native toolkits with a caret inside the token.
    for mode, first, second, mandala in (
        ("unicode", "rāja", "rājā", "maṇḍala"),
        ("balaram", "räja", "räjä", "maëòala"),
    ):
        config(mode)
        setup("(raja)!",3)
        for value in (first, second, "raja", first, second):
            tap("Control_L"); expect(text="("+value+")!", caret=5, selection="")
        keys("-k","BackSpace"); expect(text="(raja)!",selection="")
        tap("Control_L"); expect(text="("+first+")!",caret=5)
        keys("x"); expect(text="("+first+"x)!",caret=6)
        setup("Raja!",4); tap("Control_L"); expect(text=first.capitalize()+"!",caret=4)
        setup("mandala!",7); tap("Control_L"); expect(text=mandala+"!",caret=7)
        for word in ("zzqqz","and"):
            setup(word+"!",len(word)); tap("Control_L"); keys("x")
            expect(text=word+"x!",caret=len(word)+1)
    config()

    for source, result in (("1,024", "one thousand twenty-four"), ("24th", "twenty-fourth"),
                           ("Vyasa-puja", "Vyāsa-pūjā")):
        setup(source+"!",len(source))
        tap("Control_L"); expect(text=result+"!", caret=len(result))
        keys("-k","BackSpace"); expect(text=source+"!",caret=len(source))
    for flags, source, result in (({}, "teh", "teh"), ({"spelling":True}, "teh", "the"),
            ({"spelling":True}, "dont", "dont"), ({"contractions":True}, "Doesnt", "Doesn’t"),
            ({"spelling":True}, '"teh"', '"the"'), ({"contractions":True}, "can't", "can’t"),
            ({"contractions":True}, "well", "well"), ({"contractions":True}, "ID", "ID"),
            ({"spelling":True, "paused":True}, "teh", "teh")):
        config()
        setup(source+"!",len(source))
        config(**flags)
        keys("-k","space"); expect(text=result+" !",caret=len(result)+1)
        keys("-k","BackSpace"); expect(text=result+"!",caret=len(result))
    config()


    def check_personal(key, unicode, legacy, plain):
        for mode, output in (("unicode", unicode), ("balaram", legacy), ("plain", plain)):
            config(mode)
            setup(key+"!", len(key))
            tap("Control_L")
            if output is None:
                keys("x")
                expect(text=key+"x!")
            else:
                expect(text=output+"!", caret=len(output))
                keys("-k", "BackSpace")
                expect(text=key+"!", caret=len(key))
    personal_trigger_cases(build, check_personal)
