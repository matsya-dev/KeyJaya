# Enable KeyJaya direct typing in Word for the web

The Linux package installs the Chromium extension in `/usr/share/keyjaya/word-direct`. It works in the Chromium profile that opens the **Microsoft Word** web app on this Omarchy system. The extension is separate from the optional Microsoft Office add-in.

## Enable it for the next Chromium start

Run this as your desktop user.

```sh
keyjaya-setup-word-direct enable
```

The command adds KeyJaya to Omarchy’s existing Chromium extension list and keeps the other entries. It leaves open windows untouched. When you are ready, save any drafts, exit **all** Chromium windows including other Chromium web apps, then reopen Microsoft Word. An already-running Chromium process keeps its original startup flags.

## Load it in the current browser session

1. Save your Word document. Open `chrome://extensions` in a normal Chromium tab in the same profile as the Word web app.
2. Enable **Developer mode** if needed. Choose **Load unpacked**. In the folder picker press **Ctrl+L**, enter `/usr/share/keyjaya/word-direct`, and confirm the folder.
3. After KeyJaya appears on the extensions page, reload the saved Word document. No other browser window needs to close.

The [Chromium extension setup guide](https://developer.chrome.com/docs/extensions/get-started/tutorial/hello-world#load-unpacked) describes the same folder picker. A work or school administrator can restrict extension installation. KeyJaya does not change those policies.

## Type directly in a document

Leave the tray and the Word tab on **Auto** for normal use. In a ScaGoudy paragraph, type `K`, release Shift, and tap Left Ctrl by itself. The text should display **Kṛṣṇa**, stored as Balaram `Kåñëa`. Type `s` and press backtick to cycle its letter. The same gestures in Aptos produce Unicode. Backspace immediately after a conversion restores the original text.

In Word, type `raja` and tap **Left Ctrl** once for **rāja**, again for **rājā**, and again to return to `raja`. In ScaGoudy the first two spellings are stored as `räja` and `räjä`. Backspace immediately after a conversion restores your typed spelling. Ordinary-word lookup uses the local KeyJaya dictionary and leaves the clipboard alone.

If Word does not report the font, open **KeyJaya for Word** from Chromium’s Extensions menu in that Word tab. Choose **Legacy** for a legacy ScaGoudy document or **Unicode** for a Unicode document. A tab setting survives page reloads and opening a different document in that same tab. Choose **Auto** again when switching between documents that need different encodings. Closing the tab, restarting Chromium, or reloading the extension clears the tab setting.

Pause and the global encoding choice in the KeyJaya tray apply to Word too. If the tray is on **Legacy**, **Unicode**, or **No diacritics**, it takes precedence over the tab choice. The tray can also switch the word trigger to Right Ctrl and the letter trigger to F8. Direct typing requires a native editable Word paragraph and a collapsed caret. The extension leaves toolbars, form fields, and unsupported editing surfaces alone. The diagnostics panel reports the detected font mode, last gesture, and whether it was handled, without showing the document’s contents.

For a highlighted passage, tap **Left Ctrl** once. Word sometimes paints the highlight in its page view while the editing area shows a single caret. KeyJaya checks the marked paragraphs against Word’s own selection before sending the converted passage to Word. With Auto, ScaGoudy runs use legacy encoding and Aptos runs use Unicode. If Word reports a different selection during the lookup, the edit is canceled. When Word exposes a separate page for the selected paragraphs, KeyJaya sends the full passage through Word’s paste handler. On the supported Omarchy desktop, immediate **Backspace** asks Word to undo that paste. Word’s **Ctrl+Z** is also available. The final paragraph keeps its original ending, including an intentional blank line. The diagnostics panel confirms the edit when every changed paragraph matches on the visible page.

With **Editorial → auto-italics** on, the same tap also styles words in the selection. For example, `the raja and K` becomes “the *rāja* and Kṛṣṇa” in both ScaGoudy and Aptos. Already-converted words such as *rāja* can acquire italics on their own. KeyJaya keeps existing emphasis, blank paragraphs, and paragraph spacing when it sends the passage back to Word.

To diagnose a passage, select it, tap Left Ctrl, and wait three seconds before typing or undoing. Open KeyJaya’s Chromium extension panel. It reports how many editable paragraphs it saw, how many needed text changes, and how many matched immediately and after a redraw. If a separate Word page view can be matched to the same paragraphs, the panel also checks the text displayed there. It reports when it saw no redraw or lost the passage. These checks read the text currently displayed in the browser. Only counts and outcomes appear in the report, which lasts until the next word shortcut or document reload.

Choose **No diacritics** in the tray or the Word tab to expand short triggers into plain letters in either font. For example, `K` expands to **Krsna** in ScaGoudy and Aptos.

The local helper at `/usr/lib/keyjaya/keyjaya-word-focus-host` lets Word and Fcitx coordinate while the editor has focus. For automatic italics, the helper sends Word’s selection and italic shortcuts to the focused Word window. The helper receives command names. The selected text stays in Word.

## Update and removal

After a package update, click **Reload** on KeyJaya’s entry at `chrome://extensions` and reload the saved Word document, or restart Chromium when convenient.

To check that Chromium is running the updated code, open `chrome-extension://bbhieakoiaichiopembhhleabgmladdp/diagnostics.html#worker` in the Word profile. The page shows the active extension version. If the page is unavailable, use **Load unpacked** with the installed folder as described above, then reload your saved document.

To undo the launcher configuration, run `keyjaya-setup-word-direct disable`. If you used **Load unpacked**, also click **Remove** on KeyJaya’s entry at `chrome://extensions`. To release an extension loaded only on the command line, restart Chromium after saving your work. These changes leave the Fcitx addon and the Word selection shortcuts in place.


## Editorial controls

The tray’s **Editorial** submenu has independent **auto-correct**, **auto-contraction**, and **auto-italics** settings. Word follows the word and letter shortcuts recorded under **Keyboard shortcuts**. With italics enabled, tap the word shortcut on `raja` to get *rāja*, or on `guru` to italicize its existing spelling. The caret stays after the word. If you started in upright text, the next space, punctuation and words are upright. You can continue typing immediately after the Ctrl tap. If Word’s proofing later turns the following words italic while you are still typing there, KeyJaya rechecks their formatting and restores upright text. Known names retain their formatting. Immediate Backspace restores the original spelling and style.

The same Ctrl shortcut works in an italic passage. In italic ScaGoudy text, `K` expands to *Kṛṣṇa* (stored as `Kåñëa`) and `raja` converts to *rāja* (stored as `räja`). Typing continues in the passage’s existing italics.

**Auto-italics** also formats scripture references. Type `BG1.1VTR` and tap **Left Ctrl**. The entire verse is italic, and the translation and citation are upright. A translation containing a term such as *sannyāsa* in `BG18.1TR` italicizes just that term and any other eligible words. Blank lines separate the verse, translation, and citation. Auto uses Legacy in ScaGoudy and Unicode in Aptos. Press **Backspace** immediately to restore the reference.

The word shortcut also spells numbers and converts hyphenated compounds in the current run. For example, `24th` becomes **twenty-fourth**, and `Vyasa-puja` becomes **Vyāsa-pūjā**. Auto uses the document font, including Balaram encoding for legacy ScaGoudy.
