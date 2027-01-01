"""Ordinary Ctrl word conversion in the real Chromium keyboard fixture."""


def check_dictionary(font, reset, tap, chord, content, expect, clipboard):
    # Assert stored code points in the editing surface *and* the saved model.
    # From a legacy ScaGoudy run a display-only Unicode result must not pass.
    legacy = font == "ScaGoudy"
    first, second = ("räja", "räjä") if legacy else ("rāja", "rājā")
    mandala = "maëòala" if legacy else "maṇḍala"
    keyboard = {"a":30,"d":32,"j":36,"l":38,"m":50,"n":49,"q":16,"r":19,"z":44,"v":47,"y":21,"s":31,"p":25,"u":22,"-":12,"2":3,"4":5,"t":20,"h":35,"g":34,"i":23,"e":18,"k":37}

    def start(token):
        reset(60 if legacy else 61, font)
        for ch in token:
            code = keyboard[ch.lower()]
            if ch.isupper():
                chord(42, code)
            else:
                tap(code)
        return check(token)

    def check(token):
        return content("("+token+").",len(token)+1,font)

    start("raja")
    tap(105); tap(105)  # Left twice: place caret between a and j
    content("(raja).",3,font)
    for spelling in (first, second, "raja", first, second):
        tap(29); check(spelling)
    tap(14); check("raja")  # immediate undo from the second alternate
    tap(29); check(first); tap(45); check(first+"x")
    tap(14); check(first)  # typing after a conversion ends special undo

    start("Raja"); tap(29); check(first.capitalize())
    start("mandala"); tap(29); check(mandala)
    tap(14); check("mandala")
    for source, result in (("24th","twenty-fourth"),
                           ("Vyasa-puja","Vyäsa-püjä" if legacy else "Vyāsa-pūjā")):
        start(source); tap(29); check(result)
        tap(14); check(source)
    for source, unicode, balaram in (("Gita","Gītā","Gétä"), ("Radhe","Rādhe","Rädhe"),
                                      ("das","dās","däs"), ("Vasistha","Vasiṣṭha","Vasiñöha"),
                                      ("gurukula","gurukula","gurukula")):
        initial = start(source)
        tap(29)
        check(balaram if legacy else unicode)
        if source == unicode:
            expect("first tap accepted the common unaccented spelling", lambda s:s[7]>initial[7])
            tap(29); check("guruküla" if legacy else "gurukūla")
        tap(14); check(source)
    assert clipboard()=="private marker", "Direct dictionary lookup altered the clipboard"

    # A protected or unknown word must not emit an input event. Wait for an
    # actual modifier release so the pre-gesture state alone cannot pass.
    for word in ("zzqqz","and"):
        initial=start(word); tap(29)
        expect("unrecognized or protected word "+word,
               lambda s:s[:4]==initial[:4] and s[7]==initial[7] and s[8]>initial[8])
        tap(45); check(word+"x")

    start("raja")
    for _ in range(4): chord(42,105)  # Shift+Left
    content("(raja).",1,font)
    chord(29,46)  # Ctrl+C must still copy the original word
    expect("copy selected ordinary word",
           lambda s:s[:3]==["(raja).","(raja).",1] and clipboard()=="raja")
    print(f"PASS {font}: dictionary words, common-first cycle, capitalization, undo, caret and Ctrl+C",flush=True)
