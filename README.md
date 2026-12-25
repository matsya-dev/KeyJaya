<p align="center">
  <img src="docs/images/keyjaya-logo.png" alt="KeyJaya की logo" width="96" height="96" align="middle">
  &nbsp;&nbsp;
  <img src="docs/images/keyjaya-demo.gif" alt="Typing and converting Hare Krishna, cycling Rama spellings, and expanding SP ki jaya" width="254" height="96" align="middle">
</p>

# KeyJaya

Kṛṣṇa is in Ctrl.

KeyJaya adds diacritics, expands abbreviations, and converts text between ASCII,
Unicode, Balarama (Legacy), ITRANS, Devanagari, and Bengali script. It runs in the
Windows system tray and the macOS menu bar, on the same conversion engine and
dictionaries.

## Download

<!-- macOS: once a release includes KeyJaya-Setup.pkg, replace the "coming with the next
     release" text below with:
     **[Download KeyJaya-Setup.pkg](https://github.com/matsya-dev/KeyJaya/releases/latest/download/KeyJaya-Setup.pkg)** -->

<table>
<tr>
<th width="50%">Windows</th>
<th width="50%">macOS</th>
</tr>
<tr>
<td valign="top">

**[Download KeyJaya Setup (.exe)](https://github.com/matsya-dev/KeyJaya/releases/latest)**

Windows x64 with .NET Framework 4.8

</td>
<td valign="top">

**KeyJaya-Setup.pkg**: coming with the next release.
Until then, [build it from source](mac/README.md#build-from-source).

macOS 13 Ventura or later, Apple silicon or Intel

</td>
</tr>
</table>

Both installers include the dictionaries and everything else KeyJaya needs. You don't
need developer tools, Python, Homebrew or .NET. [User guide](docs/USER_GUIDE.md)
· [Mac guide](mac/README.md)

## What you can do

- Add diacritics to a letter, word, or selection, and cycle through spelling variations.
- Convert scripts between Roman, Devanagari, and Bengali.
- Insert scripture verses and translations.
- Expand text from short abbreviations to full diacriticized text.
- Italicize Sanskrit and Bengali terms automatically, following BBT/BVT style.
- Add your own abbreviations and customize the keyboard shortcuts.
- Auto-correct common English typing mistakes and auto-insert apostrophes to contractions.
- Check Word shortcut conflicts from Customize shortcuts without changing Word's assignments (Windows).

## Get started

<table>
<tr>
<th width="50%">Windows</th>
<th width="50%">macOS</th>
</tr>
<tr>
<td valign="top">

1. Download the **KeyJaya Setup** `.exe` from the latest release and run it.
2. Find the white **की** icon in the system tray.
3. Type `Krishna` in a text field and tap **Left Ctrl** to get `Kṛṣṇa`.
4. Open **Cheat sheet** from the tray, or read the [user guide](docs/USER_GUIDE.md).

Balarama fonts are supplied separately. See the
[installation guide](docs/USER_GUIDE.md#installation).

</td>
<td valign="top">

1. Download **KeyJaya-Setup.pkg** from the latest release and open it.
   macOS may block it the first time; see [below](#macos-security-warning).
2. Click through the installer. KeyJaya opens and shows a welcome window.
3. Turn on **KeyJaya** under System Settings → Privacy & Security →
   **Accessibility**. The welcome window takes you there.
4. Find **की** in the menu bar, type `Krishna`, and tap **Left Control** to get `Kṛṣṇa`.

More in the [Mac guide](mac/README.md).

</td>
</tr>
</table>

## A few examples

| Type | Then press (Windows and Mac) | Result in Unicode |
| --- | --- | --- |
| `Krishna` | Left Ctrl | `Kṛṣṇa` |
| `Rama` | Left Ctrl repeatedly | `Rāma` → `Ramā` → `Rāmā` → `Rama` |
| `SP` | Left Ctrl | `Śrīla Prabhupāda` |
| `BG18.66` | Left Ctrl | the verse (`BG18.66T` for the translation) |
| `a` | &#96; [Backtick] | `ā` |

## Shortcuts

| Action | Windows | macOS |
| --- | --- | --- |
| Convert or cycle a word, abbreviation, verse, number, or selection | Left Ctrl tap | Left Control tap |
| Diacritic on one letter | &#96; (Backtick) | &#96; (Backtick) |
| Undo a conversion | Backspace right after | Delete right after |
| Selection to Unicode / Balarama | `Ctrl+.` / `Ctrl+,` | `⌃.` / `⌃,` |
| Selection to plain Roman, ITRANS, Devanagari, Bengali | `Ctrl+/`, `Ctrl+\`, `Ctrl+[`, `Ctrl+]` | `⌃/`, `⌃\`, `⌃[`, `⌃]` |
| Change shortcuts | Tray → **Customize shortcuts…** (all eight) | की → **Customize Keys…** (all eight) |

## Windows and macOS compared

| Feature | Windows | macOS |
| --- | --- | --- |
| Letter, word and selection conversion, spelling cycle, undo | ✓ | ✓ |
| Abbreviations, scripture verses and translations, numbers | ✓ | ✓ |
| Unicode / Balarama (Legacy) output | ✓, or detected from the font | ✓, or detected from the font |
| Plain Roman, ITRANS, Devanagari and Bengali shortcuts | ✓ | ✓ |
| Automatic BBT/BVT italics | ✓ | ✓ (TextEdit, Notes, Pages, Word, Google Docs, Markdown editors) |
| Autocorrect and automatic contractions | ✓ | ✓ (not in terminals and code editors) |
| Add or edit abbreviations | built-in editor | opens the abbreviation file |
| Customizable keys | all eight actions | all eight actions |
| Word shortcut conflict check | ✓ | — |
| Start at sign-in, pause | ✓ | ✓ |
| Installer | `KeyJaya-Setup-v….exe` | `KeyJaya-Setup.pkg` (universal) |
| Code signing | unsigned | ad-hoc signed by default (optional fixed certificate), not notarized |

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

Contributions are welcome through issues and pull requests.

KeyJaya's original code is [MIT licensed](LICENSE). Book texts and third-party
dictionaries retain their own terms; see [licensing](docs/LICENSING.md). The macOS
version was contributed by Ambareesh, reusing KeyJaya's engine unchanged.
