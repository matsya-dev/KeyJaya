// KeyJaya for Mac — menu bar app.
//
// The Mac side only handles keyboard input and text replacement. Every spelling decision
// comes from KeyJaya's original C# engine (by Matsya Dāsa, github.com/matsya-dev/KeyJaya),
// which runs as a helper process (Resources/engine/<arch>/keyjaya-engine) and answers over a pipe.
//
// What it does (keys can be changed from the की menu):
//   • Word key (default: tap Left Control) → convert the word before the caret (Krishna → Kṛṣṇa),
//     tap again to cycle spellings; abbreviations (SP), verse references (BG18.66) and numbers (24)
//     work the same way. With text selected, converts the selection.
//   • Letter key (default: backtick `) → add/cycle a diacritic on the letter just typed (a → ā).
//   • Backspace right after a conversion restores the original text.
//   • Encoding: Unicode/IAST (kṛṣṇa), Balarama legacy fonts (kåñëa) or plain ASCII (krsna).
//   • Auto-italicize conversions (on by default): KeyJaya's BBT/BVT style rules decide which
//     terms become italic or stay roman; the Mac side only applies that styling in the editor.
//
// How it finds the word: it remembers what you just typed (in memory only). If it can't know
// (you clicked somewhere first), it selects the previous word with ⌥⇧← and copies it, then
// puts your clipboard back.

import Cocoa
import ApplicationServices
import ServiceManagement

/// Set from the repository's VERSION file when the app is built.
let appVersion = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "?"
/// The installer carries one self-contained engine per architecture; use the one that
/// matches the slice of this universal app that is running.
#if arch(arm64)
let engineFolder = "engine/arm64"
#else
let engineFolder = "engine/x64"
#endif
/// Tag stamped on every key event we post, so our own event tap ignores them.
let syntheticMarker: Int64 = 0x4B4A_4D41

// MARK: - Logging (never logs typed text)

enum Log {
    static let url: URL = {
        let dir = FileManager.default.homeDirectoryForCurrentUser.appendingPathComponent("Library/Logs")
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir.appendingPathComponent("KeyJaya.log")
    }()
    private static let queue = DispatchQueue(label: "keyjaya.log")

    static func write(_ message: String) {
        let line = "\(Date()) \(message)\n"
        queue.async {
            guard let data = line.data(using: .utf8) else { return }
            if let handle = try? FileHandle(forWritingTo: url) {
                _ = try? handle.seekToEnd()
                try? handle.write(contentsOf: data)
                try? handle.close()
            } else {
                try? data.write(to: url)
            }
        }
    }
}

func onMain<T>(_ work: () -> T) -> T {
    Thread.isMainThread ? work() : DispatchQueue.main.sync(execute: work)
}

// MARK: - Engine folder (~/Library/Application Support/KeyJaya)

enum EngineRoot {
    static let url = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/KeyJaya")
    static var triggersFile: URL { url.appendingPathComponent("config/short-triggers.yml") }

    /// The engine expects root/data, root/assets and root/config. Data and assets live
    /// read-only inside the app; config is the user's editable copy.
    static func prepare() -> URL? {
        let fm = FileManager.default
        guard let resources = Bundle.main.resourceURL else { return nil }
        let config = url.appendingPathComponent("config")
        do {
            try fm.createDirectory(at: config, withIntermediateDirectories: true)
            for name in ["data", "assets"] {
                let link = url.appendingPathComponent(name)
                try? fm.removeItem(at: link)
                try fm.createSymbolicLink(at: link, withDestinationURL: resources.appendingPathComponent(name))
            }
            let defaults = resources.appendingPathComponent("defaults")
            for name in try fm.contentsOfDirectory(atPath: defaults.path) where name != "README.md" {
                let target = config.appendingPathComponent(name)
                if !fm.fileExists(atPath: target.path) {
                    try fm.copyItem(at: defaults.appendingPathComponent(name), to: target)
                }
            }
            if !fm.fileExists(atPath: triggersFile.path) {
                try fm.copyItem(at: resources.appendingPathComponent("assets/short-trigger-defaults.yml"), to: triggersFile)
            }
            return url
        } catch {
            Log.write("engine folder setup failed: \(error)")
            return nil
        }
    }
}

// MARK: - Engine helper process

/// Talks to keyjaya-engine. All calls except start/restart must run on `queue`.
final class Engine {
    let queue: DispatchQueue
    private var process: Process?
    private var input: FileHandle?
    private var output: FileHandle?
    private var pending = Data()
    private(set) var ready = false
    var onStatus: ((String) -> Void)?

    init(queue: DispatchQueue) { self.queue = queue }

    func start() { queue.async { self.launch() } }
    func restart() { queue.async { self.stop(); self.launch() } }

    func stop() {
        ready = false
        try? input?.close()
        if let p = process, p.isRunning { p.terminate() }
        process = nil
        input = nil
        output = nil
    }

    private func report(_ status: String) {
        Log.write(status)
        onStatus?(status)
    }

    private func launch() {
        report("Engine: loading dictionaries…")
        guard let root = EngineRoot.prepare(), let resources = Bundle.main.resourceURL else {
            report("Engine: setup failed (see ~/Library/Logs/KeyJaya.log)")
            return
        }
        let p = Process()
        p.executableURL = resources.appendingPathComponent(engineFolder + "/keyjaya-engine")
        p.arguments = [root.path]
        let inPipe = Pipe(), outPipe = Pipe(), errPipe = Pipe()
        p.standardInput = inPipe
        p.standardOutput = outPipe
        p.standardError = errPipe
        errPipe.fileHandleForReading.readabilityHandler = { handle in
            let data = handle.availableData
            if data.isEmpty { handle.readabilityHandler = nil; return }
            if let text = String(data: data, encoding: .utf8) {
                Log.write("engine: " + text.trimmingCharacters(in: .whitespacesAndNewlines))
            }
        }
        p.terminationHandler = { [weak self] proc in
            Log.write("engine exited with status \(proc.terminationStatus)")
            self?.queue.async {
                guard let self = self, self.process === proc else { return }
                self.ready = false
                self.report("Engine: stopped — choose Reload Engine")
            }
        }
        do {
            try p.run()
        } catch {
            report("Engine: could not start")
            Log.write("engine launch error: \(error)")
            return
        }
        process = p
        input = inPipe.fileHandleForWriting
        output = outPipe.fileHandleForReading
        pending = Data()
        // The engine loads its dictionaries before answering, so this waits until it's ready.
        if exchange(["ping"]) as? [String] == ["pong"] {
            ready = true
            report("Engine: ready")
        } else {
            report("Engine: failed to load (see ~/Library/Logs/KeyJaya.log)")
        }
    }

    /// Returns the engine's answer, or [] if it has nothing (or isn't ready).
    func request(_ fields: [String]) -> [String] {
        guard ready else { return [] }
        return exchange(fields) as? [String] ?? []
    }

    /// For requests answered with a JSON object ("word", "passage").
    func requestObject(_ fields: [String]) -> [String: Any]? {
        guard ready else { return nil }
        return exchange(fields) as? [String: Any]
    }

    private func exchange(_ fields: [String]) -> Any? {
        guard let handle = input else { return nil }
        let line = fields.map(Engine.escape).joined(separator: "\t") + "\n"
        do { try handle.write(contentsOf: Data(line.utf8)) } catch { return nil }
        guard let reply = readLine(), let data = reply.data(using: .utf8) else { return nil }
        return try? JSONSerialization.jsonObject(with: data)
    }

    private func readLine() -> String? {
        while true {
            if let newline = pending.firstIndex(of: 0x0A) {
                let line = pending[pending.startIndex..<newline]
                pending = Data(pending[pending.index(after: newline)...])
                return String(data: line, encoding: .utf8)
            }
            // availableData returns as soon as any bytes arrive (read(upToCount:) waits for the full count).
            guard let handle = output, case let chunk = handle.availableData, !chunk.isEmpty else {
                return nil
            }
            pending.append(chunk)
        }
    }

    static func escape(_ text: String) -> String {
        var out = ""
        for scalar in text.unicodeScalars {
            switch scalar {
            case "\\": out += "\\\\"
            case "\n", "\r": out += "\\n"
            case "\t": out += "\\t"
            default: out.unicodeScalars.append(scalar)
            }
        }
        return out
    }
}

// MARK: - Posting keys

enum Keys {
    static let source = CGEventSource(stateID: .privateState)
    static let delete: CGKeyCode = 51, returnKey: CGKeyCode = 36, left: CGKeyCode = 123, right: CGKeyCode = 124
    static let c: CGKeyCode = 8, v: CGKeyCode = 9, i: CGKeyCode = 34

    private static func post(_ event: CGEvent) {
        event.setIntegerValueField(.eventSourceUserData, value: syntheticMarker)
        event.post(tap: .cghidEventTap)
    }

    static func press(_ code: CGKeyCode, flags: CGEventFlags = []) {
        guard let down = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: true),
              let up = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: false) else { return }
        down.flags = flags
        up.flags = flags
        post(down)
        post(up)
        usleep(4000)
    }

    /// Re-types a key the user pressed while KeyJaya was busy, as a fresh event of our own
    /// (a copy of the original would lose our marker and come back into the queue).
    static func replay(_ original: CGEvent) {
        guard original.type == .keyDown || original.type == .keyUp else { return }
        let code = CGKeyCode(truncatingIfNeeded: original.getIntegerValueField(.keyboardEventKeycode))
        guard let event = CGEvent(keyboardEventSource: source, virtualKey: code, keyDown: original.type == .keyDown) else { return }
        event.flags = original.flags
        var length = 0
        var characters = [UniChar](repeating: 0, count: 16)
        original.keyboardGetUnicodeString(maxStringLength: 16, actualStringLength: &length, unicodeString: &characters)
        if length > 0 { event.keyboardSetUnicodeString(stringLength: length, unicodeString: characters) }
        post(event)
    }

    static func backspace(_ count: Int) {
        guard count > 0 else { return }
        for _ in 0..<count { press(delete) }
    }

    /// Types text as Unicode, in small chunks; newlines become Return.
    static func type(_ text: String) {
        var chunk: [UniChar] = []
        func flush() {
            guard !chunk.isEmpty,
                  let down = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: true),
                  let up = CGEvent(keyboardEventSource: source, virtualKey: 0, keyDown: false) else {
                chunk.removeAll()
                return
            }
            down.flags = []
            up.flags = []
            chunk.withUnsafeBufferPointer { buffer in
                down.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress)
                up.keyboardSetUnicodeString(stringLength: buffer.count, unicodeString: buffer.baseAddress)
            }
            post(down)
            post(up)
            usleep(4000)
            chunk.removeAll()
        }
        for character in text {
            if character == "\n" || character == "\r\n" || character == "\r" {
                flush()
                press(returnKey)
                continue
            }
            let units = Array(String(character).utf16)
            if chunk.count + units.count > 16 { flush() }
            chunk.append(contentsOf: units)
        }
        flush()
    }
}

// MARK: - Clipboard (only used when the typed history isn't enough)

enum Clipboard {
    static let transient = NSPasteboard.PasteboardType("org.nspasteboard.TransientType")
    static let concealed = NSPasteboard.PasteboardType("org.nspasteboard.ConcealedType")

    static var changeCount: Int { onMain { NSPasteboard.general.changeCount } }

    static func snapshot() -> [NSPasteboardItem] {
        onMain {
            (NSPasteboard.general.pasteboardItems ?? []).map { item in
                let copy = NSPasteboardItem()
                for type in item.types {
                    if let data = item.data(forType: type) { copy.setData(data, forType: type) }
                }
                return copy
            }
        }
    }

    static func restore(_ items: [NSPasteboardItem]) {
        onMain {
            let board = NSPasteboard.general
            board.clearContents()
            if !items.isEmpty { board.writeObjects(items) }
        }
    }

    static func set(_ text: String) {
        onMain {
            let board = NSPasteboard.general
            board.clearContents()
            let item = NSPasteboardItem()
            item.setString(text, forType: .string)
            item.setData(Data(), forType: transient)   // ask clipboard managers to skip it
            item.setData(Data(), forType: concealed)
            board.writeObjects([item])
        }
    }

    /// Presses ⌘C and waits for the clipboard to change. nil means nothing was copied.
    static func copySelection(timeout: TimeInterval = 0.35) -> String? {
        let before = changeCount
        Keys.press(Keys.c, flags: .maskCommand)
        let deadline = Date().addingTimeInterval(timeout)
        while Date() < deadline {
            usleep(15000)
            if changeCount != before {
                usleep(10000)
                return onMain { NSPasteboard.general.string(forType: .string) } ?? ""
            }
        }
        return nil
    }
}

// MARK: - Accessibility helpers

enum AX {
    /// Length of the current text selection in the focused field, or nil if the app doesn't say.
    static func selectionLength() -> Int? {
        let system = AXUIElementCreateSystemWide()
        var focused: CFTypeRef?
        guard AXUIElementCopyAttributeValue(system, kAXFocusedUIElementAttribute as CFString, &focused) == .success,
              let focusedRef = focused, CFGetTypeID(focusedRef) == AXUIElementGetTypeID() else { return nil }
        let element = focusedRef as! AXUIElement
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXSelectedTextRangeAttribute as CFString, &value) == .success,
              let rangeRef = value, CFGetTypeID(rangeRef) == AXValueGetTypeID() else { return nil }
        var range = CFRange()
        guard AXValueGetValue(rangeRef as! AXValue, .cfRange, &range) else { return nil }
        return range.length
    }
}

// MARK: - Automatic italics: where and how to apply KeyJaya's styling

/// One run of the engine's styling, in UTF-16 offsets of a choice's text.
struct StyleSpan {
    let start: Int
    let length: Int
    let italic: Bool      // false: explicitly roman (e.g. a name or a loanword in a passage)
    let force: Bool       // false: leave bold text alone (KeyJaya's passage rule)

    static func parse(_ value: Any?) -> [StyleSpan] {
        guard let rows = value as? [[Int]] else { return [] }
        return rows.compactMap { row in
            row.count >= 4 ? StyleSpan(start: row[0], length: row[1], italic: row[2] == 1, force: row[3] == 1) : nil
        }
    }
}

/// What kind of text the caret is in.
enum Surface: String {
    case plain       // no formatting: plain fields, terminals, code, passwords, unknown browser fields
    case markdown    // *italic* markers
    case rich        // real italics
}

enum Editors {
    static let word = "com.microsoft.Word"
    static let browsers: Set<String> = [
        "com.google.Chrome", "com.apple.Safari", "org.mozilla.firefox", "company.thebrowser.Browser",
        "com.microsoft.edgemac", "com.brave.Browser", "app.zen-browser.zen", "com.operasoftware.Opera",
        "com.vivaldi.Vivaldi", "org.chromium.Chromium"]
    static let markdownApps: Set<String> = [
        "md.obsidian", "abnerworks.Typora", "pro.writer.mac", "com.uranusjr.macdown", "net.shinyfrog.bear",
        "com.zettlr.app", "com.github.marktext"]
    static let codeEditors: Set<String> = [
        "com.microsoft.VSCode", "com.todesktop.230313mzl4w4u92", "dev.zed.Zed", "com.sublimetext.4",
        "com.exafunction.windsurf", "com.panic.Nova", "com.barebones.bbedit", "com.coteditor.CotEditor"]
    static let plainApps: Set<String> = [
        "com.apple.Terminal", "com.googlecode.iterm2", "dev.warp.Warp-Stable", "com.mitchellh.ghostty",
        "net.kovidgoyal.kitty", "io.alacritty", "com.apple.dt.Xcode",
        "com.adobe.InDesign"]   // InDesign: italic is a font style there, not ⌘I; left plain for now

    static func frontmost() -> String {
        onMain { NSWorkspace.shared.frontmostApplication?.bundleIdentifier ?? "" }
    }

    /// Where automatic formatting is safe. Anything uncertain is plain: a plain conversion
    /// never damages the document.
    static func surface(bundle: String) -> Surface {
        if plainApps.contains(bundle) { return .plain }
        if let element = AXText.focusedElement() {
            let role = AXText.string(element, kAXRoleAttribute as String) ?? ""
            let subrole = AXText.string(element, kAXSubroleAttribute as String) ?? ""
            if subrole == "AXSecureTextField" || subrole == "AXSearchField" || role == "AXTextField" || role == "AXComboBox" {
                return .plain
            }
        }
        if markdownApps.contains(bundle) { return .markdown }
        let title = AXText.frontWindowTitle().lowercased()
        if codeEditors.contains(bundle) {
            return title.contains(".md") || title.contains(".markdown") ? .markdown : .plain
        }
        if browsers.contains(bundle) {
            // Only document editors take formatting; ordinary web text boxes stay plain.
            return title.contains("google docs") || title.contains("microsoft word") || title.contains(".docx") || title.hasSuffix(" - word") ? .rich : .plain
        }
        return .rich
    }
}

enum AXText {
    static func focusedElement() -> AXUIElement? {
        let system = AXUIElementCreateSystemWide()
        var focused: CFTypeRef?
        guard AXUIElementCopyAttributeValue(system, kAXFocusedUIElementAttribute as CFString, &focused) == .success,
              let ref = focused, CFGetTypeID(ref) == AXUIElementGetTypeID() else { return nil }
        return (ref as! AXUIElement)
    }

    static func string(_ element: AXUIElement, _ attribute: String) -> String? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, attribute as CFString, &value) == .success else { return nil }
        return value as? String
    }

    static func frontWindowTitle() -> String {
        guard let pid = onMain({ NSWorkspace.shared.frontmostApplication?.processIdentifier }) else { return "" }
        let app = AXUIElementCreateApplication(pid)
        var window: CFTypeRef?
        guard AXUIElementCopyAttributeValue(app, kAXFocusedWindowAttribute as CFString, &window) == .success,
              let ref = window, CFGetTypeID(ref) == AXUIElementGetTypeID() else { return "" }
        return string(ref as! AXUIElement, kAXTitleAttribute as String) ?? ""
    }

    static func selectedRange(_ element: AXUIElement) -> CFRange? {
        var value: CFTypeRef?
        guard AXUIElementCopyAttributeValue(element, kAXSelectedTextRangeAttribute as CFString, &value) == .success,
              let ref = value, CFGetTypeID(ref) == AXValueGetTypeID() else { return nil }
        var range = CFRange()
        guard AXValueGetValue(ref as! AXValue, .cfRange, &range) else { return nil }
        return range
    }

    @discardableResult
    static func setSelectedRange(_ element: AXUIElement, _ range: CFRange) -> Bool {
        var value = range
        guard let ref = AXValueCreate(.cfRange, &value) else { return false }
        return AXUIElementSetAttributeValue(element, kAXSelectedTextRangeAttribute as CFString, ref) == .success
    }

    static func rangeSettable(_ element: AXUIElement) -> Bool {
        var settable: DarwinBoolean = false
        return AXUIElementIsAttributeSettable(element, kAXSelectedTextRangeAttribute as CFString, &settable) == .success && settable.boolValue
    }

    struct Face {
        let italic: Bool
        let bold: Bool
    }

    /// The text in `range` (UTF-16 units), or nil when the app doesn't say.
    static func text(_ element: AXUIElement, _ range: CFRange) -> String? {
        guard range.location >= 0, range.length > 0 else { return nil }
        var value = range
        guard let parameter = AXValueCreate(.cfRange, &value) else { return nil }
        var result: CFTypeRef?
        guard AXUIElementCopyParameterizedAttributeValue(element, kAXStringForRangeParameterizedAttribute as CFString,
                                                         parameter, &result) == .success else { return nil }
        return result as? String
    }

    /// Font names (family, display and PostScript names) at `range`, for Encoding: Automatic.
    static func fontNames(_ element: AXUIElement, _ range: CFRange) -> [String] {
        guard range.location >= 0, range.length > 0 else { return [] }
        var value = range
        guard let parameter = AXValueCreate(.cfRange, &value) else { return [] }
        var result: CFTypeRef?
        let status = AXUIElementCopyParameterizedAttributeValue(element, "AXAttributedStringForRange" as CFString, parameter, &result)
        if status == .success, let attributed = result as? NSAttributedString, attributed.length > 0,
           let font = attributed.attribute(NSAttributedString.Key("AXFontText"), at: 0, effectiveRange: nil) as? [String: Any] {
            let names = ["AXFontFamily", "AXVisibleName", "AXFontName"].compactMap { font[$0] as? String }
            if !names.isEmpty { return names }
        }
        // Many Cocoa text views (TextEdit) answer with RTF instead: read the font from that.
        var rtf: CFTypeRef?
        let rtfStatus = AXUIElementCopyParameterizedAttributeValue(element, "AXRTFForRange" as CFString, parameter, &rtf)
        if rtfStatus == .success, let data = rtf as? Data,
           let attributed = NSAttributedString(rtf: data, documentAttributes: nil), attributed.length > 0,
           let font = attributed.attribute(.font, at: 0, effectiveRange: nil) as? NSFont {
            return [font.familyName, font.displayName, font.fontName].compactMap { $0 }
        }
        Log.write("font lookup: attributed \(status.rawValue), rtf \(rtfStatus.rawValue)")
        return []
    }

    /// Italic/bold of each UTF-16 unit in `range`, read from the app's own attributed text.
    /// nil when the app doesn't report fonts.
    static func faces(_ element: AXUIElement, _ range: CFRange) -> [Face]? {
        if range.length == 0 { return [] }
        guard range.location >= 0, range.length > 0 else { return nil }
        var value = range
        guard let parameter = AXValueCreate(.cfRange, &value) else { return nil }
        var result: CFTypeRef?
        guard AXUIElementCopyParameterizedAttributeValue(element, "AXAttributedStringForRange" as CFString, parameter, &result) == .success,
              let attributed = result as? NSAttributedString, attributed.length == range.length else { return nil }
        var faces = [Face](repeating: Face(italic: false, bold: false), count: attributed.length)
        var sawFont = false
        attributed.enumerateAttribute(NSAttributedString.Key("AXFontText"), in: NSRange(location: 0, length: attributed.length)) { font, subrange, _ in
            guard let font = font as? [String: Any] else { return }
            sawFont = true
            let name = ["AXFontName", "AXVisibleName", "AXFontFamily"].compactMap { font[$0] as? String }.joined(separator: " ").lowercased()
            let face = Face(italic: name.contains("italic") || name.contains("oblique"),
                            bold: name.contains("bold") || name.contains("black") || name.contains("heavy"))
            for unit in subrange.location..<(subrange.location + subrange.length) where unit < faces.count {
                faces[unit] = face
            }
        }
        return sawFont ? faces : nil
    }
}

/// Microsoft Word for Mac: italics are set on/off explicitly (never toggled) through AppleScript.
/// The first use asks for Automation permission ("KeyJaya wants to control Microsoft Word").
enum WordScript {
    @discardableResult
    static func run(_ source: String) -> NSAppleEventDescriptor? {
        if case .success(let result) = execute(source) { return result }
        return nil
    }

    /// Runs a script; on failure gives the AppleScript error number (0 when unknown).
    static func execute(_ source: String) -> Swift.Result<NSAppleEventDescriptor, ScriptError> {
        onMain { () -> Swift.Result<NSAppleEventDescriptor, ScriptError> in
            var error: NSDictionary?
            let result = NSAppleScript(source: source)?.executeAndReturnError(&error)
            if let error = error {
                let code = error[NSAppleScript.errorNumber] as? Int ?? 0
                // Which line failed and Apple's message, never the script's text.
                var line = 0
                if let range = (error[NSAppleScript.errorRange] as? NSValue)?.rangeValue,
                   range.location <= (source as NSString).length {
                    line = (source as NSString).substring(to: range.location).components(separatedBy: "\n").count
                }
                let message = " (line \(line) of \(source.components(separatedBy: "\n").count))"
                Log.write("Word script failed: \(code)\(message)")
                if code == -1743 { Permissions.explainWordAutomation() }
                return .failure(ScriptError(code: code))
            }
            if let result = result { return .success(result) }
            return .failure(ScriptError(code: 0))
        }
    }

    struct ScriptError: Error { let code: Int }

    static func setItalic(_ on: Bool) -> Bool {
        run("tell application id \"com.microsoft.Word\" to set italic of font object of selection to \(on)") != nil
    }

    /// Word's caret position once it has caught up with our keystrokes (Apple events can
    /// overtake queued typing, so wait until the position stops changing).
    static func settledEnd() -> Int? {
        var previous: Int?
        for _ in 0..<15 {
            usleep(40000)
            guard let now = run("tell application id \"com.microsoft.Word\" to get selection end of selection")?.int32Value else {
                return nil
            }
            if previous == Int(now) { return Int(now) }
            previous = Int(now)
        }
        return previous
    }

    /// Italic state of document characters [start, end); nil when mixed or unknown.
    static func italic(start: Int, end: Int) -> Bool? {
        guard start >= 0, end > start else { return nil }
        return value(run("tell application id \"com.microsoft.Word\" to get italic of font object of (create range active document start \(start) end \(end))"))
    }

    static func quoted(_ text: String) -> String {
        var out = "\""
        for scalar in text.unicodeScalars {
            switch scalar {
            case "\\": out += "\\\\"
            case "\"": out += "\\\""
            case "\n", "\r": out += "\\r"            // Word paragraphs are returns
            case "\t": out += "\\t"
            default:
                if scalar.value < 0x20 {            // footnote/comment marks, line breaks, cells
                    out += "\" & my kjChar(\(scalar.value)) & \""
                } else {
                    out.unicodeScalars.append(scalar)
                }
            }
        }
        return out + "\""
    }

    enum Outcome {
        case done
        /// Word refused before running anything (no Automation permission, Word not running):
        /// nothing changed, so the keyboard method may be used instead.
        case unavailable
        /// The document didn't hold the expected text, or the script failed part-way.
        /// Never retried by typing: that could duplicate or half-apply the edit.
        case failed
    }

    /// One text change, in UTF-16 units relative to the start of the old text.
    struct Edit: Equatable { let start: Int; let end: Int; let text: [UInt16] }

    /// The smallest edits that turn `old` into `new`. Unchanged characters (and anything
    /// anchored to them: comments, footnote marks, tracked revisions, formatting) are left
    /// alone. Words are compared one by one when the spacing is the same, so a passage
    /// becomes one small edit per changed word instead of one big replacement.
    static func edits(from old: [UInt16], to new: [UInt16]) -> [Edit] {
        if old == new { return [] }
        func isSpace(_ u: UInt16) -> Bool { u == 32 || u == 9 || u == 10 || u == 13 || u == 11 }
        func pieces(_ units: [UInt16]) -> [(start: Int, end: Int, space: Bool)] {
            var out: [(start: Int, end: Int, space: Bool)] = []
            var at = 0
            while at < units.count {
                let space = isSpace(units[at])
                var stop = at + 1
                while stop < units.count, isSpace(units[stop]) == space { stop += 1 }
                out.append((at, stop, space))
                at = stop
            }
            return out
        }
        func trimmed(_ a: ArraySlice<UInt16>, _ b: ArraySlice<UInt16>, offset: Int) -> Edit? {
            let a = Array(a), b = Array(b)
            if a == b { return nil }
            var head = 0
            while head < a.count, head < b.count, a[head] == b[head] { head += 1 }
            var tail = 0
            while tail < a.count - head, tail < b.count - head, a[a.count - 1 - tail] == b[b.count - 1 - tail] { tail += 1 }
            // Never split a surrogate pair.
            if head > 0, head < a.count, UTF16.isTrailSurrogate(a[head]) { head -= 1 }
            if tail > 0, a.count - tail > 0, UTF16.isTrailSurrogate(a[a.count - tail]) { tail += 1 }
            return Edit(start: offset + head, end: offset + a.count - tail, text: Array(b[head..<(b.count - tail)]))
        }
        let p = pieces(old), q = pieces(new)
        if p.count == q.count, zip(p, q).allSatisfy({ $0.space == $1.space }),
           zip(p, q).allSatisfy({ !$0.space || old[$0.start..<$0.end] == new[$1.start..<$1.end] }) {
            return zip(p, q).compactMap { a, b in
                a.space ? nil : trimmed(old[a.start..<a.end], new[b.start..<b.end], offset: a.start)
            }
        }
        return trimmed(old[...], new[...], offset: 0).map { [$0] } ?? []
    }

    /// Word keeps tracked deletions (struck-through text) in the document: they count in
    /// character positions but not in `content`. These describe where they sit.
    struct Layout {
        let start: Int                  // position of the first character of `old`
        let end: Int                    // position just after the last
        let positions: [Int]            // document position of each UTF-16 unit of `old`
    }

    /// Tracked deletions in [from, to) as (start, end) pairs, sorted.
    private static func deletions(_ list: NSAppleEventDescriptor?) -> [(Int, Int)] {
        guard let list = list, list.numberOfItems > 0 else { return [] }
        var out: [(Int, Int)] = []
        for i in 1...list.numberOfItems {
            guard let pair = list.atIndex(i), pair.numberOfItems == 2,
                  let a = pair.atIndex(1)?.int32Value, let b = pair.atIndex(2)?.int32Value, b > a else { continue }
            out.append((Int(a), Int(b)))
        }
        return out.sorted { $0.0 < $1.0 }
    }

    /// Finds `old` in the document: the `caretUnits` visible units before the caret, or with
    /// nil the selection. Visible units skip tracked deletions.
    static func layout(old: String, caretUnits: Int?) -> Swift.Result<Layout, ScriptError> {
        let count = old.utf16.count
        let header = ["tell application id \"com.microsoft.Word\"", "set d to active document"]
        var lines = header
        if caretUnits != nil {
            lines += ["set e to selection end of selection", "set s to e"]
        } else {
            lines += ["set s to selection start of selection", "set e to selection end of selection"]
        }
        lines += ["set a to s - \(count + 2000)", "if a < 0 then set a to 0",
                  "set out to {}",
                  // Word errors (-1728) instead of answering {} when there are no revisions.
                  "set revs to {}",
                  "try",
                  "set revs to revisions of d",
                  "end try",
                  "repeat with i from 1 to (count of revs)",
                  "set rv to item i of revs",
                  "if revision type of rv is revision delete then",
                  "set t to text object of rv",
                  "set p to start of content of t",
                  "set q to end of content of t",
                  "if q > a and p < e then set end of out to {p, q}",
                  "end if", "end repeat",
                  "return {s, e, out}", "end tell"]
        let result = execute(lines.joined(separator: "\n"))
        guard case .success(let list) = result else {
            if case .failure(let error) = result { return .failure(error) }
            return .failure(ScriptError(code: 0))
        }
        guard list.numberOfItems == 3, let s0 = list.atIndex(1)?.int32Value,
              let e0 = list.atIndex(2)?.int32Value else { return .failure(ScriptError(code: 9002)) }
        let dels = deletions(list.atIndex(3))
        func deleted(_ p: Int) -> (Int, Int)? { dels.first { $0.0 <= p && p < $0.1 } }
        var start = Int(s0)
        let end = Int(e0)
        if caretUnits != nil {
            // Walk back from the caret over `count` visible units.
            var p = end, seen = 0
            while seen < count, p > 0 {
                p -= 1
                if let del = deleted(p) { p = del.0; continue }
                seen += 1
            }
            guard seen == count else { return .failure(ScriptError(code: 9001)) }
            start = p
        }
        var positions: [Int] = []
        var p = start
        while positions.count < count, p < end {
            if let del = deleted(p) { p = del.1; continue }
            positions.append(p)
            p += 1
        }
        guard positions.count == count else { return .failure(ScriptError(code: 9001)) }
        return .success(Layout(start: start, end: end, positions: positions))
    }

    /// Changes `old` (the `oldLength` units before the caret, or with nil the current
    /// selection) into `text`, without keystrokes:
    /// 1. checks that the document really holds `old` there (otherwise changes nothing);
    /// 2. sets italics on the characters that stay, only where `target` asks and they differ;
    /// 3. rewrites only the characters whose spelling changes (none if only italics change),
    ///    then sets the italics of what was inserted;
    /// 4. leaves the caret after the text with typing style `base` (nil: unchanged), so nothing
    ///    leaks onward.
    /// Works with Track Changes on: deleted text stays in Word's positions, so positions come
    /// from Word's own list of deletions rather than from counting characters.
    static func replace(old: String, oldLength: Int?, with text: String, target: [Bool?], base: Bool?) -> Outcome {
        let oldUnits = Array(old.utf16), newUnits = Array(text.utf16)
        let changes = edits(from: oldUnits, to: newUnits)
        // A footnote, comment or field mark inside a changed stretch would be rewritten as
        // plain text, losing it: leave such text alone.
        if changes.contains(where: { edit in oldUnits[edit.start..<edit.end].contains { $0 < 0x20 && $0 != 9 } }) {
            Log.write("Word: change would touch a footnote/comment mark; left unchanged")
            return .failed
        }
        let layout: Layout
        switch self.layout(old: old, caretUnits: oldLength) {
        case .success(let found): layout = found
        case .failure(let error): return outcome(error)
        }
        let pos = layout.positions
        func position(at k: Int) -> Int {       // position of old unit k (k == count: just after)
            k < pos.count ? pos[k] : (pos.last.map { $0 + 1 } ?? layout.start)
        }
        // Helpers outside the tell block, where Word's terminology can't clash with
        // AppleScript's own (e.g. "punctuation"): kjChar builds control characters for
        // quoted(); kjSame compares text exactly (case, accents, spacing all count).
        var lines = ["on kjChar(n)", "return character id n", "end kjChar",
                     "on kjSame(a, b)", "considering case, diacriticals, hyphens, punctuation and white space",
                     "return a is b", "end considering", "end kjSame",
                     "tell application id \"com.microsoft.Word\"", "set d to active document"]
        if oldLength != nil {
            lines.append("if selection end of selection is not \(layout.end) then error \"KeyJaya: caret moved\" number 9001")
        }
        lines.append("if not my kjSame(content of (create range d start \(layout.start) end \(layout.end)), \(quoted(old))) then error \"KeyJaya: text changed\" number 9001")
        lines.append("set fe to (end of content of (text object of d)) - \(layout.end)")

        // Italics on characters that stay: map new units outside the edits to old units.
        var keep: [(old: Int, want: Bool)] = []
        var newAt = 0, oldAt = 0
        for edit in changes {
            while oldAt < edit.start {
                if newAt < target.count, let want = target[newAt] { keep.append((oldAt, want)) }
                newAt += 1; oldAt += 1
            }
            newAt += edit.text.count
            oldAt = edit.end
        }
        while oldAt < oldUnits.count {
            if newAt < target.count, let want = target[newAt] { keep.append((oldAt, want)) }
            newAt += 1; oldAt += 1
        }
        var i = 0
        while i < keep.count {               // runs of adjacent positions with the same wish
            var j = i + 1
            while j < keep.count, keep[j].want == keep[i].want,
                  pos[keep[j].old] == pos[keep[j - 1].old] + 1 { j += 1 }
            let a = pos[keep[i].old], b = pos[keep[j - 1].old] + 1, want = keep[i].want
            lines.append("set r to create range d start \(a) end \(b)")
            lines.append("if italic of font object of r is not \(want) then set italic of font object of r to \(want)")
            i = j
        }

        // Spelling edits, back to front so earlier positions stay valid.
        var shift = 0                        // new-text offset of each edit's insertion
        var insertAt: [Int] = []
        for edit in changes {
            insertAt.append(edit.start + shift)
            shift += edit.text.count - (edit.end - edit.start)
        }
        for (index, edit) in changes.enumerated().reversed() {
            let a = position(at: edit.start)
            let b = edit.end > edit.start ? pos[edit.end - 1] + 1 : a
            let inserted = String(decoding: edit.text, as: UTF16.self)
            lines.append("set content of (create range d start \(a) end \(b)) to \(quoted(inserted))")
            guard !edit.text.isEmpty else { continue }
            // Word may put the new text before or after the struck-through old text: find it.
            let n = edit.text.count
            lines.append("set q to \(a)")
            lines.append("set lim to end of content of (text object of d)")
            lines.append("repeat \(b - a + 2) times")
            lines.append("if q + \(n) > lim then exit repeat")
            lines.append("if my kjSame(content of (create range d start q end (q + \(n))), \(quoted(inserted))) then exit repeat")
            lines.append("set q to q + 1")
            lines.append("end repeat")
            lines.append("if q + \(n) > lim then error \"KeyJaya: inserted text not found\" number 9003")
            lines.append("if not my kjSame(content of (create range d start q end (q + \(n))), \(quoted(inserted))) then error \"KeyJaya: inserted text not found\" number 9003")
            var k = 0
            while k < n {
                let unit = insertAt[index] + k
                guard unit < target.count, let want = target[unit] else { k += 1; continue }
                var stop = k + 1
                while stop < n, insertAt[index] + stop < target.count, target[insertAt[index] + stop] == want { stop += 1 }
                lines.append("set r to create range d start (q + \(k)) end (q + \(stop))")
                lines.append("if italic of font object of r is not \(want) then set italic of font object of r to \(want)")
                k = stop
            }
        }

        // Caret after the text: the distance to the end of the document hasn't changed.
        // A selection can end after the document's final paragraph mark, where Word can't
        // place a caret: stop just before it.
        lines.append("set lim to end of content of (text object of d)")
        lines.append("set c to lim - fe")
        lines.append("if c > lim - 1 then set c to lim - 1")
        lines.append("if c < 0 then set c to 0")
        lines.append("select (create range d start c end c)")
        if let base = base {
            lines.append("if italic of font object of selection is not \(base) then set italic of font object of selection to \(base)")
        }
        lines.append("end tell")
        switch execute(lines.joined(separator: "\n")) {
        case .success: return .done
        case .failure(let error): return outcome(error)
        }
    }

    /// -1743: not allowed to control Word; -600/-609: Word not running. Nothing ran then.
    private static func outcome(_ error: ScriptError) -> Outcome {
        [-1743, -600, -609].contains(error.code) ? .unavailable : .failed
    }

    /// Length of Word's selection in UTF-16 units (0 at a caret); nil if Word didn't answer.
    static func selectionLength() -> Int? {
        guard let value = run("tell application id \"com.microsoft.Word\" to get (selection end of selection) - (selection start of selection)") else {
            return nil
        }
        return Int(value.int32Value)
    }

    /// The selection's start, end and visible text as Word stores it (paragraphs as returns,
    /// footnote/comment marks as control characters; tracked deletions left out).
    static func selection() -> (start: Int, end: Int, text: String)? {
        guard let list = run("tell application id \"com.microsoft.Word\" to get {selection start of selection, selection end of selection, content of selection}"),
              list.numberOfItems == 3,
              let start = list.atIndex(1)?.int32Value, let end = list.atIndex(2)?.int32Value,
              var text = list.atIndex(3)?.stringValue,
              end > start, !text.isEmpty else { return nil }
        var stop = Int(end)
        // Selecting a whole line takes its paragraph mark too; leave the mark out, so the caret
        // ends on the same line.
        if text.count > 1, text.hasSuffix("\r") {
            run("tell application id \"com.microsoft.Word\" to set selection end of selection to \(stop - 1)")
            text.removeLast()
            stop -= 1
        }
        return (Int(start), stop, text)
    }

    /// Sets italic on/off for each (start, end, italic) range in one script.
    @discardableResult
    static func setItalic(ranges: [(start: Int, end: Int, italic: Bool)]) -> Bool {
        guard !ranges.isEmpty else { return true }
        var lines = ["tell application id \"com.microsoft.Word\"", "set d to active document"]
        for range in ranges where range.end > range.start {
            lines.append("set italic of font object of (create range d start \(range.start) end \(range.end)) to \(range.italic)")
        }
        lines.append("end tell")
        return run(lines.joined(separator: "\n")) != nil
    }

    /// The selection's italic state (at a caret: the typing style); nil when mixed or unknown.
    static func italic() -> Bool? {
        value(run("tell application id \"com.microsoft.Word\" to get italic of font object of selection"))
    }

    private static func value(_ result: NSAppleEventDescriptor?) -> Bool? {
        guard let result = result else { return nil }
        switch result.descriptorType {
        case DescType(typeTrue): return true
        case DescType(typeFalse): return false
        case DescType(typeBoolean): return result.booleanValue
        default:
            let number = result.int32Value
            return number == 1 ? true : number == 0 ? false : nil
        }
    }
}

enum Caret {
    static func left(_ count: Int, select: Bool = false) {
        guard count > 0 else { return }
        for _ in 0..<count { Keys.press(Keys.left, flags: select ? .maskShift : []) }
    }

    static func right(_ count: Int) {
        guard count > 0 else { return }
        for _ in 0..<count { Keys.press(Keys.right) }
    }
}

/// Applies italic/roman to text that sits right before the caret.
///   accessibility: reads the editor's real formatting and changes only what differs (TextEdit,
///                  Notes, Pages, Mail and other native editors);
///   word:          Shift-arrow selection + AppleScript that sets italic on/off explicitly;
///   keyboard:      Shift-arrow selection + ⌘I, trusting KeyJaya's own model (Google Docs and
///                  Word for the web, which don't report formatting).
final class Styler {
    enum Method {
        case accessibility(AXUIElement)
        case word
        case keyboard
    }

    let method: Method

    init(method: Method) {
        self.method = method
    }

    var usesKeyboard: Bool {
        if case .keyboard = method { return true }
        return false
    }

    static func detect(bundle: String) -> Styler {
        if bundle == Editors.word { return Styler(method: .word) }
        if !Editors.browsers.contains(bundle), let element = AXText.focusedElement(),
           AXText.rangeSettable(element), let caret = AXText.selectedRange(element), caret.location > 0,
           AXText.faces(element, CFRange(location: caret.location - 1, length: 1)) != nil {
            return Styler(method: .accessibility(element))
        }
        return Styler(method: .keyboard)
    }

    /// Italic state of the text just before the last `units` UTF-16 units before the caret
    /// (the surrounding style a conversion continues from); false when unknown.
    func base(beforeLast units: Int, graphemes: Int) -> Bool {
        switch method {
        case .accessibility(let element):
            guard let caret = AXText.selectedRange(element), caret.location - units > 0,
                  let face = AXText.faces(element, CFRange(location: caret.location - units - 1, length: 1))?.first else { return false }
            return face.italic
        case .word:
            guard let end = WordScript.settledEnd(), end - units > 0 else { return false }
            return WordScript.italic(start: end - units - 1, end: end - units) ?? false
        case .keyboard:
            return false
        }
    }

    /// Italic state of each of the last `units` UTF-16 units before the caret; nil when unknown.
    func snapshot(lastUnits units: Int) -> [Bool]? {
        if case .word = method {
            guard let end = WordScript.settledEnd(), end >= units,
                  let italic = WordScript.italic(start: end - units, end: end) else { return nil }
            return Array(repeating: italic, count: units)     // Word reports one state per range
        }
        guard case .accessibility(let element) = method, let caret = AXText.selectedRange(element),
              caret.location >= units, let faces = AXText.faces(element, CFRange(location: caret.location - units, length: units)) else {
            return nil
        }
        return faces.map { $0.italic }
    }

    struct Run {
        let start: Int
        let end: Int
        let italic: Bool
    }

    /// Maximal runs where `current` differs from a wanted style (nil = leave as is).
    static func runs(from current: [Bool], to target: [Bool?]) -> [Run] {
        var result: [Run] = []
        var at = 0
        while at < target.count {
            guard let want = target[at], at < current.count, current[at] != want else {
                at += 1
                continue
            }
            var end = at + 1
            while end < target.count, end < current.count, let next = target[end], next == want, current[end] != want { end += 1 }
            result.append(Run(start: at, end: end, italic: want))
            at = end
        }
        return result
    }

    /// Restyles `text` (just before the caret). `assumed` is KeyJaya's model of its current
    /// styling, used when the editor can't report it; `target` is the wanted styling per UTF-16
    /// unit (nil = leave unchanged); `force` false marks units to skip when they're bold.
    func apply(text: String, assumed: [Bool], target: [Bool?], force: [Bool]? = nil) {
        let units = text.utf16.count
        guard units > 0, target.count == units, assumed.count == units else { return }
        if case .word = method {
            // Explicit on/off for every styled run (idempotent, so no need to know the current state).
            guard let end = WordScript.settledEnd(), end >= units else { return }
            let start = end - units
            var ranges: [(start: Int, end: Int, italic: Bool)] = []
            var at = 0
            while at < units {
                guard let want = target[at] else {
                    at += 1
                    continue
                }
                var stop = at + 1
                while stop < units, target[stop] == want { stop += 1 }
                ranges.append((start: start + at, end: start + stop, italic: want))
                at = stop
            }
            WordScript.setItalic(ranges: ranges)
            return
        }
        if case .accessibility(let element) = method, let caret = AXText.selectedRange(element), caret.location >= units {
            let start = caret.location - units
            let faces = AXText.faces(element, CFRange(location: start, length: units))
            let actual = faces?.map { $0.italic } ?? assumed
            for run in Styler.runs(from: actual, to: target) {
                if let faces = faces, let force = force, !force[run.start],
                   faces[run.start..<run.end].contains(where: { $0.bold }) {
                    continue                              // KeyJaya leaves bold text alone unless forced
                }
                let range = CFRange(location: start + run.start, length: run.end - run.start)
                guard AXText.setSelectedRange(element, range) else { break }
                usleep(15000)
                Keys.press(Keys.i, flags: .maskCommand)
                usleep(40000)
                if let after = AXText.faces(element, range), after.contains(where: { $0.italic != run.italic }) {
                    Log.write("italic change not taken (font may have no italic face)")
                }
            }
            AXText.setSelectedRange(element, CFRange(location: caret.location, length: 0))
            usleep(15000)
            return
        }
        keyboardApply(text: text, runs: Styler.runs(from: assumed, to: target))
    }

    private func keyboardApply(text: String, runs: [Run]) {
        guard !runs.isEmpty else { return }
        // Arrow keys move by character (grapheme); spans are in UTF-16 units.
        var graphemeAt = [Int](repeating: 0, count: text.utf16.count + 1)
        var unit = 0, index = 0
        for character in text {
            for _ in 0..<character.utf16.count {
                graphemeAt[unit] = index
                unit += 1
            }
            index += 1
        }
        graphemeAt[unit] = index
        let total = index
        var position = total
        for run in runs.reversed() {
            let start = graphemeAt[run.start], end = graphemeAt[run.end]
            guard end > start, end <= position else { continue }
            Caret.left(position - end)
            Caret.left(end - start, select: true)
            usleep(15000)
            if case .word = method {
                _ = WordScript.setItalic(run.italic)
            } else {
                Keys.press(Keys.i, flags: .maskCommand)
            }
            usleep(30000)
            Keys.press(Keys.left)                 // collapse to the run's start
            position = start
        }
        Caret.right(total - position)
    }

    /// After styled text, make typing continue in the surrounding style rather than the last
    /// character's (editors carry the previous character's style forward).
    func continueTyping(base: Bool, lastCharacterItalic: Bool) {
        guard base != lastCharacterItalic else { return }
        if case .word = method {
            _ = WordScript.setItalic(base)
        } else {
            Keys.press(Keys.i, flags: .maskCommand)
            usleep(20000)
        }
    }
}

/// Formatting bookkeeping for one word conversion on a rich-text surface.
final class StyleState {
    let styler: Styler
    let base: Bool              // style of the surrounding text
    let original: [Bool]?       // the original text's italics per UTF-16 unit, when readable
    var current: [Bool]         // KeyJaya's model of the text it last put in

    init(styler: Styler, base: Bool, original: [Bool]?, current: [Bool]) {
        self.styler = styler
        self.base = base
        self.original = original
        self.current = current
    }

    /// Captures formatting before `text` (just before the caret) is replaced.
    static func capture(bundle: String, original text: String) -> StyleState {
        let styler = Styler.detect(bundle: bundle)
        let units = text.utf16.count
        let base = styler.base(beforeLast: units, graphemes: text.count)
        let original = styler.snapshot(lastUnits: units)
        return StyleState(styler: styler, base: base, original: original,
                          current: original ?? Array(repeating: base, count: units))
    }
}

/// macOS autocorrect "fixes" unfamiliar words such as bhakti → Bhakti a moment after KeyJaya
/// types them. Teaching the spell checker each converted spelling (as "Learn Spelling" does)
/// stops that and removes the red underlines. Stored in ~/Library/Spelling/LocalDictionary.
enum Spelling {
    static func learn(_ text: String) {
        guard text.count <= 80 else { return }          // single words and abbreviations, not verses
        var words: [String] = []
        var current = ""
        for character in text {
            if character.isLetter || character.unicodeScalars.allSatisfy({ $0.properties.generalCategory == .nonspacingMark }) {
                current.append(character)
            } else {
                if !current.isEmpty { words.append(current) }
                current = ""
            }
        }
        if !current.isEmpty { words.append(current) }
        onMain {
            let checker = NSSpellChecker.shared
            for word in words where word.count >= 2 && !checker.hasLearnedWord(word) {
                checker.learnWord(word)
            }
        }
    }
}

// MARK: - Text helpers

// MARK: - Settings: which keys trigger what, and the output encoding

/// A key the user chose for an action: a modifier tapped on its own (Left Control), a single
/// key (` or F5), or a shortcut (⌃Space, ⌥⌘K). Recorded by pressing it in Customize Keys.
struct Shortcut: Equatable {
    var keyCode: Int64
    var modifiers: UInt64       // ⌘ ⌥ ⌃ ⇧ held with a key; 0 for a tap or a key on its own
    var tap: Bool               // a modifier key tapped by itself

    static let defaultWord = Shortcut(keyCode: 59, modifiers: 0, tap: true)       // Left Control
    static let defaultLetter = Shortcut(keyCode: 50, modifiers: 0, tap: false)    // `

    static let relevant: CGEventFlags = [.maskCommand, .maskAlternate, .maskControl, .maskShift]

    /// Modifier keys that can be tapped alone, with the flag each one sets.
    static let modifierKeys: [Int64: (name: String, flag: CGEventFlags)] = [
        59: ("Left Control", .maskControl), 62: ("Right Control", .maskControl),
        58: ("Left Option", .maskAlternate), 61: ("Right Option", .maskAlternate),
        55: ("Left Command", .maskCommand), 54: ("Right Command", .maskCommand),
        56: ("Left Shift", .maskShift), 60: ("Right Shift", .maskShift),
        63: ("Fn", .maskSecondaryFn)]

    static let keyNames: [Int64: String] = [
        0: "A", 1: "S", 2: "D", 3: "F", 4: "H", 5: "G", 6: "Z", 7: "X", 8: "C", 9: "V", 11: "B", 12: "Q",
        13: "W", 14: "E", 15: "R", 16: "Y", 17: "T", 18: "1", 19: "2", 20: "3", 21: "4", 22: "6", 23: "5",
        24: "=", 25: "9", 26: "7", 27: "-", 28: "8", 29: "0", 30: "]", 31: "O", 32: "U", 33: "[", 34: "I",
        35: "P", 37: "L", 38: "J", 39: "'", 40: "K", 41: ";", 42: "\\", 43: ",", 44: "/", 45: "N", 46: "M",
        47: ".", 50: "`", 10: "§", 49: "Space", 36: "Return", 48: "Tab", 53: "Esc", 51: "Delete",
        122: "F1", 120: "F2", 99: "F3", 118: "F4", 96: "F5", 97: "F6", 98: "F7", 100: "F8", 101: "F9",
        109: "F10", 103: "F11", 111: "F12", 105: "F13", 107: "F14", 113: "F15", 106: "F16", 64: "F17",
        79: "F18", 80: "F19", 123: "←", 124: "→", 125: "↓", 126: "↑", 115: "Home", 119: "End",
        116: "Page Up", 121: "Page Down", 117: "Forward Delete", 76: "Enter"]

    var title: String {
        if tap {
            let name = Shortcut.modifierKeys[keyCode]?.name ?? ("Key " + String(keyCode))
            return name + " (tap)"
        }
        let flags = CGEventFlags(rawValue: modifiers)
        var text = ""
        if flags.contains(.maskControl) { text += "⌃" }
        if flags.contains(.maskAlternate) { text += "⌥" }
        if flags.contains(.maskShift) { text += "⇧" }
        if flags.contains(.maskCommand) { text += "⌘" }
        return text + (Shortcut.keyNames[keyCode] ?? ("Key " + String(keyCode)))
    }

    /// Keys that would break ordinary typing if used alone.
    var blocksTyping: Bool {
        if tap || keyCode == 50 || keyCode == 10 { return false }
        let flags = CGEventFlags(rawValue: modifiers)
        let chord = flags.contains(.maskCommand) || flags.contains(.maskControl) || flags.contains(.maskAlternate)
        if chord { return false }
        let functionKeys: Set<Int64> = [122, 120, 99, 118, 96, 97, 98, 100, 101, 109, 103, 111, 105, 107, 113, 106, 64, 79, 80]
        return !functionKeys.contains(keyCode)
    }

    var storage: String { "\(tap ? "tap" : "key"):\(keyCode):\(modifiers)" }

    init(keyCode: Int64, modifiers: UInt64, tap: Bool) {
        self.keyCode = keyCode
        self.modifiers = modifiers
        self.tap = tap
    }

    init?(storage: String) {
        let parts = storage.split(separator: ":")
        guard parts.count == 3, let code = Int64(parts[1]), let mods = UInt64(parts[2]) else { return nil }
        self.init(keyCode: code, modifiers: mods, tap: parts[0] == "tap")
        if tap && Shortcut.modifierKeys[keyCode] == nil { return nil }
    }

    /// Settings saved by the first Mac version (a fixed list of choices).
    init?(legacy: String?) {
        switch legacy ?? "" {
        case "leftControl": self.init(keyCode: 59, modifiers: 0, tap: true)
        case "rightControl": self.init(keyCode: 62, modifiers: 0, tap: true)
        case "leftOption": self.init(keyCode: 58, modifiers: 0, tap: true)
        case "rightOption": self.init(keyCode: 61, modifiers: 0, tap: true)
        case "rightCommand": self.init(keyCode: 54, modifiers: 0, tap: true)
        case "backtick": self.init(keyCode: 50, modifiers: 0, tap: false)
        default: return nil
        }
    }

    /// Does this key press (not a tap) match the shortcut?
    func matches(keyCode code: Int64, flags: CGEventFlags) -> Bool {
        !tap && code == keyCode && flags.intersection(Shortcut.relevant).rawValue == modifiers
    }
}

enum Encoding: String, CaseIterable {
    case auto, unicode, balaram, plain

    var title: String {
        switch self {
        case .auto: return "Automatic (from the font)"
        case .unicode: return "Unicode / IAST  (kṛṣṇa)"
        case .balaram: return "Balarama / Legacy  (kåñëa)"
        case .plain: return "Plain / ASCII  (krsna)"
        }
    }
}

/// The Windows output shortcuts: convert the selection (or the copied text) to a script.
enum ScriptKey: String, CaseIterable {
    case unicode, balaram, plain, itrans, devanagari, bengali

    var title: String {
        switch self {
        case .unicode: return "Unicode / IAST"
        case .balaram: return "Balarama / Legacy"
        case .plain: return "Plain Roman"
        case .itrans: return "ITRANS (or Hindi)"
        case .devanagari: return "Sanskrit Devanagari"
        case .bengali: return "Bengali script"
        }
    }

    /// Same keys as Windows, with Control: ⌃.  ⌃,  ⌃/  ⌃\  ⌃[  ⌃]
    var defaultShortcut: Shortcut {
        let code: Int64
        switch self {
        case .unicode: code = 47
        case .balaram: code = 43
        case .plain: code = 44
        case .itrans: code = 42
        case .devanagari: code = 33
        case .bengali: code = 30
        }
        return Shortcut(keyCode: code, modifiers: CGEventFlags.maskControl.rawValue, tap: false)
    }
}

struct Settings {
    var wordKey: Shortcut
    var letterKey: Shortcut
    var scriptKeys: [ScriptKey: Shortcut]
    var encoding: Encoding
    var italicize: Bool
    var learnSpellings: Bool
    var autocorrect: Bool          // KeyJaya's English spelling corrections (teh → the)
    var contractions: Bool         // dont → don’t
    var hindi: Bool                // the ITRANS key gives Hindi Devanagari instead of ITRANS

    /// Every customizable key, for clash checks.
    var allKeys: [Shortcut] { [wordKey, letterKey] + ScriptKey.allCases.compactMap { scriptKeys[$0] } }

    func script(matching code: Int64, flags: CGEventFlags) -> ScriptKey? {
        ScriptKey.allCases.first { scriptKeys[$0]?.matches(keyCode: code, flags: flags) == true }
    }

    static func load() -> Settings {
        let store = UserDefaults.standard
        var settings = Settings(
            wordKey: store.string(forKey: "wordShortcut").flatMap { Shortcut(storage: $0) }
                ?? Shortcut(legacy: store.string(forKey: "wordTrigger")) ?? .defaultWord,
            letterKey: store.string(forKey: "letterShortcut").flatMap { Shortcut(storage: $0) }
                ?? Shortcut(legacy: store.string(forKey: "letterTrigger")) ?? .defaultLetter,
            scriptKeys: Dictionary(uniqueKeysWithValues: ScriptKey.allCases.map { key in
                (key, store.string(forKey: "scriptShortcut." + key.rawValue).flatMap { Shortcut(storage: $0) }
                    ?? key.defaultShortcut)
            }),
            encoding: Encoding(rawValue: store.string(forKey: "encoding") ?? "") ?? .auto,
            italicize: store.object(forKey: "italicize") as? Bool ?? true,
            learnSpellings: store.object(forKey: "learnSpellings") as? Bool ?? true,
            autocorrect: store.object(forKey: "autocorrectSpelling") as? Bool ?? true,
            contractions: store.object(forKey: "autoContractions") as? Bool ?? true,
            hindi: store.bool(forKey: "itransGivesHindi"))
        if settings.wordKey == settings.letterKey {
            settings.wordKey = .defaultWord
            settings.letterKey = .defaultLetter
        }
        return settings
    }

    func save() {
        let store = UserDefaults.standard
        store.set(wordKey.storage, forKey: "wordShortcut")
        store.set(letterKey.storage, forKey: "letterShortcut")
        store.set(encoding.rawValue, forKey: "encoding")
        store.set(italicize, forKey: "italicize")
        store.set(learnSpellings, forKey: "learnSpellings")
        for (key, shortcut) in scriptKeys { store.set(shortcut.storage, forKey: "scriptShortcut." + key.rawValue) }
        store.set(autocorrect, forKey: "autocorrectSpelling")
        store.set(contractions, forKey: "autoContractions")
        store.set(hindi, forKey: "itransGivesHindi")
    }
}

enum Token {
    static let connectors: Set<Character> = ["-", "\u{2011}", "\u{2013}", "'", "\u{2019}", "."]

    static func isWordCharacter(_ c: Character) -> Bool {
        c.isLetter || c.isNumber || c.unicodeScalars.allSatisfy { $0.properties.generalCategory == .nonspacingMark }
    }

    /// The word right before the end of `text`, plus any punctuation attached after it.
    /// "Krishna," → ("Krishna", ",", start). A trailing space means there is no target.
    static func trailing(in text: String) -> (word: String, suffix: String, start: Int)? {
        let chars = Array(text)
        var end = chars.count
        while end > 0, !isWordCharacter(chars[end - 1]), !chars[end - 1].isWhitespace { end -= 1 }
        guard end > 0, !chars[end - 1].isWhitespace else { return nil }
        var start = end
        while start > 0, isWordCharacter(chars[start - 1]) || connectors.contains(chars[start - 1]) { start -= 1 }
        while start < end, connectors.contains(chars[start]) { start += 1 }
        guard start < end else { return nil }
        return (String(chars[start..<end]), String(chars[end...]), start)
    }
}

// MARK: - Controller

/// Something we just inserted: lets the word key cycle it and Backspace undo it.
struct Conversion {
    enum Kind { case word, letter }
    var kind: Kind
    var original: String          // exact text before the first change (prefix + word + suffix)
    var prefix: String
    var choices: [String]         // forms of the word, in cycle order
    var spans: [[StyleSpan]]      // engine styling per choice, offsets within the choice
    var origin: Int               // the stop that restores `original` and its formatting (-1: none)
    var index: Int
    var suffix: String
    var style: StyleState?        // nil: no formatting (plain/Markdown surface, italics off, letters)

    var inserted: String { index == origin ? original : prefix + choices[index] + suffix }

    /// Wanted italics of `inserted` per UTF-16 unit, or nil when there's no formatting.
    var wanted: [Bool]? {
        guard let style = style else { return nil }
        if index == origin {
            return style.original ?? Array(repeating: style.base, count: original.utf16.count)
        }
        var word = Array(repeating: style.base, count: choices[index].utf16.count)
        for span in spans[index] {
            let end = min(word.count, span.start + span.length)
            guard span.start >= 0, span.start < end else { continue }
            for unit in span.start..<end { word[unit] = span.italic }
        }
        return Array(repeating: style.base, count: prefix.utf16.count) + word
            + Array(repeating: style.base, count: suffix.utf16.count)
    }
}

final class Controller {
    let worker = DispatchQueue(label: "keyjaya.worker")
    lazy var engine = Engine(queue: worker)
    private(set) var tap: CFMachPort?

    // State shared by the event tap (main thread) and the worker; guarded by `lock`.
    private let lock = NSLock()
    private var buffer = ""                // what the user just typed here, oldest first
    private var last: Conversion?          // valid until any unrelated key or click
    private var busy = false               // a conversion is being typed out
    private var queued: [CGEvent] = []     // keys pressed while busy, replayed afterwards
    private var paused = false
    private var settings = Settings.load()
    private var heldKey: Int64?            // a modifier key that is down right now
    private var heldSince: Date?
    private var heldClean = false          // nothing else was pressed while it was down
    private var learnSpellings = true      // copied from settings for the worker at each tap
    private var recording: Action?         // Customize Keys is waiting for a key for this action
    private var recorded: ((Shortcut?) -> Void)?

    enum Action: Equatable {
        case word, letter
        case script(ScriptKey)

        var title: String {
            switch self {
            case .word: return "word"
            case .letter: return "letter"
            case .script(let key): return key.title
            }
        }
    }

    static let navigationKeys: Set<Int64> = [123, 124, 125, 126, 115, 119, 116, 121, 117, 53]
    static let lineCopyingApps: Set<String> = ["com.microsoft.VSCode", "com.todesktop.230313mzl4w4u92", "com.exafunction.windsurf"]

    var isPaused: Bool {
        lock.lock(); defer { lock.unlock() }
        return paused
    }

    func setPaused(_ value: Bool) {
        lock.lock(); defer { lock.unlock() }
        paused = value
        buffer = ""
        last = nil
    }

    var currentSettings: Settings {
        lock.lock(); defer { lock.unlock() }
        return settings
    }

    /// Saves a key for an action. Returns a reason when it can't be used.
    func setShortcut(_ shortcut: Shortcut, for action: Action) -> String? {
        if shortcut.blocksTyping {
            return "\(shortcut.title) is needed for typing. Use a modifier tap, `, a function key, or a shortcut with ⌃, ⌥ or ⌘."
        }
        let current = currentSettings
        var owners: [(Action, Shortcut)] = [(.word, current.wordKey), (.letter, current.letterKey)]
        for key in ScriptKey.allCases { if let k = current.scriptKeys[key] { owners.append((.script(key), k)) } }
        if let clash = owners.first(where: { $0.0 != action && $0.1 == shortcut }) {
            return "\(shortcut.title) is already the \(clash.0.title) key."
        }
        changeSettings { s in
            switch action {
            case .word: s.wordKey = shortcut
            case .letter: s.letterKey = shortcut
            case .script(let key): s.scriptKeys[key] = shortcut
            }
        }
        return nil
    }

    func restoreDefaultKeys() {
        changeSettings { s in
            s.wordKey = .defaultWord
            s.letterKey = .defaultLetter
            for key in ScriptKey.allCases { s.scriptKeys[key] = key.defaultShortcut }
        }
    }

    func setCorrections(autocorrect: Bool, contractions: Bool) {
        changeSettings { s in
            s.autocorrect = autocorrect
            s.contractions = contractions
        }
        pushOptions()
    }

    func setHindi(_ on: Bool) {
        changeSettings { $0.hindi = on }
        pushOptions()
    }

    /// Hands the Mac's choices to the engine (after it starts, and after each change).
    func pushOptions() {
        let current = currentSettings
        worker.async {
            _ = self.engine.request(["corrections", current.autocorrect ? "true" : "false", current.contractions ? "true" : "false"])
            _ = self.engine.request(["language", current.hindi ? "hindi" : "sanskrit"])
        }
    }

    /// Customize Keys: the next key, shortcut or modifier tap is captured (not typed) and
    /// handed to `completion` on the main thread; nil means cancelled with Esc.
    func record(for action: Action, completion: @escaping (Shortcut?) -> Void) {
        lock.lock(); defer { lock.unlock() }
        recording = action
        recorded = completion
        heldKey = nil
    }

    func cancelRecording() {
        lock.lock(); defer { lock.unlock() }
        recording = nil
        recorded = nil
    }

    private func finishRecording(_ shortcut: Shortcut?) {
        let completion = recorded
        recording = nil
        recorded = nil
        heldKey = nil
        DispatchQueue.main.async { completion?(shortcut) }
    }

    func setEncoding(_ encoding: Encoding) {
        changeSettings { $0.encoding = encoding }
    }

    func setItalicize(_ on: Bool) {
        changeSettings { $0.italicize = on }
    }

    func setLearnSpellings(_ on: Bool) {
        changeSettings { $0.learnSpellings = on }
    }

    private func changeSettings(_ edit: (inout Settings) -> Void) {
        lock.lock(); defer { lock.unlock() }
        edit(&settings)
        settings.save()
        buffer = ""
        last = nil
        heldKey = nil
        Log.write("settings: word=\(settings.wordKey.title) letter=\(settings.letterKey.title) encoding=\(settings.encoding.rawValue) italics=\(settings.italicize)")
    }

    func forgetContext() {
        lock.lock(); defer { lock.unlock() }
        buffer = ""
        last = nil
    }

    func startTap() -> Bool {
        if tap != nil { return true }
        let types: [CGEventType] = [.keyDown, .keyUp, .flagsChanged, .leftMouseDown, .rightMouseDown, .otherMouseDown]
        let mask = types.reduce(CGEventMask(0)) { $0 | (CGEventMask(1) << CGEventMask($1.rawValue)) }
        guard let port = CGEvent.tapCreate(tap: .cgSessionEventTap, place: .headInsertEventTap, options: .defaultTap,
                                           eventsOfInterest: mask, callback: tapCallback, userInfo: nil) else {
            return false
        }
        tap = port
        let source = CFMachPortCreateRunLoopSource(kCFAllocatorDefault, port, 0)
        CFRunLoopAddSource(CFRunLoopGetMain(), source, .commonModes)
        CGEvent.tapEnable(tap: port, enable: true)
        Log.write("keyboard tap started")
        return true
    }

    // Called for every key/mouse event. Must return quickly.
    func handle(type: CGEventType, event: CGEvent) -> Unmanaged<CGEvent>? {
        let pass = Unmanaged.passUnretained(event)
        if type == .tapDisabledByTimeout || type == .tapDisabledByUserInput {
            if let port = tap { CGEvent.tapEnable(tap: port, enable: true) }
            return pass
        }
        if event.getIntegerValueField(.eventSourceUserData) == syntheticMarker { return pass }

        lock.lock(); defer { lock.unlock() }
        if recording != nil {
            if type == .flagsChanged {
                recordTap(event)
                return pass
            }
            if type == .keyDown {
                let code = event.getIntegerValueField(.keyboardEventKeycode)
                let mods = event.flags.intersection(Shortcut.relevant).rawValue
                finishRecording(code == 53 && mods == 0 ? nil : Shortcut(keyCode: code, modifiers: mods, tap: false))
                return nil
            }
            if type == .keyUp { return nil }
            return pass
        }
        if paused { return pass }
        if busy {
            if type == .keyDown || type == .keyUp, let copy = event.copy() {
                queued.append(copy)
                return nil
            }
            return pass
        }
        switch type {
        case .flagsChanged:
            handleFlags(event)
            return pass
        case .keyDown:
            return handleKeyDown(event) ? nil : pass
        case .leftMouseDown, .rightMouseDown, .otherMouseDown:
            heldClean = false
            buffer = ""
            last = nil
            return pass
        default:
            return pass
        }
    }

    /// Detects a modifier key (e.g. Left Control) tapped on its own: down, then up within
    /// 0.6 s with nothing else pressed in between. Returns the key code of a clean tap.
    private func modifierTap(_ event: CGEvent, watching: (Int64) -> Bool) -> Int64? {
        let code = event.getIntegerValueField(.keyboardEventKeycode)
        if let held = heldKey, held == code, let flag = Shortcut.modifierKeys[held]?.flag {
            let released = !event.flags.contains(flag)
            let clean = heldClean && released && (heldSince.map { Date().timeIntervalSince($0) < 0.6 } ?? false)
            heldKey = nil
            heldSince = nil
            heldClean = false
            return clean ? code : nil
        }
        if heldKey == nil, watching(code), let flag = Shortcut.modifierKeys[code]?.flag, event.flags.contains(flag) {
            heldKey = code
            heldSince = Date()
            heldClean = event.flags.intersection(Shortcut.relevant).subtracting(flag).isEmpty
            return nil
        }
        heldClean = false        // some other modifier changed while one was down
        return nil
    }

    private func handleFlags(_ event: CGEvent) {
        let word = settings.wordKey, letter = settings.letterKey
        guard let code = modifierTap(event, watching: { code in
            word.tap && word.keyCode == code || letter.tap && letter.keyCode == code
        }) else { return }
        if word.tap && word.keyCode == code {
            scheduleTap()
        } else if letter.tap && letter.keyCode == code {
            _ = scheduleLetter(retype: nil)
        }
    }

    private func recordTap(_ event: CGEvent) {
        if let code = modifierTap(event, watching: { Shortcut.modifierKeys[$0] != nil }) {
            finishRecording(Shortcut(keyCode: code, modifiers: 0, tap: true))
        }
    }

    /// Returns true if the key should be swallowed.
    private func handleKeyDown(_ event: CGEvent) -> Bool {
        heldClean = false
        let code = event.getIntegerValueField(.keyboardEventKeycode)
        let flags = event.flags
        if settings.wordKey.matches(keyCode: code, flags: flags) {
            scheduleTap()
            return true
        }
        if settings.letterKey.matches(keyCode: code, flags: flags) {
            let text = unicodeString(event)
            let plainKey = settings.letterKey.modifiers == 0 || settings.letterKey.modifiers == CGEventFlags.maskShift.rawValue
            // A plain key (like `) still types normally when there's no letter before it.
            if scheduleLetter(retype: plainKey ? text : nil) { return true }
            if !plainKey { return true }
        }
        if let script = settings.script(matching: code, flags: flags) {
            scheduleScript(script)
            return true
        }
        if flags.contains(.maskCommand) || flags.contains(.maskControl) {
            buffer = ""
            last = nil
            return false
        }
        if code == 51 {                                  // Delete (Backspace)
            if let conversion = last {
                scheduleUndo(conversion)
                return true
            }
            if !buffer.isEmpty { buffer.removeLast() }
            return false
        }
        if Controller.navigationKeys.contains(code) {
            buffer = ""
            last = nil
            return false
        }
        if code == 36 || code == 76 { append("\n"); return false }     // Return / Enter
        if code == 48 { append("\t"); return false }                   // Tab

        let text = unicodeString(event)
        let isTyping = !text.isEmpty && !text.unicodeScalars.contains {
            $0.value < 0x20 || $0.value == 0x7F || (0xF700...0xF8FF).contains($0.value)
        }
        if isTyping {
            append(text)
            if text.count == 1, let c = text.first, Controller.delimiters.contains(c) { scheduleCorrection() }
        } else {
            buffer = ""; last = nil
        }
        return false
    }

    // MARK: Autocorrect (teh → the, dont → don’t)

    static let delimiters: Set<Character> = [" ", ",", ".", ";", ":", "!", "?"]
    static let wrappers: Set<Character> = ["(", ")", "[", "]", "\"", "“", "”", "'", "‘", "’"]

    /// The word just finished by the delimiter at the end of the buffer, with any wrapping
    /// punctuation and the delimiter itself (what the engine expects), or nil.
    static func completedWord(_ buffer: String) -> String? {
        let chars = Array(buffer)
        guard chars.count >= 3, let delimiter = chars.last, delimiters.contains(delimiter) else { return nil }
        var start = chars.count - 1
        var letters = 0
        while start > 0 {
            let c = chars[start - 1]
            if c.isLetter { letters += 1 } else if !(wrappers.contains(c) || c == "-" || delimiters.contains(c) && c != " ") { break }
            start -= 1
        }
        // Only a whole word we saw from its start: something before it in the buffer.
        guard letters >= 2, start > 0 else { return nil }
        return String(chars[start...])
    }

    /// Called with the lock held, right after a word-ending key; the key itself still has to
    /// reach the app, so the worker waits a moment before checking the document.
    private func scheduleCorrection() {
        guard settings.autocorrect || settings.contractions,
              let input = Controller.completedWord(buffer) else { return }
        let bundle = Editors.frontmost()
        guard !Editors.plainApps.contains(bundle), !Editors.codeEditors.contains(bundle) else { return }
        let typed = buffer
        busy = true
        worker.async {
            guard let corrected = self.engine.request(["correct", input]).first, corrected != input else {
                self.finish(buffer: typed, last: nil)
                return
            }
            usleep(40000)                      // let the app take the word-ending key
            let done = self.correct(input, to: corrected, bundle: bundle)
            self.finish(buffer: done ? String(typed.dropLast(input.count)) + corrected : typed, last: nil)
        }
    }

    /// Replaces `input` just before the caret, only after checking the document really has it
    /// there (so it never doubles up with Word's or macOS's own autocorrect).
    private func correct(_ input: String, to corrected: String, bundle: String) -> Bool {
        if bundle == Editors.word {
            _ = WordScript.settledEnd()
            return WordScript.replace(old: input, oldLength: input.utf16.count, with: corrected,
                                      target: Array(repeating: nil, count: corrected.utf16.count), base: nil) == .done
        }
        guard let element = AXText.focusedElement(), let caret = AXText.selectedRange(element), caret.length == 0,
              AXText.text(element, CFRange(location: caret.location - input.utf16.count, length: input.utf16.count)) == input else {
            return false                       // can't see the text: leave it alone
        }
        Keys.backspace(input.count)
        Keys.type(corrected)
        return true
    }

    // MARK: Output shortcuts (⌃. ⌃, ⌃/ ⌃\ ⌃[ ⌃])

    private func scheduleScript(_ key: ScriptKey) {
        busy = true
        let italicize = settings.italicize
        buffer = ""
        last = nil
        worker.async {
            guard self.engine.ready else {
                NSSound.beep()
                self.finish(buffer: nil, last: nil)
                return
            }
            let bundle = Editors.frontmost()
            let surface = italicize ? Editors.surface(bundle: bundle) : .plain
            self.convertScript(key, bundle: bundle, surface: surface)
            self.finish(buffer: nil, last: nil)
        }
    }

    /// Converts the selection, or with nothing selected the copied text at the caret.
    /// Waits (up to a second) until the user lets go of ⌃ ⌥ ⌘ ⇧, so our ⌘C / ⌘V aren't read
    /// as ⌃⌘C while Control is still held from a shortcut like ⌃.
    static func waitForModifierRelease() {
        for _ in 0..<50 {
            let held = CGEventSource.flagsState(.hidSystemState).intersection(Shortcut.relevant)
            if held.isEmpty { return }
            usleep(20000)
        }
    }

    private func convertScript(_ key: ScriptKey, bundle: String, surface: Surface) {
        Log.write("script key: \(key.rawValue) in \(bundle)")
        Controller.waitForModifierRelease()
        let request: (String) -> [String] = { ["script", key.rawValue, $0, surface.rawValue, ""] }
        if surface == .rich, bundle == Editors.word, let selected = WordScript.selection() {
            switch wordPassage(selected.text, request: request) {
            case .done?, .failed?: return
            case .unavailable?, nil: break
            }
        }
        let saved = Clipboard.snapshot()
        var touched = false
        var ourCount = 0
        defer {
            if touched {
                usleep(150000)
                if Clipboard.changeCount == ourCount { Clipboard.restore(saved) }
            }
        }
        let selection = bundle == Editors.word ? WordScript.selectionLength() ?? AX.selectionLength() : AX.selectionLength()
        if selection.map({ $0 > 0 }) ?? true, let selected = Clipboard.copySelection(), !selected.isEmpty {
            touched = true
            ourCount = Clipboard.changeCount
            convertPassage(selected, request: request, bundle: bundle, surface: surface, atCaret: false, ourCount: &ourCount)
            return
        }
        // Nothing selected: like Windows, convert what was copied and insert it here.
        guard let copied = onMain({ NSPasteboard.general.string(forType: .string) }), !copied.isEmpty else {
            NSSound.beep()
            return
        }
        touched = true
        convertPassage(copied, request: request, bundle: bundle, surface: surface, atCaret: true, ourCount: &ourCount)
    }

    /// Resolves Encoding: Automatic from the font at the caret (worker queue).
    private func mode(for encoding: Encoding, bundle: String, afterLetter: Bool) -> String {
        guard encoding == .auto else { return encoding.rawValue }
        var names: [String] = []
        if bundle == Editors.word {
            names = WordScript.run("tell application id \"com.microsoft.Word\" to get name of font object of selection")?.stringValue.map { [$0] } ?? []
        } else if let element = AXText.focusedElement(), let caret = AXText.selectedRange(element) {
            let at = caret.length > 0 ? caret.location : max(0, caret.location - 1)
            names = AXText.fontNames(element, CFRange(location: at, length: 1))
        }
        if names.isEmpty && bundle != Editors.word {
            names = clipboardFontNames(bundle: bundle, afterLetter: afterLetter)
        }
        let resolved = names.isEmpty ? "unicode" : (engine.request(["font"] + names).first ?? "unicode")
        Log.write("auto encoding: fonts \(names) -> \(resolved)")
        return resolved
    }

    /// For apps that don't report fonts (Pages, InDesign, browsers): copy the letter before the
    /// caret (or the selection), read its font from the copied rich text, then put the caret and
    /// the clipboard back. Never in terminals or code editors.
    private func clipboardFontNames(bundle: String, afterLetter: Bool) -> [String] {
        if Editors.codeEditors.contains(bundle) { return [] }
        if Editors.plainApps.contains(bundle) && bundle != "com.adobe.InDesign" { return [] }
        Controller.waitForModifierRelease()
        let saved = Clipboard.snapshot()
        var copied = false
        if !afterLetter, Clipboard.copySelection(timeout: 0.25) != nil {
            copied = true                               // a selection: read its first letter's font
        } else {
            Keys.press(Keys.left, flags: .maskShift)    // select the letter before the caret
            usleep(20000)
            copied = Clipboard.copySelection() != nil
            Keys.press(Keys.right)                      // caret back where it was
            usleep(15000)
        }
        guard copied else { return [] }
        let ours = Clipboard.changeCount
        let names: [String] = onMain {
            guard let text = NSPasteboard.general.readObjects(forClasses: [NSAttributedString.self])?.first as? NSAttributedString,
                  text.length > 0, let font = text.attribute(.font, at: 0, effectiveRange: nil) as? NSFont else { return [] }
            return [font.familyName, font.displayName, font.fontName].compactMap { $0 }
        }
        if Clipboard.changeCount == ours { Clipboard.restore(saved) }
        return names
    }

    private func append(_ text: String) {
        last = nil
        buffer += text
        if buffer.count > 300 { buffer = String(buffer.suffix(200)) }
    }

    // MARK: Scheduling (called with the lock held)

    /// Cycles the diacritic on the letter just typed (a → ā / ä). Returns false when there's no
    /// letter before the caret. `retype` is the character of a plain letter key (like `), typed
    /// after all when the letter has no diacritic forms.
    private func scheduleLetter(retype: String?) -> Bool {
        guard let previous = buffer.last, previous.isLetter else { return false }
        let original = last?.kind == .letter ? last!.original : String(previous)
        let encoding = settings.encoding
        let typed = buffer
        busy = true
        worker.async {
            let mode = self.mode(for: encoding, bundle: Editors.frontmost(), afterLetter: true)
            guard let replacement = self.engine.request(["letter", String(previous), mode]).first,
                  !replacement.isEmpty else {
                // Not a letter with diacritic forms: type the key we held back.
                if let retype = retype, !retype.isEmpty { Keys.type(retype) }
                self.finish(buffer: retype.map { typed + $0 }, last: nil)
                return
            }
            Keys.backspace(1)
            Keys.type(replacement)
            let conversion = Conversion(kind: .letter, original: original, prefix: "", choices: [replacement],
                                        spans: [[]], origin: -1, index: 0, suffix: "", style: nil)
            self.finish(buffer: String(typed.dropLast()) + replacement, last: conversion)
        }
        return true
    }

    private func scheduleUndo(_ conversion: Conversion) {
        busy = true
        let restored = String(buffer.dropLast(conversion.inserted.count)) + conversion.original
        worker.async {
            var back = conversion
            if back.kind == .word, back.origin >= 0 { back.index = back.origin }
            let undone = self.replace(old: conversion.inserted, with: conversion.original,
                                      model: back.kind == .word ? back.wanted : nil, style: conversion.style)
            self.finish(buffer: undone ? restored : nil, last: nil)
        }
    }

    private func scheduleTap() {
        busy = true
        let typed = buffer, current = last, encoding = settings.encoding, italicize = settings.italicize
        learnSpellings = settings.learnSpellings
        worker.async {
            // A cycle keeps the encoding it started with; a new conversion reads the font.
            let cycling = current?.kind == .word && (current?.choices.count ?? 0) > 1
            let afterLetter = typed.last?.isLetter ?? false
            let mode = cycling ? "unicode" : self.mode(for: encoding, bundle: Editors.frontmost(), afterLetter: afterLetter)
            self.performTap(typed: typed, current: current, mode: mode, italicize: italicize)
        }
    }

    /// Ends a conversion. Keys pressed meanwhile are typed out in their original order: they
    /// are re-posted as our own events while still "busy", so a key pressed during the replay
    /// is queued behind them instead of overtaking them (fast typing during an autocorrect).
    private func finish(buffer newBuffer: String?, last newLast: Conversion?) {
        lock.lock()
        if let value = newBuffer { buffer = value }
        last = newLast
        var rounds = 0
        while !queued.isEmpty, rounds < 50 {        // a burst of typing settles in a few rounds
            rounds += 1
            let replay = queued
            queued.removeAll()
            for event in replay { replayEffect(event) }
            lock.unlock()
            for event in replay { Keys.replay(event) }
            usleep(8000)
            lock.lock()
        }
        busy = false
        let leftover = queued                       // only if typing never paused: let it through
        queued.removeAll()
        lock.unlock()
        for event in leftover { Keys.replay(event) }
    }

    /// Keeps `buffer` in step with a replayed key (called with the lock held). Replayed keys are
    /// typed as they are; they don't start conversions of their own.
    private func replayEffect(_ event: CGEvent) {
        guard event.type == .keyDown else { return }
        let code = event.getIntegerValueField(.keyboardEventKeycode)
        let flags = event.flags
        last = nil
        if flags.contains(.maskCommand) || flags.contains(.maskControl) || Controller.navigationKeys.contains(code) {
            buffer = ""
        } else if code == 51 {
            if !buffer.isEmpty { buffer.removeLast() }
        } else if code == 36 || code == 76 {
            buffer += "\n"
        } else if code == 48 {
            buffer += "\t"
        } else {
            let text = unicodeString(event)
            if !text.isEmpty, !text.unicodeScalars.contains(where: { $0.value < 0x20 || $0.value == 0x7F || (0xF700...0xF8FF).contains($0.value) }) {
                buffer += text
            } else {
                buffer = ""
            }
        }
        if buffer.count > 300 { buffer = String(buffer.suffix(200)) }
    }

    // MARK: Word conversion (worker queue)

    /// Swaps `old` (just before the caret) for `new`. With a style state, it first returns the
    /// old text to the surrounding style (so deleting it can't leave its italics as the typing
    /// style), types the new text, applies `model`, then lets typing continue in the
    /// surrounding style.
    /// Teaches the spell checker the form about to be typed (not the user's original).
    private func learn(_ conversion: Conversion) {
        guard learnSpellings, conversion.kind == .word, conversion.index != conversion.origin else { return }
        Spelling.learn(conversion.choices[conversion.index])
    }

    /// Returns false when nothing was changed (Word refused or didn't hold the expected text).
    @discardableResult
    private func replace(old: String, with new: String, model: [Bool]?, style: StyleState?) -> Bool {
        guard let style = style, let model = model, model.count == new.utf16.count else {
            Keys.backspace(old.count)
            Keys.type(new)
            return true
        }
        let base = style.base
        if case .word = style.styler.method {
            _ = WordScript.settledEnd()          // let Word finish taking the user's typing
            switch WordScript.replace(old: old, oldLength: old.utf16.count, with: new,
                                      target: model.map { Optional($0) }, base: base) {
            case .done:
                style.current = model
                return true
            case .failed:
                NSSound.beep()
                return false
            case .unavailable:
                break                            // nothing ran: convert by typing, without Word italics
            }
        }
        let oldUnits = old.utf16.count
        if style.current.count == oldUnits {
            style.styler.apply(text: old, assumed: style.current,
                               target: Array(repeating: Optional(base), count: oldUnits))
        }
        Keys.backspace(old.count)
        Keys.type(new)
        style.styler.apply(text: new, assumed: Array(repeating: base, count: model.count), target: model.map { Optional($0) })
        if let last = model.last {
            style.styler.continueTyping(base: base, lastCharacterItalic: last)
        }
        style.current = model
        return true
    }

    private func performTap(typed: String, current: Conversion?, mode: String, italicize: Bool) {
        guard engine.ready else {
            NSSound.beep()
            finish(buffer: nil, last: current)
            return
        }

        // 1. Tapping again right after a conversion moves to the next stop of its cycle
        //    (spellings, italics-only stops, and finally the exact original).
        if var conversion = current, conversion.kind == .word, conversion.choices.count > 1 {
            let old = conversion.inserted
            conversion.index = (conversion.index + 1) % conversion.choices.count
            let new = conversion.inserted
            learn(conversion)
            guard replace(old: old, with: new, model: conversion.wanted, style: conversion.style) else {
                finish(buffer: nil, last: nil)
                return
            }
            finish(buffer: String(typed.dropLast(old.count)) + new, last: conversion)
            return
        }

        let bundle = Editors.frontmost()
        let surface = italicize ? Editors.surface(bundle: bundle) : .plain

        // 2. A word we watched being typed: replace it directly, no clipboard needed.
        //    (If the word starts at the very beginning of what we saw, more of it may sit
        //    before that point in the document, so we read it from the document instead.)
        if let token = Token.trailing(in: typed), token.start > 0 {
            let original = token.word + token.suffix
            let context = String(typed.dropLast(token.suffix.count))
            guard var conversion = makeConversion(prefix: "", word: token.word, suffix: token.suffix, mode: mode,
                                                  context: context, surface: surface) else {
                finish(buffer: nil, last: nil)
                return
            }
            if surface == .rich { conversion.style = StyleState.capture(bundle: bundle, original: original) }
            let new = conversion.inserted
            learn(conversion)
            guard replace(old: original, with: new, model: conversion.wanted, style: conversion.style) else {
                finish(buffer: nil, last: nil)
                return
            }
            finish(buffer: String(typed.dropLast(original.count)) + new, last: conversion)
            return
        }

        // 3. Read from the document via the clipboard (after a chord such as ⌃Space is released).
        Controller.waitForModifierRelease()
        let result = clipboardTap(mode: mode, bundle: bundle, surface: surface)
        finish(buffer: result.buffer, last: result.conversion)
    }

    /// Asks the engine for the word's cycle (spellings + KeyJaya's italics policy).
    private func makeConversion(prefix: String, word: String, suffix: String, mode: String,
                                context: String, surface: Surface) -> Conversion? {
        guard let plan = engine.requestObject(["word", word, mode, context, surface.rawValue]),
              let items = plan["choices"] as? [[String: Any]], !items.isEmpty,
              let first = plan["first"] as? Int, let origin = plan["origin"] as? Int,
              first >= 0, first < items.count else { return nil }
        let choices = items.map { $0["text"] as? String ?? "" }
        let spans = items.map { StyleSpan.parse($0["spans"]) }
        return Conversion(kind: .word, original: prefix + word + suffix, prefix: prefix, choices: choices,
                          spans: spans, origin: origin, index: first, suffix: suffix, style: nil)
    }

    private func clipboardTap(mode: String, bundle: String, surface: Surface) -> (buffer: String, conversion: Conversion?) {
        let saved = Clipboard.snapshot()
        var touched = false
        var ourCount = 0
        defer {
            if touched {
                usleep(150000)    // let the app finish pasting before we put the clipboard back
                if Clipboard.changeCount == ourCount { Clipboard.restore(saved) }
            }
        }

        // Word doesn't report its selection through Accessibility; ask Word itself (only when
        // italics are on, so plain conversions never need the Automation permission).
        let selection = bundle == Editors.word && surface == .rich
            ? WordScript.selectionLength() ?? AX.selectionLength()
            : AX.selectionLength()
        let mayHaveSelection = selection.map { $0 > 0 } ?? !Controller.lineCopyingApps.contains(bundle)
        Log.write("tap: clipboard path, selection \(selection.map(String.init) ?? "unknown") in \(bundle)")

        if mayHaveSelection, let selected = Clipboard.copySelection(), !selected.isEmpty {
            touched = true
            ourCount = Clipboard.changeCount
            return convertSelection(selected, mode: mode, bundle: bundle, surface: surface, ourCount: &ourCount)
        }

        // No selection: select the word before the caret and read it.
        Keys.press(Keys.left, flags: [.maskAlternate, .maskShift])
        usleep(30000)
        guard let grabbed = Clipboard.copySelection(), !grabbed.isEmpty else { return ("", nil) }
        touched = true
        ourCount = Clipboard.changeCount
        Keys.press(Keys.right)              // caret back right after the word
        usleep(20000)
        let characters = Array(grabbed)
        guard let token = Token.trailing(in: grabbed),
              var conversion = makeConversion(prefix: String(characters[..<token.start]), word: token.word,
                                              suffix: token.suffix, mode: mode,
                                              context: String(characters[..<(token.start + token.word.count)]),
                                              surface: surface) else {
            return ("", nil)
        }
        if surface == .rich { conversion.style = StyleState.capture(bundle: bundle, original: grabbed) }
        learn(conversion)
        guard replace(old: grabbed, with: conversion.inserted, model: conversion.wanted, style: conversion.style) else {
            return ("", nil)
        }
        return (conversion.inserted, conversion)
    }

    private func convertSelection(_ text: String, mode: String, bundle: String, surface: Surface,
                                  ourCount: inout Int) -> (buffer: String, conversion: Conversion?) {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        // Exactly one selected word (or abbreviation / verse reference): same as a typed word.
        if !trimmed.isEmpty, !trimmed.contains(where: { $0.isWhitespace }), let token = Token.trailing(in: text) {
            let prefix = String(Array(text)[..<token.start])
            if var conversion = makeConversion(prefix: prefix, word: token.word, suffix: token.suffix, mode: mode,
                                               context: prefix + token.word, surface: surface) {
                Keys.press(Keys.right)      // collapse to the end of the selection
                usleep(20000)
                if surface == .rich { conversion.style = StyleState.capture(bundle: bundle, original: text) }
                learn(conversion)
                guard replace(old: text, with: conversion.inserted, model: conversion.wanted, style: conversion.style) else {
                    return ("", nil)
                }
                return (conversion.inserted, conversion)
            }
        }

        // A passage: KeyJaya's passage policy (loanwords roman, names by context, titles...).
        let request: (String) -> [String] = { ["passage", mode, $0, surface.rawValue, ""] }
        if surface == .rich, bundle == Editors.word, let selected = WordScript.selection() {
            switch wordPassage(selected.text, request: request) {
            case .done?, .failed?: return ("", nil)
            case .unavailable?, nil: break
            }
        }
        convertPassage(text, request: request, bundle: bundle, surface: surface, atCaret: false, ourCount: &ourCount)
        return ("", nil)
    }

    /// Word with italics on: convert Word's own text (so offsets match its footnote and comment
    /// marks) and edit only what changes, never by pasting. nil: the engine had nothing.
    private func wordPassage(_ text: String, request: (String) -> [String]) -> WordScript.Outcome? {
        guard let result = engine.requestObject(request(text)),
              var converted = result["text"] as? String else { return nil }
        // The engine writes paragraph breaks as \n; Word stores them as returns.
        converted = String(converted.map { $0 == "\n" ? "\r" : $0 })
        let units = converted.utf16.count
        var target = [Bool?](repeating: nil, count: units)
        for span in StyleSpan.parse(result["spans"]) {
            let end = min(units, span.start + span.length)
            guard span.start >= 0, span.start < end else { continue }
            for unit in span.start..<end { target[unit] = span.italic }
        }
        let outcome = WordScript.replace(old: text, oldLength: nil, with: converted, target: target, base: false)
        Log.write("Word passage: \(outcome)")
        if outcome == .failed { NSSound.beep() }
        return outcome
    }

    /// Pastes the converted text over the selection (or at the caret), then applies the
    /// engine's italics with the app's own formatting method.
    private func convertPassage(_ text: String, request: (String) -> [String], bundle: String, surface: Surface,
                                atCaret: Bool, ourCount: inout Int) {
        guard let result = engine.requestObject(request(text)),
              let converted = result["text"] as? String else { return }
        let spans = StyleSpan.parse(result["spans"])
        let styler = surface == .rich && !spans.isEmpty ? Styler.detect(bundle: bundle) : nil
        if converted != text || atCaret || styler?.usesKeyboard == true {
            // Pasting plain text also gives the keyboard method a known starting style.
            Clipboard.set(converted)
            Keys.press(Keys.v, flags: .maskCommand)
            ourCount = Clipboard.changeCount
            usleep(150000)
        } else if styler != nil {
            Keys.press(Keys.right)          // unchanged text: style it in place
            usleep(20000)
        } else {
            return
        }
        if let styler = styler {
            let units = converted.utf16.count
            var target = [Bool?](repeating: nil, count: units)
            var force = [Bool](repeating: true, count: units)
            for span in spans {
                let end = min(units, span.start + span.length)
                guard span.start >= 0, span.start < end else { continue }
                for unit in span.start..<end {
                    target[unit] = span.italic
                    force[unit] = span.force
                }
            }
            let base = styler.base(beforeLast: units, graphemes: converted.count)
            styler.apply(text: converted, assumed: Array(repeating: base, count: units), target: target, force: force)
            if let last = target.last, let lastItalic = last {
                styler.continueTyping(base: base, lastCharacterItalic: lastItalic)
            }
        }
    }
}

func unicodeString(_ event: CGEvent) -> String {
    var length = 0
    var characters = [UniChar](repeating: 0, count: 16)
    event.keyboardGetUnicodeString(maxStringLength: 16, actualStringLength: &length, unicodeString: &characters)
    return String(utf16CodeUnits: characters, count: length)
}

let controller = Controller()

func tapCallback(proxy: CGEventTapProxy, type: CGEventType, event: CGEvent,
                 refcon: UnsafeMutableRawPointer?) -> Unmanaged<CGEvent>? {
    controller.handle(type: type, event: event)
}

// MARK: - Menu bar

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate {
    private var statusItem: NSStatusItem!
    private let engineLine = NSMenuItem(title: "Engine: starting…", action: nil, keyEquivalent: "")
    private let permissionLine = NSMenuItem(title: "⚠︎ Needs Accessibility permission…", action: nil, keyEquivalent: "")
    private let pauseItem = NSMenuItem(title: "Pause KeyJaya", action: nil, keyEquivalent: "")
    private let loginItem = NSMenuItem(title: "Start at Login", action: nil, keyEquivalent: "")
    private let italicsItem = NSMenuItem(title: "Auto-italicize conversions", action: nil, keyEquivalent: "")
    private let spellingItem = NSMenuItem(title: "Add converted words to the spelling dictionary", action: nil, keyEquivalent: "")
    private let autocorrectItem = NSMenuItem(title: "Autocorrect spelling (teh → the)", action: nil, keyEquivalent: "")
    private let contractionsItem = NSMenuItem(title: "Automatic contractions (dont → don’t)", action: nil, keyEquivalent: "")
    private let itransMenu = NSMenu()
    private let wordKeyLine = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    private let letterKeyLine = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    private var keysWindow: KeysWindow?
    private let encodingMenu = NSMenu()

    func applicationDidFinishLaunching(_ notification: Notification) {
        signal(SIGPIPE, SIG_IGN)
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        statusItem.button?.title = "की"
        statusItem.button?.toolTip = "KeyJaya"
        statusItem.menu = buildMenu()

        controller.engine.onStatus = { [weak self] status in
            DispatchQueue.main.async { self?.engineLine.title = status }
        }
        controller.engine.start()
        controller.pushOptions()

        startTapWhenAllowed()
        Onboarding.showIfNeeded()

        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didActivateApplicationNotification, object: nil, queue: .main) { _ in
            controller.forgetContext()
        }
        Log.write("KeyJaya \(appVersion) launched")
    }

    func applicationWillTerminate(_ notification: Notification) {
        controller.engine.stop()
    }

    private func startTapWhenAllowed() {
        if controller.startTap() {
            permissionLine.isHidden = true
            return
        }
        permissionLine.isHidden = false
        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { [weak self] in self?.startTapWhenAllowed() }
    }

    private func item(_ title: String, _ action: Selector) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        return item
    }

    private func buildMenu() -> NSMenu {
        let menu = NSMenu()
        menu.delegate = self
        let header = NSMenuItem(title: "KeyJaya \(appVersion)", action: nil, keyEquivalent: "")
        header.isEnabled = false
        engineLine.isEnabled = false
        permissionLine.target = self
        permissionLine.action = #selector(showWelcome)
        permissionLine.isHidden = true
        pauseItem.target = self
        pauseItem.action = #selector(togglePause)
        loginItem.target = self
        loginItem.action = #selector(toggleLogin)

        menu.addItem(header)
        menu.addItem(engineLine)
        menu.addItem(permissionLine)
        menu.addItem(.separator())
        menu.addItem(item("Quick Guide", #selector(showGuide)))
        menu.addItem(item("Welcome & Setup…", #selector(showWelcome)))
        menu.addItem(.separator())
        wordKeyLine.isEnabled = false
        letterKeyLine.isEnabled = false
        menu.addItem(wordKeyLine)
        menu.addItem(letterKeyLine)
        menu.addItem(item("Customize Keys…", #selector(customizeKeys)))
        menu.addItem(submenu("Encoding", encodingMenu))
        italicsItem.target = self
        italicsItem.action = #selector(toggleItalics)
        menu.addItem(italicsItem)
        spellingItem.target = self
        spellingItem.action = #selector(toggleSpelling)
        menu.addItem(spellingItem)
        autocorrectItem.target = self
        autocorrectItem.action = #selector(toggleAutocorrect)
        menu.addItem(autocorrectItem)
        contractionsItem.target = self
        contractionsItem.action = #selector(toggleContractions)
        menu.addItem(contractionsItem)
        menu.addItem(submenu("ITRANS key gives", itransMenu))
        menu.addItem(.separator())
        menu.addItem(item("Edit Abbreviations…", #selector(editAbbreviations)))
        menu.addItem(item("Reload Engine", #selector(reloadEngine)))
        menu.addItem(.separator())
        menu.addItem(pauseItem)
        menu.addItem(loginItem)
        menu.addItem(item("Accessibility Settings…", #selector(openAccessibility)))
        menu.addItem(.separator())
        let quit = NSMenuItem(title: "Quit KeyJaya", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        menu.addItem(quit)
        return menu
    }

    private func submenu(_ title: String, _ sub: NSMenu) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: nil, keyEquivalent: "")
        item.submenu = sub
        return item
    }

    private func choice(_ title: String, _ action: Selector, _ value: String, on: Bool) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        item.representedObject = value
        item.state = on ? .on : .off
        return item
    }

    private func refreshChoices() {
        let settings = controller.currentSettings
        wordKeyLine.title = "Word key: \(settings.wordKey.title)"
        letterKeyLine.title = "Letter key: \(settings.letterKey.title)"
        encodingMenu.removeAllItems()
        for encoding in Encoding.allCases {
            encodingMenu.addItem(choice(encoding.title, #selector(chooseEncoding(_:)), encoding.rawValue,
                                        on: settings.encoding == encoding))
        }
        let itransKey = settings.scriptKeys[.itrans]?.title ?? "ITRANS key"
        itransMenu.removeAllItems()
        itransMenu.addItem(choice("ITRANS  (kRShNa)", #selector(chooseItrans(_:)), "itrans", on: !settings.hindi))
        itransMenu.addItem(choice("Hindi Devanagari  (कृष्ण)", #selector(chooseItrans(_:)), "hindi", on: settings.hindi))
        itransMenu.items.forEach { $0.toolTip = "What \(itransKey) produces" }
        autocorrectItem.state = settings.autocorrect ? .on : .off
        contractionsItem.state = settings.contractions ? .on : .off
    }

    @objc private func chooseItrans(_ sender: NSMenuItem) {
        controller.setHindi(sender.representedObject as? String == "hindi")
    }

    @objc private func toggleAutocorrect() {
        let s = controller.currentSettings
        controller.setCorrections(autocorrect: !s.autocorrect, contractions: s.contractions)
    }

    @objc private func toggleContractions() {
        let s = controller.currentSettings
        controller.setCorrections(autocorrect: s.autocorrect, contractions: !s.contractions)
    }

    @objc private func customizeKeys() {
        if keysWindow == nil { keysWindow = KeysWindow() }
        keysWindow?.show()
    }

    @objc private func chooseEncoding(_ sender: NSMenuItem) {
        guard let raw = sender.representedObject as? String, let encoding = Encoding(rawValue: raw) else { return }
        controller.setEncoding(encoding)
        refreshChoices()
    }

    @objc private func toggleItalics() {
        controller.setItalicize(!controller.currentSettings.italicize)
    }

    @objc private func toggleSpelling() {
        controller.setLearnSpellings(!controller.currentSettings.learnSpellings)
    }

    func menuWillOpen(_ menu: NSMenu) {
        refreshChoices()
        italicsItem.state = controller.currentSettings.italicize ? .on : .off
        spellingItem.state = controller.currentSettings.learnSpellings ? .on : .off
        pauseItem.title = controller.isPaused ? "Resume KeyJaya" : "Pause KeyJaya"
        if #available(macOS 13.0, *) {
            loginItem.state = SMAppService.mainApp.status == .enabled ? .on : .off
        } else {
            loginItem.isHidden = true
        }
    }

    @objc private func togglePause() {
        let paused = !controller.isPaused
        controller.setPaused(paused)
        statusItem.button?.appearsDisabled = paused
    }

    @objc private func toggleLogin() {
        guard #available(macOS 13.0, *) else { return }
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
        } catch {
            alert("Couldn't change Start at Login", error.localizedDescription)
        }
    }

    @objc private func openAccessibility() {
        Permissions.openAccessibility()
    }

    @objc private func showWelcome() {
        Onboarding.show()
    }

    @objc private func editAbbreviations() {
        let textEdit = URL(fileURLWithPath: "/System/Applications/TextEdit.app")
        NSWorkspace.shared.open([EngineRoot.triggersFile], withApplicationAt: textEdit,
                                configuration: NSWorkspace.OpenConfiguration())
        alert("Editing abbreviations",
              "Add or change entries in the file that just opened, save it, then choose Reload Engine from the की menu.")
    }

    @objc private func reloadEngine() {
        controller.engine.restart()
        controller.pushOptions()
    }

    @objc private func showGuide() {
        let settings = controller.currentSettings
        let word = settings.wordKey.title
        let letter = settings.letterKey.title
        let sample = settings.encoding == .balaram ? "Kåñëa" : "Kṛṣṇa"
        let scripts = ScriptKey.allCases.map { "\(settings.scriptKeys[$0]?.title ?? "–")  \($0.title)" }.joined(separator: "\n  ")
        let letterTitle = String(letter.prefix(1)).uppercased() + String(letter.dropFirst())
        alert("KeyJaya quick guide", """
        Tap \(word) after a word:
          Krishna → \(sample)      tap again to cycle: raja → rājā → rāja → raja
          SP → Śrīla Prabhupāda      BG18.66 → the verse      BG18.66T → translation
          24 → twenty-four
        Select text, then tap \(word) to convert a whole passage.

        \(letterTitle) after a letter: a → ā,  s → ṣ → ś → s
        Backspace right after a conversion puts the original back.

        Auto-italicize (की menu): Sanskrit/Bengali terms become italic by BBT/BVT style —
          bhakti → bhakti (italic), then tap again for other spellings, last tap restores.
          Names (Kṛṣṇa) stay roman; in passages, guru/yoga/karma stay roman.

        Select text, then press an output key to convert it (nothing selected: the copied text
        is converted and inserted):
          \(scripts)

        A space after the word means "no target", so convert before typing the space.
        Change the keys (Customize Keys…) or switch Unicode / Balarama in the की menu.
        """)
    }

    private func alert(_ title: String, _ message: String) {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert()
        alert.messageText = title
        alert.informativeText = message
        alert.runModal()
    }
}

// MARK: - Customize Keys window

/// Click a box, then press the key you want. A modifier (Left Control, Right Option, Fn…)
/// tapped by itself, a single key such as ` or F5, or a shortcut such as ⌃Space all work.
final class KeysWindow: NSObject, NSWindowDelegate {
    private let window: NSWindow
    private var buttons: [(action: Controller.Action, button: NSButton)] = []
    private let message = NSTextField(wrappingLabelWithString: "")
    private var recording: Controller.Action?

    override init() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 480, height: 460),
                          styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        window.title = "KeyJaya: Customize Keys"
        window.isReleasedWhenClosed = false
        window.delegate = self

        let intro = NSTextField(wrappingLabelWithString:
            "Click a box, then press the key you want. Tap a modifier such as Left Control or Right Option by itself, press a single key such as ` or F5, or press a shortcut such as ⌃Space. Esc cancels.")
        let rows: [(Controller.Action, String)] = [
            (.word, "Word key (convert / cycle words):"),
            (.letter, "Letter key (diacritic on one letter):")]
            + ScriptKey.allCases.map { (.script($0), "Selection to \($0.title):") }
        var grid: [[NSView]] = []
        for (index, row) in rows.enumerated() {
            let button = NSButton(title: "", target: self, action: #selector(record(_:)))
            button.tag = index
            button.bezelStyle = .rounded
            button.widthAnchor.constraint(equalToConstant: 170).isActive = true
            buttons.append((row.0, button))
            grid.append([NSTextField(labelWithString: row.1), button])
        }
        let reset = NSButton(title: "Restore Defaults", target: self, action: #selector(restoreDefaults))
        message.textColor = .secondaryLabelColor

        let gridView = NSGridView(views: grid)
        gridView.rowSpacing = 8
        gridView.columnSpacing = 12
        let stack = NSStackView(views: [intro, gridView, message, reset])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 14
        stack.edgeInsets = NSEdgeInsets(top: 18, left: 20, bottom: 18, right: 20)
        stack.translatesAutoresizingMaskIntoConstraints = false
        intro.preferredMaxLayoutWidth = 440
        message.preferredMaxLayoutWidth = 440
        let content = NSView()
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            stack.topAnchor.constraint(equalTo: content.topAnchor),
            stack.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            content.widthAnchor.constraint(equalToConstant: 480)])
        window.contentView = content
        refresh()
    }

    func show() {
        refresh()
        message.stringValue = ""
        window.center()
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }

    private func refresh() {
        let settings = controller.currentSettings
        for (action, button) in buttons {
            if recording == action {
                button.title = "Press a key…"
                continue
            }
            switch action {
            case .word: button.title = settings.wordKey.title
            case .letter: button.title = settings.letterKey.title
            case .script(let key): button.title = settings.scriptKeys[key]?.title ?? "–"
            }
        }
    }

    @objc private func record(_ sender: NSButton) {
        guard sender.tag >= 0, sender.tag < buttons.count else { return }
        let action = buttons[sender.tag].action
        recording = action
        message.stringValue = "Waiting for a key… (Esc cancels)"
        refresh()
        controller.record(for: action) { [weak self] shortcut in
            guard let self = self else { return }
            self.recording = nil
            if let shortcut = shortcut {
                if let problem = controller.setShortcut(shortcut, for: action) {
                    self.message.stringValue = problem
                } else {
                    self.message.stringValue = "Saved: \(shortcut.title)"
                }
            } else {
                self.message.stringValue = "Cancelled."
            }
            self.refresh()
        }
    }

    @objc private func restoreDefaults() {
        controller.cancelRecording()
        recording = nil
        controller.restoreDefaultKeys()
        message.stringValue = "Restored: Left Control (tap), ` and ⌃. ⌃, ⌃/ ⌃\\ ⌃[ ⌃]."
        refresh()
    }

    func windowWillClose(_ notification: Notification) {
        controller.cancelRecording()
        recording = nil
    }
}

// MARK: - Permissions and first-launch welcome

enum Permissions {
    private static var promptedThisLaunch = false
    private static var explainedWord = false

    static func openAccessibility() {
        // The first time, let macOS add KeyJaya to the Accessibility list (its own prompt has
        // an "Open System Settings" button). After that, open the list directly.
        if !AXIsProcessTrusted() && !promptedThisLaunch {
            promptedThisLaunch = true
            let options = [kAXTrustedCheckOptionPrompt.takeUnretainedValue() as String: true] as CFDictionary
            _ = AXIsProcessTrustedWithOptions(options)
            return
        }
        Permissions.open("Privacy_Accessibility")
    }

    static func open(_ pane: String) {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?" + pane) {
            NSWorkspace.shared.open(url)
        }
    }

    /// Shown once per launch, only when Word refuses KeyJaya's italics request.
    static func explainWordAutomation() {
        guard !explainedWord else { return }
        explainedWord = true
        DispatchQueue.main.async {
            NSApp.activate(ignoringOtherApps: true)
            let alert = NSAlert()
            alert.messageText = "Allow KeyJaya to format text in Word"
            alert.informativeText = """
            KeyJaya sets italics in Microsoft Word through Automation, and macOS has blocked it.

            Open System Settings → Privacy & Security → Automation, find KeyJaya, and turn on Microsoft Word. Conversions still work without it, just without italics in Word.
            """
            alert.addButton(withTitle: "Open Automation Settings")
            alert.addButton(withTitle: "Not Now")
            if alert.runModal() == .alertFirstButtonReturn { Permissions.open("Privacy_Automation") }
        }
    }
}

final class Onboarding: NSObject, NSWindowDelegate {
    private static var current: Onboarding?
    private static let completedKey = "onboardingCompleted"

    /// First launch, or whenever KeyJaya can't read keys (e.g. after an update reset the approval).
    static func showIfNeeded() {
        if !UserDefaults.standard.bool(forKey: completedKey) || !AXIsProcessTrusted() { show() }
    }

    static func show() {
        if current == nil { current = Onboarding() }
        current?.present()
    }

    private let window: NSWindow
    private let status = NSTextField(labelWithString: "")
    private let grantButton = NSButton(title: "Open Accessibility Settings", target: nil, action: nil)
    private let loginBox = NSButton(checkboxWithTitle: "Start KeyJaya when I log in", target: nil, action: nil)
    private let tryText = NSTextField(wrappingLabelWithString: "")
    private var timer: Timer?

    private override init() {
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 520, height: 520),
                          styleMask: [.titled, .closable], backing: .buffered, defer: false)
        super.init()
        window.title = "Welcome to KeyJaya"
        window.isReleasedWhenClosed = false
        window.delegate = self

        let icon = NSImageView(image: NSApp.applicationIconImage ?? NSImage())
        icon.widthAnchor.constraint(equalToConstant: 56).isActive = true
        icon.heightAnchor.constraint(equalToConstant: 56).isActive = true
        let title = NSTextField(labelWithString: "Welcome to KeyJaya")
        title.font = .boldSystemFont(ofSize: 20)
        let subtitle = NSTextField(labelWithString: "Kṛṣṇa is in Ctrl.")
        subtitle.textColor = .secondaryLabelColor
        let titles = NSStackView(views: [title, subtitle])
        titles.orientation = .vertical
        titles.alignment = .leading
        titles.spacing = 2
        let header = NSStackView(views: [icon, titles])
        header.spacing = 14

        let menuBar = Onboarding.wrapping(
            "KeyJaya lives in the menu bar: look for की near the clock at the top right of your screen. Click it for settings, the Quick Guide and this window.")

        let step1 = Onboarding.heading("1. Allow KeyJaya to use the keyboard")
        let why = Onboarding.wrapping(
            "To convert a word, KeyJaya needs to see the keys you press and type the result. macOS asks you to approve that under Privacy & Security → Accessibility. KeyJaya does not save or send what you type.")
        grantButton.target = self
        grantButton.action = #selector(grant)
        grantButton.bezelStyle = .rounded
        let hint = Onboarding.wrapping(
            "Already switched on but still waiting? Switch KeyJaya off and on again. If that doesn't help (common after an update), select KeyJaya in the list, click –, then click the button above again.")
        hint.textColor = .secondaryLabelColor
        hint.font = .systemFont(ofSize: NSFont.smallSystemFontSize)

        let step2 = Onboarding.heading("2. Try it")
        loginBox.target = self
        loginBox.action = #selector(toggleLogin)
        let done = NSButton(title: "Done", target: self, action: #selector(finish))
        done.bezelStyle = .rounded
        done.keyEquivalent = "\r"

        let stack = NSStackView(views: [header, menuBar, step1, why, grantButton, status, hint,
                                        step2, tryText, loginBox, done])
        stack.orientation = .vertical
        stack.alignment = .leading
        stack.spacing = 10
        stack.setCustomSpacing(18, after: header)
        stack.setCustomSpacing(18, after: menuBar)
        stack.setCustomSpacing(18, after: hint)
        stack.setCustomSpacing(18, after: loginBox)
        stack.edgeInsets = NSEdgeInsets(top: 20, left: 24, bottom: 20, right: 24)
        stack.translatesAutoresizingMaskIntoConstraints = false
        for label in [menuBar, why, hint, tryText] { label.preferredMaxLayoutWidth = 472 }
        let content = NSView()
        content.addSubview(stack)
        NSLayoutConstraint.activate([
            stack.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            stack.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            stack.topAnchor.constraint(equalTo: content.topAnchor),
            stack.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            content.widthAnchor.constraint(equalToConstant: 520)])
        window.contentView = content
    }

    private static func heading(_ text: String) -> NSTextField {
        let label = NSTextField(labelWithString: text)
        label.font = .boldSystemFont(ofSize: 14)
        return label
    }

    private static func wrapping(_ text: String) -> NSTextField {
        NSTextField(wrappingLabelWithString: text)
    }

    private func present() {
        refresh()
        if timer == nil {
            let timer = Timer(timeInterval: 1, repeats: true) { [weak self] _ in self?.refresh() }
            RunLoop.main.add(timer, forMode: .common)
            self.timer = timer
        }
        window.center()
        NSApp.activate(ignoringOtherApps: true)
        window.makeKeyAndOrderFront(nil)
    }

    private func refresh() {
        let allowed = AXIsProcessTrusted()
        status.stringValue = allowed
            ? "✓ Allowed. KeyJaya is ready."
            : "Waiting for permission… turn on KeyJaya in the Accessibility list."
        status.textColor = allowed ? .systemGreen : .secondaryLabelColor
        grantButton.isEnabled = !allowed
        let key = controller.currentSettings.wordKey.title
        tryText.stringValue = "Open any app you type in, such as Notes, TextEdit or Word. Type Krishna, then tap \(key): it becomes Kṛṣṇa. Tap again to see other spellings; Backspace puts the original back."
        loginBox.state = SMAppService.mainApp.status == .enabled ? .on : .off
    }

    @objc private func grant() {
        Permissions.openAccessibility()
    }

    @objc private func toggleLogin() {
        do {
            if loginBox.state == .on {
                try SMAppService.mainApp.register()
            } else {
                try SMAppService.mainApp.unregister()
            }
        } catch {
            Log.write("login item change failed: \(error)")
        }
        refresh()
    }

    @objc private func finish() {
        window.close()
    }

    func windowWillClose(_ notification: Notification) {
        timer?.invalidate()
        timer = nil
        // Only finished once KeyJaya can actually work; otherwise it returns next launch.
        if AXIsProcessTrusted() { UserDefaults.standard.set(true, forKey: Onboarding.completedKey) }
    }
}

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
