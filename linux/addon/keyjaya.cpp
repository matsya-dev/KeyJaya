#include "dictionary.hpp"
#include "passage_words.hpp"
#include "target.hpp"
#include "letters.hpp"
#include "qtselectionprotocol.hpp"
#include "terminalcompose.hpp"
#include "controls.hpp"
#include "legacy.hpp"
#include "wordfocus.hpp"
#include <fcitx/addonfactory.h>
#include <fcitx/addonmanager.h>
#include <fcitx/inputcontext.h>
#include <fcitx/inputpanel.h>
#include <fcitx/instance.h>
#include <fcitx-utils/standardpaths.h>

#include <algorithm>
#include <chrono>
#include <optional>
#include <utility>
#include <vector>

namespace {
using namespace fcitx;
using Clock = std::chrono::steady_clock;
using keyjaya::Word;
constexpr auto tapLimit = std::chrono::milliseconds(500);

bool canEdit(InputContext &ic) {
    const auto flags = ic.capabilityFlags();
    if (!ic.hasFocus() || !flags.test(CapabilityFlag::SurroundingText) ||
        flags.testAny(CapabilityFlags{CapabilityFlag::PasswordOrSensitive,
                                      CapabilityFlag::Disable, CapabilityFlag::Terminal}) ||
        !ic.inputPanel().preedit().empty() || !ic.inputPanel().clientPreedit().empty()) {
        return false;
    }
    const auto &s = ic.surroundingText();
    if (!s.isValid()) return false;
    // QTextEdit exposes only its current paragraph. fcitx5-qt converts an
    // anchor in another block using QString::left(), which reports the end of
    // this block for either a negative or oversized offset. Even two equal
    // end positions can therefore conceal a much larger native selection.
    if (flags.test(CapabilityFlag::Multiline) && s.text().find('\n') == std::string::npos &&
        keyjaya::byteOffset(s.text(), s.anchor()) == s.text().size()) {
        return ic.frontendName() == "dbus" &&
               flags.test(static_cast<CapabilityFlag>(keyjaya::verifiedQtSelection));
    }
    return true;
}

struct Target {
    Word range;
    unsigned cursor;
    unsigned anchor;

    bool selected() const { return cursor != anchor; }
    bool operator==(const Target &) const = default;
};

struct HeldShortcut {
    ICUUID context;
    Key key;
};

struct PendingTap {
    ICUUID context;
    Target target;
    Clock::time_point started;
};

// Keep a small sample on each side until the client acknowledges its commit.
// GtkTextView can shift the start of its surrounding-text window when a
// multi-paragraph selection collapses. Neither toolkit supplies document IDs
// for character positions inside that window.
struct Neighbors {
    std::string before;
    std::string after;

    static Neighbors around(const SurroundingText &s, const Word &range) {
        constexpr size_t limit = 48;
        const std::string_view text(s.text());
        const size_t start = keyjaya::byteOffset(text, range.start);
        const size_t before = std::min(start, limit);
        return {std::string(text.substr(start - before, before)),
                std::string(text.substr(start + range.text.size(), limit))};
    }
    bool corroborates(const Neighbors &other) const {
        const size_t left = std::min(before.size(), other.before.size());
        const size_t right = std::min(after.size(), other.after.size());
        return (left || right || (before.empty() && after.empty())) &&
               std::string_view(before).substr(before.size() - left) ==
                   std::string_view(other.before).substr(other.before.size() - left) &&
               std::string_view(after).substr(0, right) == std::string_view(other.after).substr(0, right);
    }
};

enum class EditKind { Word, Passage, Expansion, Letter, Encoding };

struct Edit {
    EditKind kind;
    ICUUID context;
    Target original;
    Word shown;
    // The word cycle includes the original spelling as its last choice.
    // A passage is converted once and carries only an undo record.
    std::vector<std::string> choices;
    size_t next = 0;
    std::optional<Target> replacing;
    std::optional<Neighbors> neighbors;
    size_t unchangedPrefixBytes = 0;
};

const KeyStates chordModifiers{KeyState::Shift, KeyState::Alt, KeyState::Mod5,
    KeyState::Super, KeyState::Super2, KeyState::Hyper, KeyState::Hyper2,
    KeyState::Meta, KeyState::MousePressed, KeyState::Repeat};

bool needsBoundaries(const Edit &edit) {
    return edit.kind == EditKind::Word || edit.kind == EditKind::Expansion;
}

bool shownAtCaret(const SurroundingText &s, const Edit &edit) {
    return keyjaya::rangeAtCaret(s, edit.shown, needsBoundaries(edit));
}

// Keep line and stanza breaks visible within the single paragraph exposed by
// some input modules. Reserve once so long ranges need no repeated shifting.
std::string scriptureForEditor(const std::string &text) {
    std::string result;
    result.reserve(text.size() + 2 * std::count(text.begin(), text.end(), '\n'));
    for (char c : text) {
        if (c == '\n') result += "\u2028";
        else result += c;
    }
    return result;
}

bool isTokenTarget(const SurroundingText &s, const Target &target) {
    if (!target.selected()) return true;  // tokenAtCaret already checked the boundaries
    const auto &word = target.range;
    if (word.text.find_first_of(" \t\r\n") != std::string::npos) return false;
    const auto start = keyjaya::byteOffset(s.text(), word.start);
    return keyjaya::bounded(s.text(), start, start + word.text.size());
}

// An empty result string reserves a scripture reference (or its selected
// fragment). For example, the BG trigger must never expand inside BG1.1.
std::optional<std::string> triggerExpansion(const SurroundingText &s, const Target &target,
                                            const keyjaya::Dictionary &dictionary, keyjaya::PersonalTriggers &personal,
                                            keyjaya::OutputMode mode) {
    const auto ref = keyjaya::scriptureAt(s, target.range.start);
    if (ref && ref->start <= target.range.start &&
        target.range.start + target.range.length <= ref->start + ref->length) {
        if (*ref != target.range) return std::string{};
        if (keyjaya::validTriggerName(ref->text)) {
            auto expansion = keyjaya::shortExpansion(ref->text, mode, personal, dictionary);
            if (!expansion.empty()) return expansion;
        }
        return keyjaya::encodePersonal(scriptureForEditor(dictionary.scripture(ref->text)), mode);
    }
    if (isTokenTarget(s, target)) {
        auto abbreviation = keyjaya::shortExpansion(target.range.text, mode, personal, dictionary);
        if (!abbreviation.empty()) return abbreviation;
    }
    return {};
}

bool targetMatches(const SurroundingText &s, const Target &target, bool letter = false) {
    if (!s.isValid() || s.cursor() != target.cursor || s.anchor() != target.anchor) return false;
    if (target.selected()) return keyjaya::selectedRange(s) == target.range;
    if (letter) return keyjaya::rangeAtCaret(s, target.range);
    // A generated spelling may contain diacritics. Its owned range can be
    // compared directly when the caret is at its end.
    return keyjaya::atCaret(s, target.range) || keyjaya::targetAtCaret(s) == target.range;
}

void replaceTarget(InputContext &ic, const Target &target, const std::string &replacement,
                   std::optional<unsigned> restoredCursor = {}) {
    if (!target.selected()) {
        // Fcitx offsets count Unicode scalars relative to the insertion point.
        ic.deleteSurroundingText(-static_cast<int>(target.cursor - target.range.start),
                                 target.range.length);
    }
    // Both toolkit modules replace an active native selection on commit.
    if (restoredCursor && ic.capabilityFlags().test(CapabilityFlag::CommitStringWithCursor)) {
        ic.commitStringWithCursor(replacement, *restoredCursor);
    } else {
        ic.commitString(replacement);
    }
}

class KeyJaya : public AddonInstance {
public:
    explicit KeyJaya(Instance *instance) {
        const auto path = StandardPaths::global().locate(StandardPathsType::PkgData,
                                                         "keyjaya/conversion.idx");
        try {
            if (!path.empty()) dictionary_.emplace(path.parent_path());
        } catch (const std::exception &e) {
            FCITX_ERROR() << "KeyJaya dictionary unavailable: " << e.what();
        }
        if (!dictionary_) {
            FCITX_WARN() << "KeyJaya conversions disabled: a complete word dictionary is required";
            return;
        }
        watchers_.push_back(instance->watchEvent<EventType::InputContextKeyEvent>(
            EventWatcherPhase::PreInputMethod, [this](KeyEvent &event) { onKey(event); }));
        for (auto type : {EventType::InputContextFocusOut, EventType::InputContextDestroyed,
                          EventType::InputContextReset, EventType::InputContextSwitchInputMethod,
                          EventType::InputContextCapabilityAboutToChange}) {
            watchers_.push_back(instance->watchEvent(type, EventWatcherPhase::PreInputMethod,
                [this](Event &event) {
                    auto &ic = *static_cast<InputContextEvent &>(event).inputContext();
                    terminal_.reset(ic, event.type() != EventType::InputContextDestroyed);
                    const auto &id = ic.uuid();
                    if (pending_ && pending_->context == id) pending_.reset();
                    if (edit_ && edit_->context == id) edit_.reset();
                    if (consumedBackspace_ == id) consumedBackspace_.reset();
                    if (consumedShortcut_ && consumedShortcut_->context == id) consumedShortcut_.reset();
                    if (rightCtrl_ == id) rightCtrl_.reset();
                }));
        }
        watchers_.push_back(instance->watchEvent<EventType::InputContextSurroundingTextUpdated>(
            EventWatcherPhase::PreInputMethod, [this](SurroundingTextUpdatedEvent &event) {
                auto &ic = *event.inputContext();
                const auto &s = ic.surroundingText();
                if (pending_ && pending_->context == ic.uuid() &&
                    (!canEdit(ic) || !targetMatches(s, pending_->target))) pending_.reset();
                if (!edit_ || edit_->context != ic.uuid()) return;
                if (canEdit(ic)) {
                    if (shownAtCaret(s, *edit_)) {
                        edit_->replacing.reset();
                        edit_->neighbors.reset();
                        return;
                    }
                    // GtkTextView can clip the beginning of a selection from
                    // its post-commit snapshot. If the omitted prefix was
                    // unchanged, undo only the suffix we can verify in full.
                    if (edit_->kind == EditKind::Encoding && edit_->neighbors &&
                        s.cursor() == s.anchor() && s.cursor() && s.cursor() < edit_->shown.length) {
                        const auto &shown = edit_->shown;
                        const auto skip = keyjaya::byteOffset(shown.text, shown.length - s.cursor());
                        Word tail{0, s.cursor(), shown.text.substr(skip)};
                        if (edit_->original.range.text.starts_with(std::string_view(shown.text).substr(0, skip)) &&
                            keyjaya::rangeAtCaret(s, tail) &&
                            edit_->neighbors->corroborates(Neighbors::around(s, tail))) {
                            edit_->shown = std::move(tail);
                            edit_->unchangedPrefixBytes = skip;
                            edit_->replacing.reset();
                            edit_->neighbors.reset();
                            return;
                        }
                    }
                    // Rebase once, only on the commit acknowledgement. Require
                    // the complete output immediately before the insertion point
                    // and matching context on the overlapping sides.
                    if (edit_->neighbors && s.cursor() == s.anchor() &&
                        s.cursor() >= edit_->shown.length) {
                        auto moved = edit_->shown;
                        moved.start = s.cursor() - moved.length;
                        if (keyjaya::rangeAtCaret(s, moved, needsBoundaries(*edit_)) &&
                            edit_->neighbors->corroborates(Neighbors::around(s, moved))) {
                            edit_->shown.start = moved.start;
                            edit_->replacing.reset();
                            edit_->neighbors.reset();
                            return;
                        }
                    }
                }
                // A client can report the old range and then the intermediate
                // deletion before acknowledging its new text and caret.
                if (canEdit(ic) && edit_->replacing && s.isValid() &&
                    (targetMatches(s, *edit_->replacing, edit_->kind == EditKind::Letter) ||
                     (s.cursor() == s.anchor() && s.cursor() == edit_->shown.start))) return;
                edit_.reset();
            }));
    }

private:
    bool undo(KeyEvent &event, InputContext &ic, bool encodingChord = false) {
        const auto &id = ic.uuid();
        if (!encodingChord && event.isRelease() && consumedBackspace_ == id) {
            consumedBackspace_.reset();
            event.filterAndAccept();
            return true;
        }
        if (event.isRelease() || !edit_ || edit_->context != id || !canEdit(ic) ||
            (!encodingChord && event.rawKey().states().test(KeyState::Ctrl)) ||
            event.rawKey().states().testAny(chordModifiers) ||
            std::string_view(edit_->original.range.text).substr(edit_->unchangedPrefixBytes) == edit_->shown.text ||
            !shownAtCaret(ic.surroundingText(), *edit_)) return false;

        auto edit = std::exchange(edit_, {});
        const auto end = edit->shown.start + edit->shown.length;
        std::optional<unsigned> position;
        if (!edit->original.selected() && edit->original.cursor <
            edit->original.range.start + edit->original.range.length) {
            position = edit->original.cursor - edit->original.range.start;
        }
        event.filterAndAccept();
        if (encodingChord) consumedShortcut_ = HeldShortcut{id, event.rawKey()};
        else consumedBackspace_ = id;
        replaceTarget(ic, Target{edit->shown, end, end}, edit->original.range.text.substr(edit->unchangedPrefixBytes), position);
        return true;
    }

    bool convert(InputContext &ic, const Target &target) {
        std::string replacement;
        if (!edit_) {
            if (!dictionary_) return false;
            std::vector<std::string> choices;
            const auto mode = controls_.get().mode;
            const bool diacritics = mode != keyjaya::OutputMode::Plain;
            auto kind = EditKind::Passage;
            try {
                if (auto value = triggerExpansion(ic.surroundingText(), target, *dictionary_, personal_, mode)) {
                    if (value->empty() || *value == target.range.text) return false;
                    replacement = std::move(*value);
                    kind = EditKind::Expansion;
                } else if (isTokenTarget(ic.surroundingText(), target) && (!target.selected() ||
                           std::all_of(target.range.text.begin(), target.range.text.end(), keyjaya::asciiAlnum))) {
                    choices = dictionary_->candidates(target.range.text, diacritics);
                    if (choices.empty()) return false;
                    if (mode == keyjaya::OutputMode::Balaram) for (auto &v : choices) v=keyjaya::toBalaram(v);
                    if (choices.front() != target.range.text) choices.push_back(target.range.text);
                    kind = EditKind::Word;
                } else {
                    kind = EditKind::Encoding;
                    const auto &s = ic.surroundingText();
                    const auto &text = s.text();
                    const auto begin = keyjaya::byteOffset(text, target.range.start);
                    const auto end = begin + target.range.text.size();
                    const auto destination = mode == keyjaya::OutputMode::Plain ? keyjaya::PassageMode::Plain :
                        mode == keyjaya::OutputMode::Balaram ? keyjaya::PassageMode::Legacy : keyjaya::PassageMode::Unicode;
                    personal_.refresh();
                    replacement = keyjaya::passageWords(target.range.text,
                        keyjaya::bounded(text, begin, text.size()), keyjaya::bounded(text, 0, end),
                        keyjaya::PassageMode::Auto, destination, *dictionary_, personal_.entries());
                    if (replacement == target.range.text) return false;
                }
            } catch (const std::exception &) {
                FCITX_ERROR() << "KeyJaya conversions disabled: invalid dictionary data";
                dictionary_.reset();
                return false;
            }
            edit_ = Edit{kind, ic.uuid(), target, target.range, std::move(choices), 0, {}, {}};
        }
        if (!edit_->choices.empty()) {
            replacement = edit_->choices[edit_->next];
            edit_->next = (edit_->next + 1) % edit_->choices.size();
            // An editorial first spelling can already be on screen. At its
            // end only the cycle advances. A redundant delete and commit can
            // race the next tap before a Wayland client reports the new state.
            if (replacement == target.range.text && !target.selected() &&
                target.cursor == target.range.start + target.range.length) return true;
        }
        edit_->replacing = target;
        if (target.selected()) {
            edit_->neighbors = Neighbors::around(ic.surroundingText(), target.range);
        }
        edit_->shown = {target.range.start, static_cast<unsigned>(utf8::length(replacement)), replacement};
        replaceTarget(ic, target, replacement);
        return true;
    }

    void correctCompletedWord(InputContext &ic) {
        const auto &ctl = controls_.get();
        if (!dictionary_ || (!ctl.spelling && !ctl.contractions) || !canEdit(ic) ||
            ic.capabilityFlags().testAny(CapabilityFlags{CapabilityFlag::Email, CapabilityFlag::Url, CapabilityFlag::NoSpellCheck})) return;
        const auto &s = ic.surroundingText();
        if (s.cursor() != s.anchor()) return;
        const std::string_view text(s.text());
        const auto end = keyjaya::byteOffset(text,s.cursor());
        if (end < text.size()) {
            const auto next = fcitx::utf8::getChar(text.substr(end));
            if (!keyjaya::boundary(next) || next=='/' || next=='-' || next==0x2011 || next==0x2013) return;
        }
        const auto window = text.substr(end > 128 ? end - 128 : 0, std::min(end,size_t{128}));
        const auto space = window.find_last_of(" \t\r\n");
        if (space == window.npos && window.size() == 128) return;
        auto token = window.substr(space == window.npos ? 0 : space+1);
        while (!token.empty()) {
            const auto cp = fcitx::utf8::getChar(token);
            if (cp != '(' && cp != '[' && cp != '"' && cp != '\'' && cp != 0x2018 && cp != 0x201c) break;
            token.remove_prefix(cp < 128 ? 1 : 3);
        }
        const auto whole = token;
        while (!token.empty()) {
            if (token.ends_with("”") || token.ends_with("’")) token.remove_suffix(3);
            else if (std::string_view(").,;:!?]\"'").find(token.back()) != token.npos) token.remove_suffix(1);
            else break;
        }
        if (token.empty()) return;
        auto correction = dictionary_->correction(token,ctl.spelling,ctl.contractions);
        if (correction.empty() || correction == token) return;
        const auto length = static_cast<unsigned>(fcitx::utf8::length(whole));
        Word range{s.cursor()-length,length,std::string(whole)};
        correction += whole.substr(token.size());
        replaceTarget(ic, Target{range,s.cursor(),s.anchor()},correction);
    }

    bool cycleLetter(KeyEvent &event, InputContext &ic) {
        const auto &id = ic.uuid();
        if (event.isRelease() || !canEdit(ic)) return false;
        const auto &s = ic.surroundingText();
        const auto letter = keyjaya::precedingLetter(s);
        if (!letter) return false;
        const auto replacement = keyjaya::cycleLetterMode(letter->text, controls_.get().mode == keyjaya::OutputMode::Balaram);
        if (replacement.empty()) return false;

        Target target{*letter, s.cursor(), s.anchor()};
        if (!edit_ || edit_->kind != EditKind::Letter || edit_->context != id ||
            !shownAtCaret(s, *edit_)) {
            edit_ = Edit{EditKind::Letter, id, target, *letter, {}, 0, {}, {}};
        }
        edit_->replacing = target;
        edit_->shown = {letter->start, 1, replacement};
        consumedShortcut_ = HeldShortcut{id,event.rawKey()};
        event.filterAndAccept();
        replaceTarget(ic, target, replacement);
        return true;
    }

    void onKey(KeyEvent &event) {
        if (controls_.refresh()) {
            pending_.reset(); edit_.reset(); rightCtrl_.reset();
            consumedShortcut_.reset(); consumedBackspace_.reset();
            terminal_.reset(*event.inputContext(),true);
        }
        const auto &ctl=controls_.get();
        if (ctl.paused) return;
        if (dictionary_) {
            try {
                if (terminal_.handle(event, *dictionary_, ctl, personal_)) return;
            } catch (const std::exception &) {
                terminal_.reset(*event.inputContext(), true);
                FCITX_ERROR() << "KeyJaya conversions disabled: invalid dictionary data";
                dictionary_.reset();
                return;
            }
        }
        const auto key = event.rawKey();
        const auto old = std::exchange(pending_, {});
        auto &ic = *event.inputContext();
        const auto &id = ic.uuid();
        const auto binding = keyjaya::shortcutFor(key);
        const bool letterKey = binding == ctl.letterKey;
        const bool wordKey = binding == ctl.wordKey;
        const bool tapWord = keyjaya::ctrlTap(ctl.wordKey);
        // Delegate only the keys owned by the Word extension while both its
        // editor and its current Chromium window still confirm focus.
        const auto sym = event.key().sym();
        const bool delimiter = sym == FcitxKey_space || sym == FcitxKey_Tab || sym == FcitxKey_Return ||
            sym == FcitxKey_comma || sym == FcitxKey_period || sym == FcitxKey_semicolon ||
            sym == FcitxKey_colon || sym == FcitxKey_exclam || sym == FcitxKey_question;
        const bool wordGesture = (delimiter && (ctl.spelling || ctl.contractions)) || letterKey || wordKey || key.sym() == FcitxKey_F8 || key.sym() == FcitxKey_Control_L ||
                                 key.sym() == FcitxKey_Control_R || key.sym() == FcitxKey_BackSpace;
        if (wordGesture && ic.hasFocus() && !ic.capabilityFlags().testAny(
                CapabilityFlags{CapabilityFlag::PasswordOrSensitive, CapabilityFlag::Disable, CapabilityFlag::Terminal}) &&
            keyjaya::plausibleWordClient(ic.program(), ic.frontendName()) &&
            keyjaya::focusedWordEditor(std::getenv("XDG_RUNTIME_DIR"))) {
            if (edit_ && edit_->context == id) edit_.reset();
            if (consumedShortcut_ && consumedShortcut_->context == id) consumedShortcut_.reset();
            if (consumedBackspace_ == id) consumedBackspace_.reset();
            if (rightCtrl_ == id) rightCtrl_.reset();
            return;
        }
        if (consumedShortcut_ && consumedShortcut_->context == id &&
            keyjaya::sameShortcutKey(consumedShortcut_->key.code(), key.code(), consumedShortcut_->key.sym() == key.sym())) {
            if (event.isRelease() || key.states().test(KeyState::Repeat)) {
                if (event.isRelease()) consumedShortcut_.reset();
                event.filterAndAccept();
                return;
            }
            // A fresh down means the old release was lost. Process this key
            // normally, including when it is a different symbol or modifier.
            consumedShortcut_.reset();
        }
        // GtkTextView records deletion of a multiline selection and its IM
        // insertion separately. Restore the exact selection in one shortcut.
        if (!wordKey && !letterKey && binding == "Ctrl+Z" && edit_ && edit_->kind == EditKind::Encoding &&
            edit_->original.range.text.find('\n') != std::string::npos && undo(event, ic, true)) return;
        if (!letterKey && !wordKey && delimiter && !event.isRelease() &&
            !key.states().testAny(KeyStates{KeyState::Ctrl,KeyState::Alt,KeyState::Super,KeyState::Meta,KeyState::Mod5,KeyState::Repeat}) &&
            (!key.states().test(KeyState::Shift) || sym == FcitxKey_colon || sym == FcitxKey_exclam || sym == FcitxKey_question))
            correctCompletedWord(ic);
        if (letterKey && !key.states().test(KeyState::Repeat) && ctl.mode != keyjaya::OutputMode::Plain && cycleLetter(event, ic)) return;
        if (key.sym() == FcitxKey_BackSpace && undo(event, ic)) return;
        if (tapWord && key.sym() == ctl.otherCtrl()) {
            if (event.isRelease()) rightCtrl_.reset();
            else rightCtrl_ = id;
        }
        if (!wordKey || (tapWord && rightCtrl_ == id) || key.states().test(KeyState::Repeat) || !canEdit(ic)) {
            if (key.isModifier()) return;
            edit_.reset();
            return;
        }

        // A chord already handled the press. Its final Ctrl release must
        // preserve that conversion's cycle and Backspace undo.
        if (tapWord && event.isRelease() && !old) return;
        std::optional<Word> range;
        const auto &s = ic.surroundingText();
        if (edit_ && edit_->kind == EditKind::Word && edit_->context == id && shownAtCaret(s, *edit_)) {
            range = edit_->shown;
        } else {
            if (!(tapWord && !event.isRelease() && edit_ && edit_->kind == EditKind::Encoding))
                edit_.reset();
            range = keyjaya::targetAtCaret(s);
        }
        if (!range) return;
        Target target{std::move(*range), s.cursor(), s.anchor()};
        if (!tapWord) {
            if (!event.isRelease() && convert(ic,target)) {
                consumedShortcut_ = HeldShortcut{id,key};
                event.filterAndAccept();
            }
            return;
        }
        if (!event.isRelease()) {
            if (!old) pending_ = PendingTap{id, std::move(target), Clock::now()};
            return;
        }
        if (!old || old->context != id || old->target != target ||
            Clock::now() - old->started > tapLimit) {
            edit_.reset();
            return;
        }
        if (edit_ && edit_->kind == EditKind::Encoding) edit_.reset();
        convert(ic, target);
    }
    keyjaya::ControlReader controls_;
    keyjaya::PersonalTriggers personal_;
    keyjaya::TerminalCompose terminal_;
    std::optional<keyjaya::Dictionary> dictionary_;
    std::optional<Edit> edit_;
    std::optional<PendingTap> pending_;
    std::optional<ICUUID> rightCtrl_;
    std::optional<ICUUID> consumedBackspace_;
    std::optional<HeldShortcut> consumedShortcut_;
    std::vector<std::unique_ptr<HandlerTableEntry<EventHandler>>> watchers_;
};

class KeyJayaFactory : public AddonFactory {
    AddonInstance *create(AddonManager *manager) override {
        return new KeyJaya(manager->instance());
    }
};
} // namespace

FCITX_ADDON_FACTORY_V2(keyjaya, KeyJayaFactory)
