"""Native keyboard scenarios shared by the GTK and Qt Wayland sessions."""


def run_shortcut_cases(keys, tap, chord, expect, replace_field, position, select, expect_copy, experimental):
    def tick():
        keys("-k", "grave")

    def undo():
        keys("-k", "BackSpace")

    # Work in the middle of an existing word. Neither adjacent letters nor
    # the Unicode characters before it should change.
    prefix, suffix = "Śrī a", "tara!"
    replace_field(prefix + "s" + suffix)
    caret = len(prefix) + 1
    position(prefix + "s" + suffix, caret)
    for c in ("ṣ", "ś", "s", "ṣ", "ś"):
        tick()
        expect(text=prefix + c + suffix, caret=caret, selection="")
    undo()
    expect(text=prefix + "s" + suffix, caret=caret)
    undo()
    expect(text=prefix + suffix, caret=caret - 1)

    # Start from an already accented uppercase letter. Undo must restore that
    # exact letter instead of the first character in its cycle.
    replace_field("Ṛ")
    for c in ("Ṝ", "R"):
        tick()
        expect(text=c, caret=1)
    undo()
    expect(text="Ṛ", caret=1)

    for original, result in ((" ", " `"), ("x", "x`")):
        replace_field(original)
        tick()
        expect(text=result, caret=len(result))
        undo()
        expect(text=original)
    replace_field("sax")
    select("sax", 1, 2)
    tick()
    expect(text="s`x", caret=2)
    replace_field("a")
    keys("-k", "asciitilde")
    expect(text="a~", caret=2)

    # Respect whole-token boundaries and case. Include a target before
    # punctuation, a selected word, and a digit-leading factory abbreviation.
    source = "SP and SP."
    position_after_token = len("SP and SP")
    replace_field(source)
    position(source, position_after_token)
    tap("Control_L")
    expect(text="SP and Śrīla Prabhupāda.", caret=len("SP and Śrīla Prabhupāda"))
    undo()
    expect(text=source, caret=position_after_token)
    undo()
    expect(text="SP and S.")

    replace_field("HT now")
    select("HT now", 2, 0)
    tap("Control_L")
    expect(text="Haridāsa Ṭhākura now", caret=len("Haridāsa Ṭhākura"), selection="")
    undo()
    expect(text="HT now")

    for token, expansion in (("K", "Kṛṣṇa"), ("KC", "Kṛṣṇa consciousness"),
                             ("KCM", "Kṛṣṇa consciousness movement"),
                             ("6G", "six Gosvāmīs"), ("4REGS", "four regulative principles"),
                             ("BG", "Bhagavad-gītā"),
                             ("BIKC", "Brahmacarya in Kṛṣṇa Consciousness"),
                             ("GTIL", "Glimpses of Traditional Indian Life"),
                             ("MAMOSP", "Mood and Mission of Śrīla Prabhupāda"),
                             ("MMSP", "My Memories of Śrīla Prabhupāda"),
                             ("MTYOI", "Message to the Youth of India"),
                             ("OPIHI", "On Pilgrimage in Holy India"),
                             ("VCEB", "Vaiṣṇava Culture and Etiquette"),
                             ("SBV", "Śrī Bhaktisiddhānta Vaibhava"), ("VP", "Vyāsa Pūjā")):
        replace_field(token)
        tap("Control_L")
        expect(text=expansion, caret=len(expansion))
        undo()
        expect(text=token, caret=len(token))

    for unchanged in ("k", "XK", "K9", "_K", "sp", "XSP", "SP99"):
        replace_field(unchanged)
        tap("Control_L")
        keys(".")
        expect(text=unchanged + ".")

    # A real Ctrl+K chord must not expand the K at the insertion point.
    replace_field("K")
    chord("k")
    keys(".")
    expect(text="K.", selection="")

    # A native Copy shortcut in front of a pending single-letter trigger.
    replace_field("K!")
    select("K!", 0, 1)
    chord("c")
    expect_copy("K")
    expect(text="K!", selection="K")
    tap("Control_L")
    expect(text="Kṛṣṇa!", caret=5, selection="")
    undo()
    expect(text="K!", caret=1, selection="")

    if not experimental:
        # A book code by itself is a factory abbreviation. Inside an invalid
        # scripture reference the entire token must be left alone, even with the caret
        # directly inside BG or beside the separator.
        for text in ("BG1.99", "BG1.1-3VTRR"):
            for offset in (1, 2, len(text)):
                replace_field(text)
                position(text, offset)
                tap("Control_L")
                keys("!")
                expect(text=text[:offset] + "!" + text[offset:], caret=offset+1, selection="")
        replace_field("BG1.1")
        select("BG1.1", 2, 0)
        tap("Control_L")
        undo()
        expect(text="1.1", caret=0, selection="")

    # Switching from word conversion to a letter cycle starts a new undo.
    replace_field("Rama")
    tap("Control_L")
    expect(text="Rāma")
    tick()
    expect(text="Rāmā")
    undo()
    expect(text="Rāma")
    undo()
    expect(text="Rām")

    # An intervening edit or caret movement expires shortcut undo just as
    # it does for dictionary words.
    replace_field("SP")
    tap("Control_L")
    expect(text="Śrīla Prabhupāda")
    keys("!")
    undo()
    expect(text="Śrīla Prabhupāda")
    undo()
    expect(text="Śrīla Prabhupād")
    replace_field("a")
    tick()
    expect(text="ā")
    keys("-k", "Left", "-k", "Right", "-k", "BackSpace")
    expect(text="", caret=0)
