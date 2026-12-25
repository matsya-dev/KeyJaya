<p align="center">
  <img src="docs/images/keyjaya-logo.png" alt="KeyJaya की logo" width="96" height="96" align="middle">
  &nbsp;&nbsp;
  <img src="docs/images/keyjaya-demo.gif" alt="Typing and converting Hare Krishna, cycling Rama spellings, and expanding SP ki jaya" width="254" height="96" align="middle">
</p>

# KeyJaya

Kṛṣṇa is in Ctrl.

KeyJaya adds diacritics, expands abbreviations, and inserts scripture references as you type. It is available for Windows and for Arch Linux x86_64. The Windows app also converts between ASCII, Unicode, Balarama (Legacy), ITRANS, Devanagari, and Bengali script.

| Platform | Download | Setup |
| --- | --- | --- |
| Windows x64 | [Windows installer](https://github.com/matsya-dev/KeyJaya/releases/latest) | [Windows user guide](docs/USER_GUIDE.md) |
| Arch Linux x86_64 | [Linux 0.6.0 package and checksum](https://github.com/matsya-dev/KeyJaya/releases/tag/linux-v0.6.0) | [Linux quickstart](linux/packaging/QUICKSTART.md) |

## What you can do

- Add diacritics to a letter, word, or selection, and cycle through spelling variations.
- Convert scripts between Roman, Devanagari, and Bengali
- Insert scripture verses and translations.
- Expand text from short abbreviations to full diacriticized text.
- Add your own abbreviations and customize the keyboard shortcuts.
- Auto-correct common English typing mistakes and auto-insert apostrophes to contractions.
- Check Word shortcut conflicts from Customize shortcuts without changing Word's assignments.

## Get started on Windows

1. Download the **KeyJaya Setup** `.exe` from the latest release and run it.
2. Verify the white **की** icon is in the Windows system tray.
3. Type `Krishna` in a text field and tap **Left Ctrl** to get `Kṛṣṇa`.
4. Open **Cheat sheet** from the tray or read the [user guide](docs/USER_GUIDE.md) for all shortcuts, script conversion behaviors, triggers,
fonts, and settings.

Requires **Windows x64 and .NET Framework 4.8**. Balarama fonts are supplied
separately. See the [installation guide](docs/USER_GUIDE.md#installation) for
setup details.

## Get started on Arch Linux

1. Download the Linux package and its `.sha256` file from the [Linux release](https://github.com/matsya-dev/KeyJaya/releases/tag/linux-v0.6.0). Save both in the same directory.
2. From that directory, verify the download and install it.

   ```sh
   sha256sum -c fcitx5-keyjaya-0.6.0-1-x86_64.pkg.tar.zst.sha256 && sudo pacman -U ./fcitx5-keyjaya-0.6.0-1-x86_64.pkg.tar.zst
   ```

3. Restart Fcitx 5 and reopen your GTK 4 or Qt 6 editor. Type `Krishna` and tap **Left Ctrl** for **Kṛṣṇa**.

The Linux tray lets you manage short triggers, record shortcuts, and choose an encoding. In Word for the web, the Chromium extension detects ScaGoudy for Legacy encoding and Aptos for Unicode. See the [Linux guide](linux/README.md) for Word setup, terminal input, and scripture ranges.

## A few examples

| Type | Then press | Result in Unicode |
| --- | --- | --- |
| `Krishna` | Left Ctrl | `Kṛṣṇa` |
| `Rama` | Left Ctrl repeatedly | `Rāma` → `Ramā` → `Rāmā` → `Rama` |
| `SP` | Left Ctrl | `Śrīla Prabhupāda` |
| `a` | &#96; [Backtick] | `ā` |


## More information

[Report a bug](https://github.com/matsya-dev/KeyJaya/issues/new?template=bug-report.yml)
· [Privacy](docs/PRIVACY.md)
· [Build from source](docs/BUILDING.md)
· [Release notes](docs/DEVELOPMENT_RELEASE_NOTES.md)

KeyJaya's original code is [MIT licensed](LICENSE). Book texts and third-party
dictionaries retain their own terms; see [licensing](docs/LICENSING.md).
