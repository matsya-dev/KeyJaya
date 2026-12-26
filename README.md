<p align="center">
  <img src="docs/images/keyjaya-logo.png" alt="KeyJaya की logo" width="96" height="96" align="middle">
  &nbsp;&nbsp;
  <img src="docs/images/keyjaya-demo.gif" alt="Typing and converting Hare Krishna, cycling Rama spellings, and expanding SP ki jaya" width="254" height="96" align="middle">
</p>

# KeyJaya

Kṛṣṇa is in Ctrl.

KeyJaya adds diacritics, expands abbreviations, and inserts scripture references as you type. It is available for Windows, macOS, and Arch Linux x86_64. The Windows and macOS apps also convert between ASCII, Unicode, Balarama (Legacy), ITRANS, Devanagari, and Bengali script.

## Downloads

Each platform has its own release entry and installation package. Download the package and checksum for your operating system from its release page (all releases are listed [here](https://github.com/matsya-dev/KeyJaya/releases)). The releases may have different version numbers.

| Platform | Release | Installer / package | Setup |
| --- | --- | --- | --- |
| Windows x64 | [Windows 1.9.11](https://github.com/matsya-dev/KeyJaya/releases/tag/v1.9.11) | [Download .exe](https://github.com/matsya-dev/KeyJaya/releases/download/v1.9.11/KeyJaya-Setup-v1.9.11.exe) | [Windows user guide](docs/USER_GUIDE.md) |
| macOS 13+ (Apple silicon and Intel) | [macOS 1.9.11](https://github.com/matsya-dev/KeyJaya/releases/tag/mac-v1.9.11) | [Download .pkg](https://github.com/matsya-dev/KeyJaya/releases/download/mac-v1.9.11/KeyJaya-Setup.pkg) | [macOS user guide](mac/README.md) |
| Arch Linux x86_64 | [Linux 0.6.0](https://github.com/matsya-dev/KeyJaya/releases/tag/linux-v0.6.0) | [Download .pkg.tar.zst](https://github.com/matsya-dev/KeyJaya/releases/download/linux-v0.6.0/fcitx5-keyjaya-0.6.0-1-x86_64.pkg.tar.zst) | [Linux quickstart](linux/packaging/QUICKSTART.md) |

The macOS package is self-contained: no developer tools or separate .NET installation are required. The macOS release is published by GitHub Actions only after installer verification on both Intel and Apple silicon. If the first macOS download is not yet available, check the [macOS installer workflow](https://github.com/matsya-dev/KeyJaya/actions/workflows/macos.yml) for build status.

## What you can do

- Add diacritics to a letter, word, or selection, and cycle through spelling variations.
- Convert scripts between Roman, Devanagari, and Bengali (Windows and macOS).
- Insert scripture verses and translations.
- Expand text from short abbreviations to full diacriticized text.
- Italicize eligible Sanskrit and Bengali terms automatically, following BBT/BVT style; supported editors vary by platform.
- Add your own abbreviations and customize the keyboard shortcuts.
- Auto-correct common English typing mistakes and auto-insert apostrophes to contractions.
- Check Word shortcut conflicts from Customize shortcuts without changing Word's assignments (Windows).

## Get started on Windows

1. Download the **KeyJaya Setup** `.exe` from the [Windows release](https://github.com/matsya-dev/KeyJaya/releases/tag/v1.9.11) and run it.
2. Verify the white **की** icon is in the Windows system tray.
3. Type `Krishna` in a text field and tap **Left Ctrl** to get `Kṛṣṇa`.
4. Open **Cheat sheet** from the tray or read the [user guide](docs/USER_GUIDE.md) for all shortcuts, script conversion behaviors, triggers,
fonts, and settings.

Requires **Windows x64 and .NET Framework 4.8**. Balarama fonts are supplied
separately. See the [installation guide](docs/USER_GUIDE.md#installation) for
setup details.

## Get started on macOS

1. Download **KeyJaya-Setup.pkg** from the [macOS release](https://github.com/matsya-dev/KeyJaya/releases/tag/mac-v1.9.11) and open it.
   macOS may block it the first time; see [below](#macos-security-warning).
2. Click through the installer. KeyJaya opens and shows a welcome window.
3. Turn on **KeyJaya** under System Settings → Privacy & Security →
   **Accessibility**. The welcome window takes you there.
4. Find **की** in the menu bar, type `Krishna`, and tap **Left Control** to get `Kṛṣṇa`.

Requires **macOS 13 Ventura or later** (Apple silicon or Intel); nothing else to install.
More in the [Mac guide](mac/README.md).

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
| `BG18.66` | Left Ctrl | the verse (`BG18.66T` for the translation) |
| `a` | &#96; [Backtick] | `ā` |

## Shortcuts

| Action | Windows | macOS | Linux |
| --- | --- | --- | --- |
| Convert or cycle a word, short trigger, verse, number, or selection | Left Ctrl tap | Left Control tap | Left Ctrl tap |
| Diacritic on one letter | &#96; (Backtick) | &#96; (Backtick) | &#96; (Backtick) |
| Undo a conversion immediately | Backspace | Delete (Backspace) | Backspace |
| Selection to Unicode / Balarama | `Ctrl+.` / `Ctrl+,` | `⌃.` / `⌃,` | Tray encoding options (font-aware in Word for the web) |
| Selection to plain Roman, ITRANS, Devanagari, Bengali | `Ctrl+/`, `Ctrl+\`, `Ctrl+[`, `Ctrl+]` | `⌃/`, `⌃\`, `⌃[`, `⌃]` | No diacritics encoding for short triggers; script shortcuts not available |
| Change typing shortcuts | Tray → **Customize shortcuts…** | की → **Customize Keys…** | Tray → **Conversion shortcuts** |

## Platform comparison

| Feature | Windows | macOS | Arch Linux |
| --- | --- | --- | --- |
| Letter, word and selection conversion, spelling cycles, undo | Yes | Yes | Supported GTK 4, Qt 6 and Word for the web surfaces |
| Short triggers, scripture verses/translations, numbers | Yes | Yes | Yes |
| Unicode / Balarama (Legacy) | Font-aware or manual | Font-aware or manual | Manual; font-aware in Word for the web |
| ITRANS, Devanagari and Bengali conversion shortcuts | Yes | Yes | Not available |
| Automatic BBT/BVT italics | Yes | Supported rich-text editors and Markdown | Word for the web (direct typing) |
| Autocorrect and automatic contractions | Yes | Yes (not terminals/code editors) | Supported GTK, Qt and Chromium Word fields |
| Personal abbreviations / short triggers | Built-in editor | Editable abbreviation file | Tray editor |
| Customizable keys, pause, start at login | Yes | Yes | Yes |
| Word shortcut conflict check | Yes | Not available | Not available |
| Terminal composition | See Windows guide | Plain conversion | Foot draft mode |
| Installation package | `.exe` | Universal `.pkg` | Arch `.pkg.tar.zst` |
| Installation requirements | Windows x64, .NET Framework 4.8 | macOS 13+ | Arch Linux x86_64, Fcitx 5 |

## macOS security warning

KeyJaya isn't notarized by Apple (that needs a paid developer account), so macOS asks
you to confirm the download the first time:

- **macOS 15 Sequoia and later:** open the `.pkg`, click **Done** on the "Not Opened"
  message, then go to **System Settings → Privacy & Security**, scroll down to the
  message about KeyJaya-Setup.pkg, click **Open Anyway**, and confirm with your password.
- **macOS 13 Ventura and 14 Sonoma:** Control-click the `.pkg` in Finder, choose
  **Open**, then click **Open** again.

Only do this for the file you downloaded from this repository's Releases page. To check
it, compare `shasum -a 256 ~/Downloads/KeyJaya-Setup.pkg` with the release's
`KeyJaya-Setup.pkg.sha256`. Keep Gatekeeper turned on; KeyJaya never asks you to turn it off.
The installed app opens normally after that.

On Windows the installer is also unsigned, so SmartScreen may show an
unrecognized-app warning; compare its SHA-256 with the release's **SHA256SUMS.txt**.

## Troubleshooting

- **Windows:** see [Troubleshooting](docs/USER_GUIDE.md#troubleshooting) in the user guide.
- **macOS:** see [If something's off](mac/README.md#if-somethings-off) in the Mac guide.
  The most common fix after an update: remove KeyJaya from the Accessibility list with
  **–**, then turn it on again from **की → Welcome & Setup…**.
- **Linux:** see the [Linux guide](linux/README.md) and [quickstart](linux/packaging/QUICKSTART.md) for Fcitx 5, application integration, and troubleshooting.

## More information

[Report a bug](https://github.com/matsya-dev/KeyJaya/issues/new?template=bug-report.yml)
· [Privacy](docs/PRIVACY.md)
· [Release notes](docs/DEVELOPMENT_RELEASE_NOTES.md)
· [Architecture](docs/ARCHITECTURE.md)

## Build from source

- **Windows:** [docs/BUILDING.md](docs/BUILDING.md).
- **macOS:** `bash mac/package.sh` builds `mac/dist/KeyJaya-Setup.pkg`;
  `bash mac/build.sh` builds and installs a development copy. See
  [Build from source](mac/README.md#build-from-source).
- **Linux:** see [Build and test from source](linux/README.md#build-and-test-from-source).

Contributions are welcome through issues and pull requests.

KeyJaya's original code is [MIT licensed](LICENSE). Book texts and third-party
dictionaries retain their own terms; see [licensing](docs/LICENSING.md). The macOS
version was contributed by Ambareesh, reusing KeyJaya's engine unchanged.
