# KeyJaya for Fcitx 5 on Arch Linux

KeyJaya 0.7.0 provides word conversion, letter cycling, and the 195 factory Unicode short triggers. It works in ordinary GTK and Qt text fields using their Fcitx input modules.

## Selected passage encoding

Choose an encoding in the tray, select the passage, and tap **Left Ctrl**. In Word, **Auto** uses Legacy for ScaGoudy and Unicode for Aptos within the same selection. Press **Backspace** immediately to restore the original passage. Multi-paragraph selections in Qt use the KeyJaya Qt input module.

## Editorial aids

Tap **Left Ctrl** at the end of a compound such as `Vyasa-puja` to get **Vyāsa-pūjā**. A tap inside a component targets that component. For English numbers, tap on `1,024` or `24th` to get **one thousand twenty-four** or **twenty-fourth**. An immediate **Backspace** restores the original.

Open the **KeyJaya tray → Editorial** menu to enable any of these preferences. All three start off.

- **auto-correct** fixes recognized typos when you finish a word, for example `teh` followed by Space becomes `the `.
- **auto-contraction** changes forms such as `dont` to `don’t`. Ambiguous words such as `well` and the abbreviation `ID` stay as typed.
- **auto-italics** applies italics to eligible dictionary terms when you tap Left Ctrl in Word for the web. An explicit tap can italicize a loanword such as *guru*. Known proper names such as **Kṛṣṇa** keep their existing formatting. Backspace immediately after the tap restores both the text and its original style.

The spelling and contraction switches work in supported GTK and Qt fields and the Chromium Word editor. Word can also italicize eligible terms in selected passages and scripture references. The terminal draft accepts explicit conversions only.

## Install

From the directory containing the package and checksum, run these commands.

```sh
sha256sum -c fcitx5-keyjaya-0.7.0-1-x86_64.pkg.tar.zst.sha256
sudo pacman -U ./fcitx5-keyjaya-0.7.0-1-x86_64.pkg.tar.zst
```

Use the standard Arch packages `fcitx5-gtk` for GTK and `fcitx5-qt` for Qt. Start Fcitx 5 in your desktop session. If it is already running, save your work and restart the session to load the new addon. Reopen the editor.

On Omarchy, restart Fcitx with `systemctl --user restart omarchy-fcitx5.service`. Run `keyjaya-setup-plain enable` as your desktop user, then reopen the regular **Text Editor**. Other applications keep their existing input modules. Update or rebuild the package after a Qt upgrade if Plain reports a plugin error.

For immediate conversions at a Bash prompt started by standalone Foot on Sway or Hyprland, run `enable -f /usr/lib/keyjaya/keyjaya_bash.so keyjaya_bash && keyjaya_bash` once per shell. Type `raja` and tap **Left Ctrl**, or type `s` and press **backtick**. The converted text appears in the editable line. **Backspace** immediately restores the original. **Enter** runs the command. **Ctrl+C** cancels the line.

For direct editing in Codex CLI, start `keyjaya-codex` in standalone Foot with tmux installed. In a KeyJaya-aware Typasya installation, start `typasya` as usual. **Left Ctrl**, **backtick** and immediate **Backspace** work in the editable Codex prompt and in a running Typasya exercise.

For an explicit draft in a supported Foot prompt, press **Ctrl+Shift+J** to start a draft. Use the word and letter shortcuts below, then **Enter** to insert or **Escape** to cancel. Inserting a draft does not run or send it.

For **direct typing in Word for the web**, run `keyjaya-setup-word-direct enable`, save your work and fully restart Chromium. In a ScaGoudy paragraph type `K` and tap **Left Ctrl** to display **Kṛṣṇa** in Balaram encoding. After `s`, press **backtick** to cycle the letter. Continue typing immediately after the converted text. The extension uses the font in the editable Word text run and does not use the clipboard. See the installed extension guide at `/usr/share/doc/keyjaya/word-direct-install.md`.

In Word, type `raja` and tap **Left Ctrl** once for **rāja**, again for **rājā**, and again to return to `raja`. In ScaGoudy the first two spellings are stored as `räja` and `räjä`. Backspace immediately after a conversion restores your typed spelling. Ordinary-word lookup uses the local KeyJaya dictionary and leaves the clipboard alone.

For **Word selection shortcuts** in Chromium, run `keyjaya-setup-word-keys enable`. Select one word or short trigger, press **Ctrl+C**, and then press **Super+Shift+J**. For a single letter, select it, press **Ctrl+C**, then **Super+Shift+L**. Keep Word focused. After the success notification, press **Ctrl+V** to apply the result to the selection. The Word copy supplies the font used to choose Unicode or Balaram legacy encoding. This works without a Word add-in and uses the clipboard. To remove the shortcuts use `keyjaya-setup-word-keys disable`.

For the **optional Word add-in**, run `keyjaya-setup-word`. In Word, use **Home → Add-ins → More Settings → Upload My Add-in** and choose `/usr/share/keyjaya/word/manifest.xml`. Open **KeyJaya** on the Home ribbon. In a ScaGoudy paragraph, type `K` and press **Ctrl+Alt+J** to expand in Balaram encoding. Press **Ctrl+Alt+L** after a letter to cycle it. The pane also provides buttons for both actions and for checking the font. Use Word’s Undo to restore the original. See the installed README for setup, certificate, and removal details.

## Top-bar controls

Open the top-bar tray drawer and click **KeyJaya**. Choose **Encoding → Legacy** to force Balaram or **Unicode** to force Unicode. Choose **Auto** to follow the document font in Word. To keep a manual choice in one Word tab only, leave the tray in Auto and open **Extensions → KeyJaya for Word** in that Chromium tab. Open **Keyboard shortcuts → Convert word** or **Cycle letter**, choose **Record shortcut…**, then press and release the desired key or combination. Escape cancels. To restore a default, choose **Tap Left Ctrl** or **Backtick**. Relaunch **KeyJaya** from the app launcher after quitting.

Choose **Encoding → No diacritics** for unaccented short triggers. Type `K` and tap Left Ctrl for **Krsna**, or `SP` for **Srila Prabhupada**. Backspace restores the trigger. Ordinary words keep their spelling, and backtick types literally.

On Omarchy, the tray assigns **Super+Shift+K** on first launch when the shortcut is free. To change it, choose **Keyboard shortcuts → Encoding mode → Record shortcut…**. Choose **Super+Shift+K** there to restore the default. The menu shows **Unassigned** if the default is taken. Choose **Disable shortcut** to release the key combination. You can still switch modes from the tray’s **Encoding** menu. On other desktops, assign `keyjaya-cycle-encoding` in your keyboard settings. Each press advances through **Auto → Unicode → Legacy → No diacritics → Auto** and briefly displays the selected mode. On Omarchy, the popup appears on the monitor with keyboard focus.

Open **KeyJaya → Short triggers…** to browse or search the full list beneath the top bar. Choose **New** to add a trigger. Select an existing trigger to edit or **Delete** it. To restore a deleted built-in, select **Show deleted built-ins**, select its row, and choose **Restore built-in**. Changes apply to Word, GTK, Qt, and Foot drafts.

## Try it

1. Type a capital `K`, release it, then tap **Left Ctrl** on its own. The single letter expands to **Kṛṣṇa**. Press **Backspace** immediately to restore `K`. You can use your editor's **Ctrl+K** shortcut as usual.
2. Type `Krishna` and tap **Left Ctrl** on its own. The word becomes **Kṛṣṇa**. Press **Backspace** immediately to restore `Krishna`.
3. Type `Rama`. Tap **Left Ctrl** repeatedly for **Rāma**, **Ramā**, **Rāmā**, and the original **Rama**.
4. Type `s`. Repeatedly press the **backtick** key to cycle through **ṣ**, **ś**, and **s**.

Other factory short triggers include `SP` for **Śrīla Prabhupāda**, `BG` for **Bhagavad-gītā**, and `6G` for **six Gosvāmīs**. See the [full trigger list](../dict/SHORT-TRIGGERS.md). Type the complete case-sensitive trigger and tap Left Ctrl. The caret can also be inside the trigger, or you can select it in full. For example, `sp` is not the `SP` shortcut.

Type `BG1.1` and tap **Left Ctrl** to insert the verse, type `BG1.1-3` for verses 1 through 3, or add `T` for translation only or `VT` for verse and translation together. Add a final `R` to include the citation, as in `BG1.1VTR` or `BG1.1-3VTR`. For a 200-verse range with a citation, use `CC1.17.1-200R`. An immediate **Backspace** restores the reference and leaves the caret at its end. Long-range undo in Qt 6 uses the KeyJaya input module. Plain uses it after `keyjaya-setup-plain enable`. For another Qt 6 editor, launch it with `QT_IM_MODULE=keyjaya`.

Word conversion also works with the caret inside a word or a passage selected. Typing or moving the caret ends KeyJaya's immediate undo. **Ctrl+C** remains the application's copy shortcut. If an editor cannot report the selected or surrounding text to Fcitx, KeyJaya leaves it unchanged.

The project README is installed at `/usr/share/doc/keyjaya/README.md`. Data notices and source details are under `/usr/share/doc/keyjaya/`. The Qt input module’s matching source and build file are in `/usr/share/doc/keyjaya/qt-source/`. Before uninstalling, run `keyjaya-setup-plain disable` and `keyjaya-setup-word --remove` if you enabled them. Remove the package with `sudo pacman -R fcitx5-keyjaya`.
