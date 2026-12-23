# KeyJaya for Mac

The macOS menu bar version of KeyJaya. It lives in the `mac/` folder of the KeyJaya repository
and uses the same conversion engine (`../src`) and dictionaries (`../data`) as the Windows app.

Following Matsya's advice, this version **reuses KeyJaya's original engine** (his C# code
and dictionaries, unchanged) and starts with the core feature: simple text replacement.

## What works in this first version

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

Tap Control **before** typing the space after the word: a trailing space means "nothing to convert".

### Settings (in the की menu)

- **Encoding:** Unicode / IAST (`kṛṣṇa`) or Balarama / Legacy (`kåñëa`). Words, letters,
  abbreviations, verses and selections all follow it.
- **Customize Keys…:** click the word-key or letter-key box and press whatever you want:
  a modifier tapped by itself (Left/Right Control, Option, Command, Shift, or Fn), a single key
  such as `` ` `` or F5, or a shortcut such as ⌃Space or ⌥⌘K. Esc cancels; **Restore Defaults**
  goes back to Left Control (word) and `` ` `` (letter). Plain letters, digits and Space are
  refused because you need them for typing. The current keys are shown in the की menu.

- **Auto-italicize conversions** (on by default): see below.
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
| Microsoft Word for Mac | replaces the text and sets italic on/off in one AppleScript, so the font is kept and nothing races Word (asks once for Automation permission) |
| Google Docs, Word for the web | Shift-arrow selection + ⌘I (these don't report formatting) |
| Obsidian, Typora, iA Writer, Bear, MacDown; `.md` files in VS Code/Cursor/Zed | `*italic*` Markdown markers |
| Terminals, code files, password/search fields, other web text boxes, InDesign | plain conversion, no formatting |

Turn **Auto-italicize conversions** off to get plain conversions everywhere.

### Tests

`./test.sh` runs KeyJaya's own Windows italics and style suites (ControlItalicTests,
BookStyleTests, NameExceptionTests, about 1,500 checks, unchanged) against the Mac engine
build, plus `tests/MacEngineTests.cs` for the Mac word/passage requests (121 checks).
Needs only the .NET SDK (see Install).

Not ported yet: the script shortcuts (Devanagari, Bengali, plain, ITRANS), automatic font
detection for the encoding, autocorrect, and italics in InDesign. The engine already supports
script conversion, so those are the natural next steps.

## Install (about 10 minutes, once)

Open **Terminal** (⌘Space, type Terminal) and run these one at a time.

1. **Apple's developer tools** (skip if you already have them):
   ```
   xcode-select --install
   ```
2. **.NET**, which runs KeyJaya's engine. With [Homebrew](https://brew.sh):
   ```
   brew install --cask dotnet-sdk
   ```
   Or download the **.NET SDK** installer for macOS from https://dotnet.microsoft.com/download.
   Open a new Terminal window afterwards.
3. **Build and install KeyJaya** from the `mac` folder of your KeyJaya checkout
   (GitHub Desktop puts clones in `~/Documents/GitHub` by default):
   ```
   cd ~/Documents/GitHub/KeyJaya/mac
   bash build.sh
   ```
   It builds the engine and app from this repository and puts KeyJaya in Applications.
4. When macOS asks, allow KeyJaya under **System Settings → Privacy & Security → Accessibility**.
   Look for **की** in the menu bar. The engine takes a few seconds to load.

Try it in Notes: type `Krishna`, tap Left Control.

## The की menu

- **Quick Guide**: the shortcuts above.
- **Edit Abbreviations…**: opens KeyJaya's abbreviation file. Save, then choose **Reload Engine**.
- **Pause KeyJaya** / **Start at Login** / **Quit**.

## If something's off

- **Word asks "KeyJaya wants to control Microsoft Word":** click OK; that is how italics are set
  there. You can change it later in System Settings → Privacy & Security → Automation.
- **Nothing happens:** check that की shows "Engine: ready" and that KeyJaya is ticked in
  Accessibility settings. After rebuilding, remove KeyJaya from that list (– button) and add it
  again, because macOS treats each build as a new app. If macOS also asks about
  **Input Monitoring**, allow KeyJaya there too.
- **Wrong word converted:** it works best on words you just typed. After clicking somewhere,
  it reads the word before the cursor with ⌥⇧← and copies it, then restores your clipboard.
- The log is at `~/Library/Logs/KeyJaya.log` (it never records what you type).
- `build.sh` errors: copy the last lines of Terminal output to Claude.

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
- `engine/Compat.cs`: replaces one Windows-only JSON helper so the original files compile.
- `engine/VerseSpans.cs`: KeyJaya's `MergeVerseSpans`, copied verbatim (its file also drives
  Word for Windows, which isn't built here).
- Requests `word <word> <mode> <context> <surface>` and `passage <mode> <text> <surface>` return
  the spelling cycle / converted passage with KeyJaya's italic and roman spans.
- `build.sh`: compiles the engine from `../src`, bundles `../data`, `../assets` and `../defaults`,
  and builds the Swift app. Engine changes made for Windows reach the Mac on the next build.

Adding a script shortcut, for example Ctrl+[ → Devanagari, means watching that key in `handleKeyDown`
and sending `convert devanagari <selected text>` to the engine. The engine part already works.

## Credits and license

KeyJaya and its engine: © 2026 matsya-dev, MIT License. Book texts are courtesy of The
Bhaktivedanta Book Trust and keep their own terms; dictionaries keep theirs (see the
`licenses` folder inside the app, and [docs/LICENSING.md](../docs/LICENSING.md)).
