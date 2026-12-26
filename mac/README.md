# KeyJaya for Mac

KeyJaya in the macOS menu bar. It uses the same conversion engine (`../shared/engine`) and
dictionaries (`../data`) as the Windows app, so conversions, abbreviations, verses and
italics follow the same rules on both systems.

## Install

1. Download **KeyJaya-Setup.pkg** from the
   [macOS release](https://github.com/matsya-dev/KeyJaya/releases/tag/mac-v1.9.11) (under **Assets**),
   or find the newest macOS release on the [Releases page](https://github.com/matsya-dev/KeyJaya/releases).
2. Open it. If macOS says it can't verify the file, follow the
   [macOS security warning](#macos-security-warning) steps once.
3. Click **Continue** and **Install**, and enter your Mac password when asked.
   KeyJaya is put in **Applications** and opens by itself.
4. The **Welcome to KeyJaya** window shows where the **की** menu bar icon is and takes you to
   **System Settings → Privacy & Security → Accessibility**. Turn **KeyJaya** on there. The
   window shows "✓ Allowed" as soon as it works.
5. Try it in Notes: type `Krishna`, then tap **Left Control**.

Requirements: macOS 13 Ventura or later, on Apple silicon or Intel. The installer
includes the engine and all dictionaries (about 200 MB installed); nothing else is needed.

**Permissions.** Accessibility is the only permission KeyJaya needs. The first time it
italicizes text in Microsoft Word, macOS asks whether KeyJaya may control Word; if you said no,
KeyJaya explains how to turn it on under **Automation**. KeyJaya never records or sends
what you type.

**Updating.** Download and open the newer `KeyJaya-Setup.pkg`. The installer quits the
running copy and replaces the app; your settings, keys, abbreviations and italics exceptions
stay. Because KeyJaya isn't notarized, macOS may see the new version as a different app: if
KeyJaya stops responding after an update, remove it from the Accessibility list with **–**,
then choose **की → Welcome & Setup…** and turn it on again.

**Uninstalling.** Quit KeyJaya from the की menu and drag **KeyJaya** from Applications to the
Trash. Your settings stay in `~/Library/Application Support/KeyJaya` and
`~/Library/Preferences/com.keyjaya.mac.plist`; delete those too to remove everything.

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

## Using it

| You do | You get |
|---|---|
| Type `Krishna`, tap **Left Control** | `Kṛṣṇa` (or `Kåñëa` in Balarama mode) |
| Tap Left Control again | next spelling: `raja` → `rājā` → `rāja` → `raja` |
| `SP` + Left Control | `Śrīla Prabhupāda` (all of KeyJaya's abbreviations) |
| `BG18.66` + Left Control | the verse (`T` = translation, `VT`, `VTR`, ranges like `BG2.13-14`) |
| `24` + Left Control | `twenty-four` |
| Select a passage, tap Left Control | every Sanskrit word converted, English left alone |
| Type `a`, press **`** (backtick) | `ā` (press again to cycle: `s` → `ṣ` → `ś` → `s`) |
| **Delete** right after a conversion | puts the original back |
| Select text, press **⌃[** / **⌃]** | Sanskrit Devanagari `कृष्ण` / Bengali `কৃষ্ণ` |
| Select text, press **⌃\\** | ITRANS `kRShNa` (or Hindi Devanagari, see the menu) |
| Select text, press **⌃.** / **⌃,** / **⌃/** | Unicode `kṛṣṇa` / Balarama `kåñëa` / plain `krsna`, from any of these (Balarama → Unicode works too) |
| Nothing selected, press one of those keys | converts what you copied and inserts it at the cursor |
| Type `teh ` or `dont ` | `the `, `don’t ` (autocorrect and contractions, like Windows) |

Tap Control **before** typing the space after the word: a trailing space means "nothing to convert".

### Settings (in the की menu)

- **Encoding:** Automatic (the default: Balarama in Balarama fonts such as Balaram or ScaTimes,
  Unicode everywhere else, from `font-encoding.tsv` like Windows), Unicode / IAST (`kṛṣṇa`),
  Balarama / Legacy (`kåñëa`) or Plain. Words, letters, abbreviations and verses follow it.
- **Customize Keys…:** click any of the eight boxes (word, letter and the six output keys) and press whatever you want:
  a modifier tapped by itself (Left/Right Control, Option, Command, Shift, or Fn), a single key
  such as `` ` `` or F5, or a shortcut such as ⌃Space or ⌥⌘K. Esc cancels; **Restore Defaults**
  goes back to Left Control (word), `` ` `` (letter) and ⌃. ⌃, ⌃/ ⌃\\ ⌃[ ⌃]. Plain letters, digits and Space are
  refused because you need them for typing. The current keys are shown in the की menu.

- **Auto-italicize conversions** (on by default): see below.
- **Autocorrect spelling** / **Automatic contractions** (on by default): fix a word when you
  type the space or punctuation after it. KeyJaya first checks the word is really there (so it
  never doubles up with Word's or macOS's own autocorrect) and skips terminals and code editors.
  Delete keeps its normal meaning afterwards.
- **ITRANS key gives:** ITRANS (`kRShNa`) or Hindi Devanagari.
- **Add converted words to the spelling dictionary** (on by default): teaches macOS each
  converted spelling (like "Learn Spelling"), so autocorrect stops turning *bhakti* into
  "Bhakti" and the red underlines go away. Words go to `~/Library/Spelling/LocalDictionary`.

### Automatic italics

KeyJaya's own BBT/BVT style engine (from the Windows version, unchanged) decides what is
italic, what stays roman and what is left alone. The Mac app only applies that styling.

| You do | You get |
|---|---|
| `bhakti` + word key | *bhakti* (same spelling, now italic); tap again for *bhaktī*; last tap restores `bhakti` exactly |
| `raja` + word key | *rājā*, then *rāja*, then `raja` |
| `guru`, `yoga`, `karma` + word key | italic (single words), then the original |
| `Krishna` + word key | Kṛṣṇa, roman (names never become italic) |
| `BG18.66` + word key | the verse, wholly italic; `BG18.66T` gives the translation with passage rules |
| Select a passage, tap the word key | terms such as *bhakti-yoga*, *Bhagavad-gītā*, *dvijas* italic; Kṛṣṇa, Vṛndāvana, Gaura-pūrṇimā and loanwords (guru, dharma, yoga, karma) roman |
| Backspace right after | the original text and formatting come back |

Italics never spill onto the next thing you type. The font itself never changes: TextEdit,
Notes and Pages switch to the same family's italic face, and Word sets italic on the existing
font. A font with no italic face (e.g. Chalkduster) simply stays upright. Install a Balarama
font to view Balarama-encoded text (`kåñëa`); it is styled the same way. Devanagari, Bengali script and ITRANS
output are never italicized. Personal exceptions (`roman`, `italic`, `name`) go in
`~/Library/Application Support/KeyJaya/config/italics-exceptions.tsv`, the same format as
Windows (`word<TAB>roman`); choose **Reload Engine** after editing.

How each editor is handled:

| Where | How |
|---|---|
| TextEdit (rich text), Notes, Pages, Mail, other native editors | reads the real formatting through Accessibility and changes only what differs |
| Microsoft Word for Mac | through AppleScript (asks once for Automation permission): if only the italics change, only the formatting changes; otherwise only the letters that change are rewritten. Bold, fonts, comments, footnotes and Track Changes are kept, and a change shows as a formatting revision or a small insertion/deletion. KeyJaya checks the text first and changes nothing if it isn't what it expects. An italics-only change undoes with one ⌘Z; a spelling change plus italics can take two or three. |
| Google Docs, Word for the web | Shift-arrow selection + ⌘I (these don't report formatting) |
| Obsidian, Typora, iA Writer, Bear, MacDown; `.md` files in VS Code/Cursor/Zed | `*italic*` Markdown markers |
| Terminals, code files, password/search fields, other web text boxes, InDesign | plain conversion, no formatting |

Turn **Auto-italicize conversions** off to get plain conversions everywhere.

## The की menu

- **Quick Guide**: the shortcuts above. **Welcome & Setup…**: the first-launch window.
- **Customize Keys…**, **Encoding**, **Auto-italicize conversions**, spelling dictionary,
  autocorrect, contractions, **ITRANS key gives**.
- **Edit Abbreviations…**: opens KeyJaya's abbreviation file. Save, then choose **Reload Engine**.
- **Pause KeyJaya** / **Start at Login** / **Quit**.

Not on the Mac yet: italics in InDesign and the Word shortcut-conflict check.

## If something's off

- **"KeyJaya-Setup.pkg Not Opened" / "can't be opened":** see the
  [macOS security warning](#macos-security-warning). Don't turn Gatekeeper off.
- **Nothing happens when you tap Left Control:** open the की menu. If it says
  "⚠︎ Needs Accessibility permission…", click it and follow the window. If KeyJaya is already
  switched on in the list (common right after an update), switch it off and on again; if that
  doesn't help, select it, click **–**, then turn it on again from the window. The menu should say "Engine: ready".
- **No की in the menu bar:** open KeyJaya from Applications. On a crowded menu bar, icons can
  hide behind the notch; quit a few menu bar apps or use a menu bar manager.
- **Word asks "KeyJaya wants to control Microsoft Word":** click OK; that is how italics are set
  there. You can change it later in System Settings → Privacy & Security → Automation.
- **Wrong word converted:** it works best on words you just typed. After clicking somewhere,
  it reads the word before the cursor with ⌥⇧← and copies it, then restores your clipboard.
- The log is at `~/Library/Logs/KeyJaya.log` (it never records what you type).

## Build from source

Developers need Apple's command line tools (`xcode-select --install`) and the
[.NET 8 SDK](https://dotnet.microsoft.com/download). People who use the installer need neither.

| Command (from the repository root) | What it does |
| --- | --- |
| `bash mac/package.sh` | Release build: both engines (osx-arm64, osx-x64), universal app, signature (see below), checks, then `mac/dist/KeyJaya-Setup.pkg` and `KeyJaya-Setup.pkg.sha256`. Does not install anything, quit KeyJaya or change your settings. |
| `bash mac/build.sh` | Developer build for this Mac's architecture; installs into Applications and restarts KeyJaya. |
| `bash mac/test.sh` | Engine tests (below). |

The version comes from the repository's `VERSION` file. Build output goes to `mac/build` and
`mac/dist`, which Git ignores.

**Releases.** `.github/workflows/macos.yml` builds the installer on GitHub's Macs, installs it
there (Apple silicon and Intel), checks it, and keeps it as a workflow artifact for pull
requests and manual runs (**Actions → macOS installer → Run workflow**). When a release is
published (for example `v1.9.12`, with the Windows installer attached as usual), the workflow
adds `KeyJaya-Setup.pkg` and its `.sha256` to that same release a few minutes later. It
requires the version in the tag to match `VERSION` and leaves other assets alone.
A manual run can also attach to an existing Windows or macOS release tag. To publish a
standalone macOS release, run **Actions → macOS installer → Run workflow** on `main`, leave
`release_tag` empty, and enable `publish_mac_release`. After Intel and Apple silicon checks
pass, the workflow publishes `mac-vVERSION` with the installer and checksum. It does not
replace the Windows or Linux releases or mark macOS as the repository's latest release.

### Signing certificate (optional, recommended for releases)

By default the app is **ad-hoc signed**: no certificate or secret is needed, but every build
looks like a new app to macOS, so people must allow Accessibility again after each update.
Signing every build with the **same certificate** fixes that. A free self-signed one is
enough; it doesn't need an Apple Developer account. It does not notarize the app, so the
first-install "Not Opened" warning stays the same.

1. Once, on any Mac: `bash mac/scripts/make-signing-cert.sh`. This makes a "KeyJaya Signing"
   certificate in `mac/build/signing/` (private, git-ignored) and adds it to that Mac's
   keychain. From then on `build.sh` and `package.sh` on that Mac sign with it (macOS may ask
   once whether codesign may use the key: click **Always Allow**).
2. For GitHub releases, add two repository secrets (**Settings → Secrets and variables →
   Actions**): `MACOS_SIGNING_P12` = the contents of `KeyJaya-Signing.p12.base64`, and
   `MACOS_SIGNING_PASSWORD` = the contents of `password.txt`. The workflow then signs with it;
   pull requests from forks (which can't see secrets) stay ad-hoc.

Keep using one certificate: a new one is a new identity, and users would allow Accessibility
one more time. Back the files up somewhere private. `KEYJAYA_SIGN_IDENTITY` overrides the
choice (a certificate name or hash, or `-` for ad-hoc).

### Tests

`./test.sh` runs KeyJaya's own Windows italics and style suites (ControlItalicTests,
BookStyleTests, NameExceptionTests, about 1,500 checks, unchanged) against the Mac engine
build, plus `tests/MacEngineTests.cs` for the Mac word/passage requests (135 checks).
Needs only the .NET SDK.



## How it works (for when you extend it)

```
 you type ──► app/main.swift (menu bar app)            engine/ (.NET helper)
              • watches keys (Left Ctrl tap, `, Delete) • KeyJaya's original Core.cs,
              • remembers your recent typing             IndexedStore.cs, IndicScripts.cs…
              • asks the engine ─── "tap  Krishna" ───►  • reads data/*.dat dictionaries
              • types the answer ◄── ["Kṛṣṇa", …] ────  • answers in JSON
```

- `app/main.swift`: everything Mac-specific (keyboard tap, typing text, clipboard, menu).
- `engine/EngineServer.cs`: a small wrapper that feeds requests to KeyJaya's `Core`.
  Requests: `tap <word> [mode]`, `letter <c> [mode]`, `convert <mode> <text>` (mode: `unicode`, `balaram`,
  `plain`, `devanagari`, `bengali`, `itrans`).
- The app ships one engine per architecture (`Resources/engine/arm64` and `engine/x64`);
  each slice of the universal app starts its own, so Rosetta is never needed.
- `engine/Compat.cs`: replaces one Windows-only JSON helper so the original files compile.
- `engine/VerseSpans.cs`: KeyJaya's `MergeVerseSpans`, copied verbatim (its file also drives
  Word for Windows, which isn't built here).
- Requests `word <word> <mode> <context> <surface>` and `passage <mode> <text> <surface>` return
  the spelling cycle / converted passage with KeyJaya's italic and roman spans.
- `scripts/common.sh`: the shared build steps (engine publish per architecture, universal
  Swift app, icon, bundle, signing, engine smoke test). Engine changes made for
  Windows reach the Mac on the next build.

- More requests: `script <mode> <text> <surface>` (the output keys, via `ConvertSource`),
  `correct <word + ending>` (autocorrect), `corrections`, `language` (ITRANS or Hindi) and
  `font <names>` (Encoding: Automatic). See the top of `engine/EngineServer.cs`.

## Credits and license

KeyJaya and its engine: © 2026 matsya-dev, MIT License. Book texts are courtesy of The
Bhaktivedanta Book Trust and keep their own terms; dictionaries keep theirs (see the
`licenses` folder inside the app, and [docs/LICENSING.md](../docs/LICENSING.md)).
