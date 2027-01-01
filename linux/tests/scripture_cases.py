"""End-to-end Unicode scripture examples from the pinned KeyJaya 1.9.11 pack."""

from hashlib import sha256

# Keep the test oracle independent of the production index reader and renderer.
# U+2028 represents a verse line break inside a single input-method paragraph.
VERSE = ("dharma-kṣetre kuru-kṣetre samavetā yuyutsavaḥ\u2028"
         "māmakāḥ pāṇḍavāś caiva kim akurvata sañjaya")
TRANSLATION = ("Dhṛtarāṣṭra said: O Sañjaya, after my sons and the sons of Pāṇḍu "
               "assembled in the place of pilgrimage at Kurukṣetra, desiring to fight, "
               "what did they do?")
VERSE_2 = ("dṛṣṭvā tu pāṇḍavānīkaṁ vyūḍhaṁ duryodhanas tadā\u2028"
           "ācāryam upasaṅgamya rājā vacanam abravīt")
VERSE_3 = ("paśyaitāṁ pāṇḍu-putrāṇām ācārya mahatīṁ camūm\u2028"
           "vyūḍhāṁ drupada-putreṇa tava śiṣyeṇa dhīmatā")
TRANSLATION_2 = ("Sañjaya said: O King, after looking over the army arranged in military "
                 "formation by the sons of Pāṇḍu, King Duryodhana went to his teacher "
                 "and spoke the following words.")
TRANSLATION_3 = ("O my teacher, behold the great army of the sons of Pāṇḍu, so expertly "
                 "arranged by your intelligent disciple the son of Drupada.")

# The upstream formatter puts a blank line before each verse, translation, or citation
# that follows another part.
BREAK = "\u2028\u2028"


def references(verses, translations, title):
    first = BREAK.join((verses[0], translations[0]))
    all_three = BREAK.join(part for pair in zip(verses, translations) for part in pair)
    return (("BG1.1", verses[0]), ("BG1.1T", translations[0]),
            ("BG1.1-3", BREAK.join(verses)), ("BG1.1VT", first),
            ("BG1.1VTR", first + BREAK + title + " 1.1"),
            ("BG1.1-3VTR", all_three + BREAK + title + " 1.1-3"))


UNICODE_REFERENCES = references((VERSE, VERSE_2, VERSE_3),
                                (TRANSLATION, TRANSLATION_2, TRANSLATION_3), "Bhagavad-gītā")


def run_scripture_cases(keys, tap, expect, replace_field, position, select, multiline,
                        toolkit, wait_text, change_character):
    for reference, output in (("BG1.1", VERSE), ("BG1.1T", TRANSLATION),
                              ("BG1.1-3", BREAK.join((VERSE, VERSE_2, VERSE_3))),
                              ("BG1.1VT", BREAK.join((VERSE, TRANSLATION))),
                              ("BG1.1VTR", BREAK.join((VERSE, TRANSLATION, "Bhagavad-gītā 1.1"))),
                              ("BG1.1-3VTR", BREAK.join((VERSE, TRANSLATION, VERSE_2, TRANSLATION_2,
                                                        VERSE_3, TRANSLATION_3, "Bhagavad-gītā 1.1-3"))),
                              ("BG1.1-2T", BREAK.join((TRANSLATION, TRANSLATION_2)))):
        # In a multiline widget keep visible text after the reference so
        # neither endpoint is a potentially truncated paragraph boundary.
        suffix = " | end" if multiline else ""
        replace_field(reference + suffix)
        if multiline:
            position(reference + suffix, len(reference))
        tap("Control_L")
        expect(text=output + suffix, caret=len(output), selection="")
        keys("-k", "BackSpace")
        expect(text=reference + suffix, caret=len(reference), selection="")
        keys("-k", "BackSpace")
        expect(text=reference[:-1] + suffix)

    # Only the chosen occurrence is replaced. Undo restores original casing
    # and punctuation even when the caret started inside the reference.
    before, after = "Śrī BG1.1 | ", ". Next"
    for token, offset, output in (("bg1.1", 2, VERSE),
                                  ("bg1.1–3", 5, BREAK.join((VERSE, VERSE_2, VERSE_3)))):
        text = before + token + after
        replace_field(text)
        position(text, len(before) + offset)
        tap("Control_L")
        expect(text=before + output + after, caret=len(before + output))
        keys("-k", "BackSpace")
        expect(text=text)

    for token, output in (("BG1.1T", TRANSLATION),
                          ("bG1.1–2tR", BREAK.join((TRANSLATION, TRANSLATION_2, "Bhagavad-gītā 1.1–2"))),
                          ("bG1.1-2vT", BREAK.join((VERSE, TRANSLATION, VERSE_2, TRANSLATION_2)))):
        text = before + token + after
        replace_field(text)
        select(text, len(before + token), len(before))
        tap("Control_L")
        expect(text=before + output + after, caret=len(before + output), selection="")
        keys("-k", "BackSpace")
        expect(text=text, caret=len(before + token), selection="")

    # A selected prefix that is itself a valid reference must stay selected.
    # Native Backspace then deletes only that prefix.
    for prefix, tail in (("BG1.1", "T!"), ("BG1.1", "-3VT!"), ("BG1.1-3VT", "R!")):
        text = prefix + tail
        replace_field(text)
        select(text, 0, len(prefix))
        tap("Control_L")
        keys("-k", "BackSpace")
        expect(text=tail)

    if not multiline:
        # BG1.46 exists but BG1.47 does not. No part of the range may expand.
        for bad in ("BG1.999", "BG1..1", "XBG1.1", "BG1.1X", "BG1.3-1",
                    "BG1.1-2.3VT", "BG1.46-47VT", "BG1.1-VT",
                    "BG1.1RV", "BG1.1VTRR", "BG1.46-47VTR"):
            replace_field(bad)
            position(bad, 2)
            tap("Control_L")
            keys("-k", "End")
            keys("!")
            expect(text=bad + "!")

        # Typing after expansion ends KeyJaya's undo for both kinds of output.
        for ref, expanded in (("BG1.1T", TRANSLATION),
                              ("BG1.1R", BREAK.join((VERSE, "Bhagavad-gītā 1.1")))):
            replace_field(ref)
            tap("Control_L")
            expect(text=expanded)
            keys("!")
            keys("-k", "BackSpace")
            expect(text=expanded)
            keys("-k", "BackSpace")
            expect(text=expanded[:-1])

    # Verify the full 200-verse output before sending Backspace. The prefix
    # includes a supplementary character so byte, UTF-16 and caret offsets
    # differ. Both the prefix and suffix must survive expansion and undo.
    prefix, suffix = "Śrī 🙏 | ", " | Kṛṣṇa"
    verse_digest = "ef3b8106c5130a0fa6dcfffbdb810e4bb71b3a05ddfaf028a138495ca419dec2"
    combined_digest = "c304b6124678a7ea89fba33ac5f0ec45ddf75b91b272c5ac99c2ccda716d0fbd"
    cited = ("CC1.17.1-200R", BREAK + "Śrī Caitanya-caritāmṛta 1.17.1-200")

    def expand_long(reference, citation, selected=False):
        digest = combined_digest if "VT" in reference.upper() else verse_digest
        source = prefix + reference + suffix
        end = len(prefix) + len(reference)
        replace_field(source)
        if selected:
            select(source, end, len(prefix))
        else:
            position(source, end)
        tap("Control_L")

        def complete(text):
            ending = citation + suffix
            if not text.startswith(prefix) or not text.endswith(ending) or "\n" in text:
                return False
            passage = text[len(prefix):-len(ending)].replace("\u2028", "\n")
            return sha256(passage.encode()).hexdigest() == digest

        output = wait_text(complete, f"{toolkit} complete {reference} with neighboring text preserved")
        expect(caret=len(output)-len(suffix), selection="")
        return output

    cases = [("CC1.17.1-200", ""), cited]
    # A default QLineEdit accepts up to 32767 UTF-16 units. Its multiline
    # counterpart can hold the full 46000-character verse + translation case.
    if multiline or toolkit != "qt":
        cases.append(("CC1.17.1-200VTR", cited[1]))
    for reference, citation in cases:
        expand_long(reference, citation)
        end = len(prefix) + len(reference)
        keys("-k", "BackSpace")
        expect(text=prefix + reference + suffix, caret=end, selection="")
        keys("-k", "BackSpace")
        expect(text=prefix + reference[:-1] + suffix, caret=end-1, selection="")

    # Replacing a selection must have the same undo semantics as typing a
    # reference. Restore its exact spelling, including case and range dash.
    reference = "cC1.17.1–200r"
    expand_long(reference, cited[1].replace("1-200", "1–200"), selected=True)
    keys("-k", "BackSpace")
    expect(text=prefix + reference + suffix, caret=len(prefix)+len(reference), selection="")

    # Returning to the same text and caret by ordinary keys must never
    # re-arm the long-range undo after typing or navigation.
    for action in ("type", "navigate"):
        output = expand_long(*cited)
        end = len(output) - len(suffix)
        if action == "type":
            keys("!")
            expect(text=output[:end] + "!" + suffix, caret=end+1)
            keys("-k", "BackSpace")
        else:
            keys("-k", "Left")
            expect(text=output, caret=end-1)
            keys("-k", "Right")
        expect(text=output, caret=end, selection="")
        keys("-k", "BackSpace")
        expect(text=output[:end-1] + suffix, caret=end-1, selection="")

    # External changes do not have to pass through the input method. Leave
    # both ends of the expansion and the caret unchanged. Undo must not
    # overwrite the application's edit in the middle of the 200 verses.
    output = expand_long(*cited)
    end = len(output) - len(suffix)
    at = output.index(" ", len(output)//2)
    change_character(at)
    altered = output[:at] + "#" + output[at+1:]
    expect(text=altered, caret=end, selection="")
    keys("-k", "BackSpace")
    expect(text=altered[:end-1] + suffix, caret=end-1, selection="")


def run_styled_word_references(reset, tap, chord, expect):
    # Expectations describe individual character ranges, including the
    # surrounding text. Scripture comes from the distributed text unchanged.
    renunciation = ("Arjuna said: O mighty-armed one, I wish to understand the purpose of renunciation "
                    "[tyāga] and of the renounced order of life [sannyāsa], O killer of the Keśī demon, master of the senses.")
    cases = (("BG1.1VTR", dict(UNICODE_REFERENCES)["BG1.1VTR"], [VERSE]),
             ("BG1.1-3VTR", dict(UNICODE_REFERENCES)["BG1.1-3VTR"], [VERSE,VERSE_2,VERSE_3]),
             ("BG18.1TR", renunciation + BREAK + "Bhagavad-gītā 18.1", ["tyāga","sannyāsa"]),
             ("BG1.1", VERSE, [VERSE]))
    legacy = str.maketrans("āīūṛṅñṭḍṇśṣḥṁṃĀĪŪṚṄÑṬḌṆŚṢḤṀṂ","äéüåìïöòëçñùààÄÉÜÅÌÏÖÒËÇÑÙÀÀ")
    keys = {"B":48,"G":34,"V":47,"T":20,"R":19,"1":2,"3":4,"8":9,".":52,"-":12}
    for hotkey,font in ((60,"ScaGoudy"),(61,"Aptos")):
        encode = (lambda text: text.translate(legacy)) if hotkey==60 else (lambda text:text)
        for ref,unicode,terms in cases:
            def check(value, italic, caret=True):
                body="See [" + value + "] (note)"
                ranges=[]
                start=0
                for word in [*italic,"(note)"]:
                    start=body.index(word,start)
                    end=start+len(word)
                    ranges.append([start,end])
                    start=end
                return expect(f"{font} {ref} text, exact italic spans, font and caret",lambda s:
                    all(v.replace("\u00a0"," ")==body for v in s[:2]) and
                    (not caret or s[2]==5+len(value)) and len(s)>17 and s[17]==[ranges,[font]])
            reset(hotkey,font)
            model_paste = ref in ("BG1.1VTR","BG18.1TR")
            chord(42,65 if model_paste else 66)  # In scripture tests, Shift+F7 enables the Word paste importer.
            check("",[])
            for char in ref:
                if char.isalpha(): chord(42,keys[char])
                else: tap(keys[char])
            source=check(ref,[])
            tap(29)
            output=encode(unicode)
            styled=[encode(word) for word in terms]
            check(output,styled)
            expect("Word redrew the styled output",lambda s:s[5]>source[5])
            check(output,styled)
            if model_paste:
                expect("Word accepted exactly one rich paste",lambda s:s[18]==1)
                chord(29,44)
                check(ref,[])
                tap(105)  # Invoke the same trigger with the caret inside its suffix.
                expect("caret before the R suffix",lambda s:s[2]==5+len(ref)-1)
                tap(29)
                check(output,styled)
            tap(14)
            check(ref,[])
            tap(29)
            check(output,styled)
            for key in (57,30,49,32): tap(key)
            saved=check(output+" and",styled)
            chord(29,19)
            expect("reopened saved rich scripture",lambda s:s[4]>saved[4])
            check(output+" and",styled,caret=False)
        # Backspace must also recover a reference the writer typed in italics.
        ref="BG1.1VTR"
        reset(hotkey,font)
        chord(42,63)  # Shift+F5 starts in an italic model-backed run.
        for char in ref:
            if char.isalpha(): chord(42,keys[char])
            else: tap(keys[char])
        original="See ["+ref+"] (note)"
        def original_italic(s):
            return s[:3]==[original,original,5+len(ref)] and len(s)>17 and s[17]==[[[0,len(original)]],[font]]
        source=expect("italic source reference",original_italic)
        tap(29)
        out=encode(dict(UNICODE_REFERENCES)[ref])
        end=5+len(out)
        body="See ["+out+"] (note)"
        expect("upright translation and citation inside an italic paragraph",lambda s:
               s[5]>source[5] and s[:3]==[body,body,end] and s[17]==[[[0,5+len(encode(VERSE))],[end,len(body)]],[font]])
        tap(14)
        expect("Backspace restored the italic reference and original caret",original_italic)
        reset(hotkey,font)
        chord(42,67)  # A different Word paragraph paints the same trigger.
        for char in ref:
            if char.isalpha(): chord(42,keys[char])
            else: tap(keys[char])
        tap(29)
        expect("matching text in another paragraph never authorizes paste",lambda s:
               len(s)>19 and s[19] and s[:2]==[original,original] and s[18]==0)
    print("PASS scripture replacement on painted pages and clipboard selections, exact bounds, saved styles, caret and Backspace in both fonts",flush=True)


def run_word_references(reset, tap, chord, expect):
    legacy_verse = ("dharma-kñetre kuru-kñetre samavetä yuyutsavaù\u2028"
                    "mämakäù päëòaväç caiva kim akurvata saïjaya")
    legacy_translation = ("Dhåtaräñöra said: O Saïjaya, after my sons and the sons of Päëòu "
                          "assembled in the place of pilgrimage at Kurukñetra, desiring to fight, "
                          "what did they do?")
    legacy_cases = references(
        (legacy_verse,
         "dåñövä tu päëòavänékaà vyüòhaà duryodhanas tadä\u2028äcäryam upasaìgamya räjä vacanam abravét",
         "paçyaitäà päëòu-puträëäm äcärya mahatéà camüm\u2028vyüòhäà drupada-putreëa tava çiñyeëa dhématä"),
        (legacy_translation,
         "Saïjaya said: O King, after looking over the army arranged in military formation by the sons of Päëòu, "
         "King Duryodhana went to his teacher and spoke the following words.",
         "O my teacher, behold the great army of the sons of Päëòu, so expertly arranged by your intelligent "
         "disciple the son of Drupada."), "Bhagavad-gétä")

    def type_reference_base():
        chord(42, 48)  # B
        chord(42, 34)  # G
        for key in (2, 52, 2):  # 1.1
            tap(key)

    def type_suffix(ref):
        for character in ref[len("BG1.1"):]:
            if character in "VTR":
                chord(42, {"V": 47, "T": 20, "R": 19}[character])
            else:
                tap({"-": 12, "3": 4}[character])

    def check(value):
        text = f"See [{value}] (note)"
        return expect(f"{font} {ref} with caret after {value!r} and only the note italic",
                      lambda s: all(v.replace("\u00a0", " ") == text for v in s[:2]) and
                      s[2:4] == [5 + len(value), font] and "".join(s[11]) == "(note)")

    for hotkey, font, cases in ((60, "ScaGoudy", legacy_cases), (61, "Aptos", UNICODE_REFERENCES)):
        for ref, passage in cases:
            reset(hotkey, font)
            chord(42, 66)  # Shift+F8 prepares an upright caret before an italic note.
            fresh = check("")
            type_reference_base()
            expect("Word proofed the reference", lambda s: s[5] > fresh[5])
            type_suffix(ref)
            source = check(ref)
            tap(29)
            check(passage)
            expect("Word proofed the expanded passage", lambda s: s[5] > source[5])
            tap(14)
            check(ref)
            tap(29)
            check(passage)
            for key in (57, 30, 49, 32):  # " and"
                tap(key)
            check(passage + " and")
            tap(14)
            final = check(passage + " an")
            chord(29, 19)
            expect("saved scripture and following style after reload",
                   lambda s: s[4] > final[4] and s[:2] == final[:2] and "".join(s[11]) == "(note)")

    # Independent hashes cover every letter, line separator, citation and neighbor
    # in both the rendered paragraph and the fixture's saved document model.
    long_cases = (
        (60, "ScaGoudy", "R", 15392, "e17976c74a2265fefcc4d89adc8ad3f99f2f4ae7247b7169ffcef7cae4374ff0"),
        (61, "Aptos", "R", 15392, "d97c5ad0c18547d43b540960e4d555e0c01729a7a6e4f68fa5597625dd93a2bf"),
        (60, "ScaGoudy", "VTR", 46384, "3ae5103a3662e2862def0d592f2d8811724f994338e51358c7e8487a571933d0"),
        (61, "Aptos", "VTR", 46384, "08f0acf79ed83aeea6a5bde534caa446f12fd06c280e43780ae08d3825c27621"),
    )
    for hotkey, font, suffix, body_length, digest in long_cases:
        ref = "CC1.17.1-200" + suffix
        reset(hotkey, font)
        chord(42, 66)
        check("")
        for char in ref:
            if char.isalpha():
                chord(42, {"C":46, "V":47, "T":20, "R":19}[char])
            else:
                tap({"1":2, "2":3, "7":8, "0":11, ".":52, "-":12}[char])
        source = check(ref)
        tap(29)
        end = 5 + body_length + len(BREAK + "Śrī Caitanya-caritāmṛta 1.17.1-200")
        expect(f"{font} full paginated {ref} and citation",
               lambda s: s[:4] == ["sha256:" + digest] * 2 + [end, font] and
               s[5] > source[5] and s[16] >= 3 and "".join(s[11]) == "(note)")
        tap(14)
        check(ref)
        chord(42, 2)
        check(ref + "!")
        tap(14)
        check(ref)
        tap(14)
        check(ref[:-1])

    # The visible tail and caret still match, but another edit on the first
    # page invalidates ownership. Backspace must remain an ordinary deletion.
    font, ref = "Aptos", "BG1.1-3VTR"
    reset(61, font)
    chord(42, 59)  # Shift+F1 prepares a change on the preceding page.
    fresh = check("")
    type_reference_base()
    expect("Word proofed the reference", lambda s: s[5] > fresh[5])
    type_suffix(ref)
    check(ref)
    tap(29)
    changed = dict(UNICODE_REFERENCES)[ref].replace("kuru-", "KURU-", 1)
    check(changed)
    tap(14)
    check(changed[:-1])

    # A supported prefix inside a longer reference must never expand on its own.
    reset(60, "ScaGoudy")
    type_reference_base()
    for key in (12, 10, 10, 105, 105, 105):  # -99, then move back to the end of BG1.1.
        tap(key)
    before = expect("caret inside the range", lambda s: s[:3] == ["(BG1.1-99).", "(BG1.1-99).", 6])
    tap(29)
    expect("range kept intact", lambda s: s[8] > before[8] and s[:3] == before[:3])
