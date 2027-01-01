"""Document-font and selection cases for tests/word_direct_e2e.py's private seat."""


def run(tap, chord, status, expect):
    # description, text before/after, key, final selection focus offset.
    # Legacy text assertions inspect actual stored code points, not glyphs.
    cases = [
        ("Microsoft formatting-mark and embedded-font aliases", "K", "Kåñëa", 29, 5),
        ("ScaGoudy Unicode is a distinct family", "K", "Kṛṣṇa", 29, 5),
        ("punctuation in a different run", "K!", "Kåñëa!", 29, 5),
        ("ambiguous mixed encoding font stack", "K", "K", 29, 1),
        ("generic CSS family with no document face", "K", "K", 29, 1),
        ("no font evidence on the run", "K", "K", 29, 1),
        ("incompatible font passes a literal backtick", "s", "s`", 41, 2),
        ("token split across two formatting runs", "SP", "SP", 29, 2),
        ("element caret between different runs", "K!", "K!", 29, 1),
        ("element caret between paragraphs", "K!", "K!", 29, 1),
        ("annotation outside a normal text run", "K", "K", 29, 1),
        ("backwards selected Legacy trigger", "K", "Kåñëa", 29, 5),
        ("document face changes while Ctrl is down", "K", "K", 29, 1),
        ("Balaram SP with a caret between its letters", "(SP)!", "(Çréla Prabhupäda)!", 29, 17),
        ("Unicode SP with a caret between its letters", "(SP)!", "(Śrīla Prabhupāda)!", 29, 17),
        ("synchronous reset to replacement start", "(SP)!", "(Çréla Prabhupäda)!", 29, 17),
        ("animation-frame reset to replacement start", "(SP)!", "(Śrīla Prabhupāda)!", 29, 17),
        ("animation-frame noncollapsed selection is preserved", "(SP)!", "(Śrīla Prabhupāda)!", 29, 4),
        ("Word repaints the run while Ctrl is held", "(SP)!", "(Çréla Prabhupäda)!", 29, 17),
        ("Word repaints the paragraph while Ctrl is held", "(SP)!", "(Śrīla Prabhupāda)!", 29, 17),
        ("Word changes adjacent context while Ctrl is held", "(SP)!", "[SP)!", 29, 2),
    ]
    for label, before, after, key, caret in cases:
        old = status()[5]
        tap(62)  # physical F4 prepares the next fixture
        initial = expect("prepare "+label, lambda s: s[5] > old and s[:2] == [before, before])
        tap(key)
        def done(s):
            acknowledged = s[5] > initial[5] if key == 29 else s[7] > initial[7]
            if "reset to" in label or "noncollapsed selection is preserved" in label:
                acknowledged = s[5] >= initial[5]+10
            return acknowledged and s[:3] == [after, after, caret]
        result = expect(label, done)
        if after == before or "changes adjacent context" in label:
            assert result[7] == initial[7], f"{label}: unexpected edit to the stored model"
        else:
            assert result[7] > initial[7], f"{label}: missing browser input event"
        if before == "(SP)!" and caret == 17:
            tap(45)  # native x must land after the entire expansion and before the closing parenthesis
            continued = after[:caret] + "x" + after[caret:]
            expect(label + " followed by x", lambda s: s[:3] == [continued, continued, caret+1])
        print("PASS "+label, flush=True)
