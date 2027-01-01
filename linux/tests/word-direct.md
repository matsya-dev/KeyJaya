# Testing direct typing in Word for the web

Run the release suite with `./bin/test -j3`. To rerun only the extension test with the default build directory, use `ctest --test-dir build -R '^keyjaya\.word\.direct$' --output-on-failure`. The Arch package verifier, `./bin/test-package`, includes the same checks against the unpacked extension and Fcitx addon from the release archive.

The test starts a private Sway desktop, D-Bus session, Fcitx instance and Chromium profile. It resolves a Word hostname to a TLS fixture on loopback, with a temporary certificate scoped to that browser process. It does not use a Microsoft account. A virtual keyboard sends distinct physical codes for left and right Ctrl, Shift, and backtick. The test checks the text stored by the fixture’s input handler, the text after a reload, the caret offset and the private clipboard. It exercises the packaged dictionary lookup through Chromium native messaging, including ordinary words, repeated taps, Unicode and Balaram output, undo and caret placement. It covers a caret inside `SP`, styled runs next to punctuation, ignored and mixed fonts, and ordinary copy shortcuts.

The dictionary tests type ordinary words in a private Word-format editor. They place the caret inside `raja` and tap Ctrl repeatedly to check `rāja → rājā → raja` (stored as `räja → räjä → raja` in ScaGoudy). They also check `mandala`, capitalization, immediate Backspace, subsequent typing before punctuation, protected words, and copying selected text with Ctrl+C. The native messaging lookup uses the compiled KeyJaya dictionary helper and the distributed tables.

The selected-passage regression can be run separately with `ctest --test-dir build -R passages --output-on-failure`. It drives both encodings in GTK, Qt and the local Chromium Word fixture. In the Word fixture it checks stored characters, ScaGoudy and Aptos font runs, italics, caret position, undo, and a saved-model reload. The long-selection cases use the four-paragraph sample, 64 paragraphs with alternating fonts, and one long paragraph containing both fonts. They exercise delayed key delivery and proofing redraws during dictionary lookup.

## Live Word acceptance

In a disposable Word document, set an editable paragraph to the legacy ScaGoudy font. Type uppercase K, release Shift and tap Left Ctrl. Type an exclamation mark and a space. Type s, press backtick once, then type another exclamation mark. The expected display is **Kṛṣṇa! ṣ!**. Wait for Word to finish saving, reload the document and confirm that both conversions and punctuation survived. In ScaGoudy the underlying text is `Kåñëa! ñ!`. In a Unicode paragraph, the stored text is `Kṛṣṇa! ṣ!`. Avoid relying solely on how the glyphs look.

For an ordinary word, type `raja` and tap the configured conversion Ctrl once. The expected display is **rāja**. A second tap gives **rājā**, and an immediate Backspace restores **raja**. Repeat with the caret inside the word and type an exclamation mark after conversion to confirm that the caret moved to the end.

If the result differs, open the KeyJaya extension popup for that Word document. Its report describes the editable surface, font mode, and last key handled. Do not include any manuscript text when reporting those fields. A local fixture cannot establish which editor surface a particular Word account uses or whether Microsoft saved a conversion.

The normal browser test uses the Wayland flags of this Omarchy installation. A second run with `--focus-host --wayland-ime` enables Chromium’s native input path and verifies that Word receives the gesture without an overlapping Fcitx edit. It also simulates Word replacing the active text run or resetting the caret after handling the edit.
