# KeyJaya for Linux 0.6.0

KeyJaya adds Sanskrit diacritics as you type in GTK 4 and Qt 6 applications using Fcitx 5. It also supports composition in Foot and font-aware word conversion, short triggers and letter cycles in Word for the web. This release for Arch Linux x86_64 includes the offline word dictionary, letter cycles, and 195 factory short triggers.

| In a text field | Result |
| --- | --- |
| Type uppercase `K`, release it, and tap **Left Ctrl** | `Kṛṣṇa` |
| Type `Krishna` and tap **Left Ctrl** | `Kṛṣṇa` |
| Type `Rama` and keep tapping **Left Ctrl** | `Rāma` → `Ramā` → `Rāmā` → `Rama` |
| Type `s` and press **backtick** repeatedly | `ṣ` → `ś` → `s` |
| Press **Backspace** immediately after a conversion | Restore the original word or letter |

Tap Left Ctrl on its own. You can place the caret inside a word or just after it. Selecting a passage converts complete recognized words and preserves punctuation. Unknown words and protected English words stay unchanged. **Ctrl+C** still copies normally.

Backtick cycles only the letter immediately before the caret. The supported base letters are **a, i, u, r, l, n, s, t, d, h, m**, in either case. A backtick after a space or an unsupported letter is inserted literally. Typing, navigation, or changing focus ends KeyJaya’s Backspace undo.

## Editorial aids

Tap **Left Ctrl** at the end of a compound such as `Vyasa-puja` to get **Vyāsa-pūjā**. A tap inside a component targets that component. For English numbers, tap on `1,024` or `24th` to get **one thousand twenty-four** or **twenty-fourth**. An immediate **Backspace** restores the original.

Open the **KeyJaya tray → Editorial** menu to enable any of these preferences. All three start off.

- **auto-correct** fixes recognized typos when you finish a word, for example `teh` followed by Space becomes `the `.
- **auto-contraction** changes forms such as `dont` to `don’t`. Ambiguous words such as `well` and the abbreviation `ID` stay as typed.
- **auto-italics** applies italics to eligible dictionary terms when you tap Left Ctrl in Word for the web. If you type `raja` in upright text, tap Left Ctrl, then type ` and more`, the result is *rāja* and more. Text you were already typing in italics continues in italics. An explicit tap can italicize a loanword such as *guru*. Known proper names such as **Kṛṣṇa** keep their existing formatting. Backspace immediately after the tap restores both the text and its original style.

The spelling and contraction switches work in supported GTK and Qt fields and the Chromium Word editor. Rich-text italics apply to individual Word conversions. The terminal draft accepts explicit conversions only.

## Short triggers

Open **KeyJaya → Short triggers…** to see all active built-in and personal triggers in a panel beneath the top bar. Search by trigger or expansion, or choose **New** to add one. Select a row to edit, rename, or **Delete** it. Deleting a built-in turns it off for your account. To bring it back, select **Show deleted built-ins**, select its row, and choose **Restore built-in**. You can also restore the original expansion of a built-in you have edited.

Enter the expansion once in Unicode. KeyJaya uses it in GTK, Qt, Foot drafts, and Word, applying the active encoding. For example, **Śrī Guru** becomes **Sri Guru** in No diacritics mode. Personal entries are saved in your user configuration (`keyjaya/short-triggers.json`) and can be changed while your editor is open.

Type a complete trigger, release its keys, then tap **Left Ctrl**. For example, `K` expands to **Kṛṣṇa**, `R` to **Rāma**, `HK` to **Hare Kṛṣṇa**, and `SP` to **Śrīla Prabhupāda**. Case matters. An immediate **Backspace** restores the typed trigger. Holding Ctrl while pressing K still belongs to the application. See the [full short-trigger list](dict/SHORT-TRIGGERS.md).

## Install on Arch Linux x86_64

With the package and its checksum in the same directory, verify and install the package.

```sh
sha256sum -c fcitx5-keyjaya-0.6.0-1-x86_64.pkg.tar.zst.sha256
sudo pacman -U ./fcitx5-keyjaya-0.6.0-1-x86_64.pkg.tar.zst
```

If your Fcitx 5 setup lacks the standard GTK or Qt integration, install the relevant Arch package, `fcitx5-gtk` or `fcitx5-qt`. Restart your Fcitx session and reopen your editor after installing the addon. KeyJaya loads as an addon in an existing Fcitx 5 setup. Keep your current keyboard layout. If an app does not respond, start it with `GTK_IM_MODULE=fcitx` (GTK 4) or `QT_IM_MODULE=fcitx` (Qt 6) in its environment. Both use the standard toolkit modules.

For a quick check, type `Krishna`, tap **Left Ctrl**, then press **Backspace**. The text should go from `Krishna` to `Kṛṣṇa` and back. To uninstall, run `sudo pacman -R fcitx5-keyjaya` and restart the session.

## Omarchy Text Editor (Plain)

On Omarchy, run `keyjaya-setup-plain enable` once as your desktop user. Save your work and reopen **Text Editor** normally. The ordinary launcher, Omarchy editor shortcut and file-open route now start Plain with its KeyJaya Qt module. Other Qt applications keep their current settings. To reverse the integration, run `keyjaya-setup-plain disable`. You can also run `keyjaya-plain` from a terminal to enable KeyJaya for one launch. Rebuild or update the input module if a Qt upgrade makes it incompatible.

## Foot terminal and Codex CLI

In a regular Foot window, press **Ctrl+Shift+J** before typing the text to convert. In the draft, type `K` and tap **Left Ctrl** for **Kṛṣṇa**, or type `s` and press **backtick** for **ṣ**. Immediate **Backspace** restores the original trigger or letter. **Enter** inserts the draft into the current Bash command line or Codex prompt. A second Enter belongs to the application. **Escape** discards the draft. Outside the draft, shell backticks and Ctrl+C keep their usual behavior. Use the draft only for ordinary text. It visibly displays what you type.

KeyJaya uses Fcitx’s Wayland input method and a terminal that advertises terminal input and supports preedit. Foot, Bash and Codex CLI are tested. SSH terminals, other terminal emulators and other compositors have not been verified.

## KeyJaya in the top-bar drawer

Open the top bar’s tray drawer and click **KeyJaya**. Look for the **की** logo. Hover to see the current mode. Choose **Encoding → Legacy** to force legacy output, **Unicode** to force Unicode, or **Auto** to use the Word tab preference and then the document font. Auto uses Unicode in GTK, Qt and terminal composition. A forced tray mode applies to all of these applications. To set only one Word document tab, leave the tray in Auto and open **Extensions → KeyJaya for Word** in that Chromium tab.

Choose **Encoding → No diacritics** for unaccented short triggers. Type `K` and tap Left Ctrl for **Krsna**, or `SP` for **Srila Prabhupada**. Backspace restores the trigger. Ordinary words keep their spelling, and backtick types literally.

Open **Conversion shortcuts → Convert word** or **Cycle letter**, choose **Record shortcut…**, then press and release the desired key or combination. Escape cancels. To restore a default, choose **Tap Left Ctrl** or **Backtick**. **Pause conversions** leaves the tray available. **Restart KeyJaya** resumes the controller and resets its pending conversion state. **Quit KeyJaya** pauses typing conversions and closes the icon. To bring it back, launch **KeyJaya** from the application launcher. The tray starts automatically on desktop login. The separate optional Office add-in retains its own controls.

## Word for the web

### Direct typing in Chromium

Enable the **KeyJaya for Word** extension with `keyjaya-setup-word-direct enable`, save your work and restart Chromium. In an editable Word paragraph, type `K` and tap **Left Ctrl**. KeyJaya uses the font assigned to the text. In legacy **ScaGoudy**, it inserts the Balaram characters `Kåñëa`, which display as **Kṛṣṇa**. With a Unicode font it inserts **Kṛṣṇa** directly. Type `s` and press **backtick** to cycle its diacritic. The caret lands immediately after the replacement, before any following punctuation. **Ctrl+C** remains available and direct conversions leave your clipboard alone.

Direct typing also uses the offline word dictionary. For example, type `raja` and tap the word shortcut to cycle **rāja → rājā → raja**. The first spelling follows KeyJaya’s dictionary preferences, including **rāja** for this word. An immediate Backspace restores the original spelling. Only the requested word goes to the local dictionary helper. It requires a Word editing surface with an identifiable text run and font. When Word does not expose those, use the selection shortcuts below. The **KeyJaya for Word** popup shows the editing surface, font mode and last gesture. The Word extension and Fcitx coordinate while the Word editor has focus so that only one handles a conversion. The [Chromium setup guide](docs/word-direct-install.md) includes another way to load the extension and instructions for removing it.

### Word selection shortcuts on Omarchy

You can convert a selection in Chromium without an Office add-in. Run `keyjaya-setup-word-keys enable` once, then open Word in your usual Chromium window.

1. Select one complete word or short trigger such as `K` in the document and press **Ctrl+C**. Keep the selection and Word window focused. Press **Super+Shift+J** for a word or short trigger, or **Super+Shift+L** for one copied letter.
2. KeyJaya uses the copy you just made. It reads Word’s font information from the clipboard and puts the conversion there. If the source, font, or text is ambiguous, it declines the conversion.
3. After the success notification, press **Ctrl+V** while the same text is selected. This replaces it in the document. Use Word’s Undo to restore the original. Leave Word focused until the notification appears.

For legacy ScaGoudy, `K` becomes the stored string `Kåñëa`, which displays as **Kṛṣṇa** in that font. A Unicode font produces the Unicode string `Kṛṣṇa`. The shortcut uses your clipboard and leaves the converted text there. It never pastes automatically. Plain text paste lets Word keep the destination formatting. `keyjaya-setup-word-keys disable` removes these two shortcuts.

### Optional Office add-in

Run `keyjaya-setup-word` as your desktop user. In Word, open **Home → Add-ins → More Settings → Upload My Add-in**, and select `/usr/share/keyjaya/word/manifest.xml`. A managed tenant may require an administrator to deploy the add-in. Open **KeyJaya** on the Home ribbon. **Check font at caret** shows the font returned by Word.

Type `K` in the document and press **Ctrl+Alt+J** with the caret after the word, or select it and click **Convert word or short trigger**. For the letter before the caret use **Ctrl+Alt+L** or **Cycle preceding letter**. Word’s Undo restores the original text. The add-in shortcuts depend on the Office host. The pane buttons perform the same actions.

The add-in reads the Word range’s assigned font on every conversion. With **ScaGoudy** it stores `Kåñëa`, the Balaram codes for **Kṛṣṇa**. With **Aptos** or **ScaGoudy Unicode** it stores `Kṛṣṇa`. A missing or mixed font reported by Word leaves the text untouched. Rendering depends on the font available in Word. The add-in does not modify the document’s fonts or install fonts on the computer.

The helper serves the pane at `https://localhost:43128` and registers a localhost-only certificate for Chromium in your user account. The local dictionary receives one token for lookup. Microsoft’s Office.js library is loaded from its CDN. Remove the add-in in Word and run `keyjaya-setup-word --remove` before uninstalling the system package. See [Microsoft’s sideloading instructions](https://learn.microsoft.com/en-us/office/dev/add-ins/testing/sideload-office-add-ins-for-testing).

## Compatibility

The release supports plain text in GTK 4 and Qt 6 fields that expose the text around the caret to Fcitx. Password fields and active input-method compositions are skipped. In terminals, conversions are confined to an explicitly started draft. With the stock input modules, in some multiline fields the end of a paragraph can look identical to a selection spanning several paragraphs. If conversion there does nothing, add a trailing space and place the caret before it. The space is preserved. The stock Qt module can also withhold surrounding text for very long paragraphs.

Type a Bhagavad-gītā reference and tap **Left Ctrl**. Use `BG1.1-3` for verses 1 through 3, `BG1.1T` for the translation, or `BG1.1VT` for verse 1 followed by its translation. Add a final `R` for one citation after a blank line. For example, `BG1.1VTR` ends with **Bhagavad-gītā 1.1** and `BG1.1-3VTR` ends with **Bhagavad-gītā 1.1-3**. The indexed scripture pack supports up to 200 verses in the same chapter. For example, `CC1.17.1-200R` inserts the first 200 verses of Caitanya-caritāmṛta, Ādi 17, with one citation. Use `VTR` to include the translations. The caret lands after the passage. Press **Backspace** immediately to restore the reference, or continue typing in the current style. In Word for the web, Auto encoding uses legacy characters for ScaGoudy and Unicode for fonts such as Aptos. Verse and translation lookups work offline. Long-range undo in Qt 6 uses the KeyJaya input module. The configured Plain editor already uses it. Launch another Qt 6 editor with `QT_IM_MODULE=keyjaya` to enable it.

The Qt editor integration applies only to Plain or an application explicitly launched with the module.

## Build and test from source

```sh
./bin/test
./bin/package
./bin/test-package
```

The first command builds the default release profile and runs the automated tests. Native integration tests drive GTK and Qt widgets in private headless Wayland and D-Bus sessions. They check actual text, caret positions, and the clipboard. The second command creates the Arch package and its SHA-256 checksum in `dist/`. The third command installs the package with pacman in a temporary root and exercises the packaged clients. With a 0.5.1, 0.5.0 or 0.4.1 archive and its checksum in `dist/`, it also tests an upgrade. To require that upgrade and check a copy of your shortcuts, encoding settings and personal triggers, run `./bin/test-package --upgrade-from dist/fcitx5-keyjaya-0.5.1-1-x86_64.pkg.tar.zst --settings ~/.config/keyjaya/control.json`. The [CI workflow](../.github/workflows/linux.yml) lists the build and test dependencies.

For data origins and licensing, see [dictionary provenance](data/PROVENANCE.md). The word and scripture indexes are verified against the KeyJaya 1.9.11 manifest. See the [scripture reference guide](docs/experimental.md) for the supported books and range syntax.
