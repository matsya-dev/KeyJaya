#pragma once

#include "dictionary.hpp"
#include "letters.hpp"
#include "controls.hpp"
#include "legacy.hpp"
#include <fcitx/event.h>
#include <fcitx/inputcontext.h>
#include <fcitx/inputpanel.h>
#include <chrono>
#include <set>
#include <utility>

namespace keyjaya {
namespace bash { bool route(char action, bool ghostty); }

// Bash can edit its own Readline buffer. Other terminal applications can use
// the explicit draft, which owns its text until the user accepts it.
class TerminalCompose {
    using Clock = std::chrono::steady_clock;
    using IC = fcitx::InputContext;
    using KF = fcitx::KeyState;
    static constexpr size_t maxBytes = 3000; // below Wayland's string size limit

    struct Change {
        size_t start;
        std::string original;
        std::vector<std::string> choices;
        size_t next = 0;
        bool letter = false;
    };
    struct Draft {
        std::string text;
        std::optional<Change> change;
        std::optional<Clock::time_point> ctrl;
        bool rightCtrl = false;
        bool full = false;
    };
    std::optional<fcitx::ICUUID> context_;
    std::optional<Draft> draft_;
    std::optional<Clock::time_point> promptCtrl_;
    std::optional<fcitx::ICUUID> otherCtrlDown_;
    std::optional<fcitx::ICUUID> editedPrompt_;
    // Swallow the releases and repeats of keys we consumed, including the
    // finishing Return. Passing a second Return could run a shell command.
    std::set<uint32_t> swallowed_;

    bool editPrompt(const IC &ic, char action) {
        const bool continuing = editedPrompt_ == ic.uuid();
        if (action == 'U' && !continuing) return false;
        // Lowercase starts a fresh cycle after a focus or settings change.
        const char request = (continuing || action == 'U') ? action : (action == 'W' ? 'w' : 'l');
        const bool applied = bash::route(request, !ic.capabilityFlags().test(fcitx::CapabilityFlag::Terminal));
        if (applied && action != 'U') editedPrompt_ = ic.uuid();
        else editedPrompt_.reset();
        return applied;
    }

    static bool eligible(IC &ic) {
        using Flag = fcitx::CapabilityFlag;
        auto flags = ic.capabilityFlags();
        return ic.hasFocus() && flags.test(Flag::Terminal) &&
               flags.test(Flag::Preedit) && ic.isPreeditEnabled() &&
               !flags.testAny(fcitx::CapabilityFlags{Flag::PasswordOrSensitive, Flag::Disable});
    }

    void display(IC &ic) const {
        fcitx::Text preedit;
        if (draft_) {
            // Never let focus changes implicitly commit any part of this draft.
            auto shown = draft_->text.empty() ? "[KeyJaya]" : draft_->text;
            if (draft_->full) shown += " [KeyJaya: limit reached]";
            preedit = fcitx::Text(shown,
                                  {fcitx::TextFormatFlag::Underline, fcitx::TextFormatFlag::DontCommit});
            preedit.setCursor(static_cast<int>(shown.size()));
        }
        ic.inputPanel().setClientPreedit(preedit);
        ic.updatePreedit();
    }

    static bool printable(std::string_view text) {
        if (text.empty() || !fcitx::utf8::validate(text)) return false;
        for (auto i = text.begin(); i != text.end();) {
            uint32_t c;
            i = fcitx::utf8::getNextChar(i, text.end(), &c);
            if (c < 0x20 || (c >= 0x7f && c <= 0x9f) || c == 0x2028 || c == 0x2029) return false;
        }
        return true;
    }
    static size_t lastScalar(const std::string &s) {
        auto i = s.size() - 1;
        while (i && (static_cast<unsigned char>(s[i]) & 0xc0) == 0x80) --i;
        return i;
    }
    static bool convert(Draft &d, const Dictionary &dictionary, OutputMode mode, PersonalTriggers &personal) {
        if (!d.change || d.change->choices.empty()) {
            const auto cursor = static_cast<unsigned>(fcitx::utf8::length(d.text));
            fcitx::SurroundingText s;
            s.setText(d.text, cursor, cursor);
            const auto token = tokenAtCaret(s, asciiAlnum);
            const auto ref = scriptureAt(s, cursor);
            if (!token || (ref && *ref != *token)) return false;
            auto choices = terminalChoices(token->text, dictionary, personal, mode, !ref);
            if (choices.empty()) return false;
            d.change = Change{d.text.size() - token->text.size(), token->text, std::move(choices)};
        }
        auto &ch = *d.change;
        const auto &value = ch.choices[ch.next];
        d.full = ch.start + value.size() > maxBytes;
        if (!d.full && printable(value)) {
            d.text.replace(ch.start, std::string::npos, value);
            ch.next = (ch.next + 1) % ch.choices.size();
            return true;
        }
        return false;
    }

public:
    void reset(IC &ic, bool notify) {
        if (otherCtrlDown_ == ic.uuid()) otherCtrlDown_.reset();
        if (editedPrompt_ == ic.uuid()) editedPrompt_.reset();
        if (context_ != ic.uuid()) return;
        promptCtrl_.reset();
        bool wasComposing = draft_.has_value();
        draft_.reset();
        swallowed_.clear();
        context_.reset();
        if (wasComposing && notify) display(ic);
    }

    bool handle(fcitx::KeyEvent &event, const Dictionary &dictionary, const ControlSettings &ctl, PersonalTriggers &personal) {
        auto &ic = *event.inputContext();
        const auto key = event.rawKey();
        const auto sym = key.sym();
        const auto states = key.states();
        const auto physical = key.code() ? static_cast<uint32_t>(key.code()) :
                                           static_cast<uint32_t>(sym) | (1U << 31);
        auto consume = [&] {
            if (!event.isRelease()) swallowed_.insert(physical);
            event.filterAndAccept();
            return true;
        };
        if (context_ == ic.uuid() && swallowed_.contains(physical)) {
            if (event.isRelease() || states.test(KF::Repeat)) {
                if (event.isRelease()) swallowed_.erase(physical);
                if (draft_) draft_->ctrl.reset();
                event.filterAndAccept();
                return true;
            }
            swallowed_.erase(physical);  // fresh press after a lost release
        }
        const fcitx::KeyStates meta{KF::Alt, KF::Super, KF::Super2, KF::Hyper, KF::Hyper2,
                                     KF::Meta, KF::Mod5, KF::MousePressed};
        const bool activation = (sym == FcitxKey_j || sym == FcitxKey_J) &&
                                states.test(KF::Ctrl) && states.test(KF::Shift) &&
                                !states.testAny(meta);
        if (!draft_) {
            const auto tap = std::exchange(promptCtrl_, {});
            // Ghostty's GTK input context can report a normal field with an
            // empty program name. Only its focused, registered window can
            // acknowledge the edit on the separate Ghostty socket.
            const bool gtkPrompt = ic.hasFocus() && ic.frontendName() == "dbus" &&
                (ic.program().empty() || ic.program() == "ghostty" || ic.program() == "com.mitchellh.ghostty" ||
                 ic.program() == "org.omarchy.codex") &&
                !ic.surroundingText().isValid() &&
                !ic.capabilityFlags().testAny(fcitx::CapabilityFlags{
                    fcitx::CapabilityFlag::Terminal, fcitx::CapabilityFlag::PasswordOrSensitive, fcitx::CapabilityFlag::Disable});
            if ((eligible(ic) || gtkPrompt) && ic.inputPanel().clientPreedit().empty() && ic.inputPanel().preedit().empty()) {
                const auto binding = shortcutFor(key);
                if (sym == ctl.otherCtrl()) {
                    if (event.isRelease()) otherCtrlDown_.reset();
                    else otherCtrlDown_ = ic.uuid();
                }
                if (ctrlTap(ctl.wordKey) && binding == ctl.wordKey) {
                    if (otherCtrlDown_ == ic.uuid()) return false;
                    if (!event.isRelease() && !tap && !states.test(KF::Repeat) && swallowed_.empty()) {
                        context_ = ic.uuid();
                        promptCtrl_ = Clock::now();
                    } else if (event.isRelease() && context_ == ic.uuid() && tap &&
                               Clock::now() - *tap <= std::chrono::milliseconds(500)) {
                        editPrompt(ic, 'W');
                    }
                    return false;
                }
                if (!event.isRelease() && !states.test(KF::Repeat)) {
                    char action = 0;
                    if (binding == ctl.wordKey) action = 'W';
                    else if (binding == ctl.letterKey && ctl.mode != OutputMode::Plain) action = 'L';
                    else if (binding == "Backspace") action = 'U';
                    if (action && editPrompt(ic, action)) {
                        context_ = ic.uuid();
                        return consume();
                    }
                }
                // The terminal may still be drawing the last key when the next
                // gesture arrives. End the cycle as soon as ordinary input leaves
                // Fcitx. Function keys may be consumed by Foot itself.
                if (!event.isRelease() && !key.isModifier() &&
                    !(sym >= FcitxKey_F1 && sym <= FcitxKey_F35)) {
                    editedPrompt_.reset();
                }
            }
            if (event.isRelease() || states.test(KF::Repeat) || !activation || !eligible(ic) ||
                !ic.inputPanel().clientPreedit().empty() || !ic.inputPanel().preedit().empty()) return false;
            if (context_ != ic.uuid()) swallowed_.clear();
            context_ = ic.uuid();
            editedPrompt_.reset();
            draft_.emplace();
            display(ic);
            return consume();
        }
        if (context_ != ic.uuid()) return false;
        if (!eligible(ic)) { reset(ic, true); return false; }
        Draft &d = *draft_;
        const auto tap = std::exchange(d.ctrl, {});
        const auto binding = shortcutFor(key);
        const bool tapWord = ctrlTap(ctl.wordKey);
        if (tapWord && sym == ctl.otherCtrl()) d.rightCtrl = !event.isRelease();
        if (tapWord && binding == ctl.wordKey && !d.rightCtrl) {
            if (!event.isRelease() && !states.test(KF::Repeat) && !tap && swallowed_.empty()) d.ctrl = Clock::now();
            if (event.isRelease() && tap && Clock::now() - *tap <= std::chrono::milliseconds(500)) {
                convert(d, dictionary, ctl.mode, personal);
                display(ic);
            }
            // Keep modifier state and shortcuts intact for the client.
            return false;
        }
        if (event.isRelease() || key.isModifier()) return false;
        if (binding == ctl.wordKey && !states.test(KF::Repeat) && convert(d,dictionary,ctl.mode,personal)) {
            display(ic);
            return consume();
        }
        if (ctl.mode != OutputMode::Plain && binding == ctl.letterKey && !d.text.empty()) {
            const auto start = lastScalar(d.text);
            const auto last = d.text.substr(start);
            const auto replacement = cycleLetterMode(last, ctl.mode == OutputMode::Balaram);
            if (!replacement.empty() && start + replacement.size() <= maxBytes) {
                if (!d.change || !d.change->letter) d.change = Change{start, last, {}, 0, true};
                d.full = false;
                d.text.replace(start, std::string::npos, replacement);
                display(ic);
                return consume();
            }
        }
        if (activation || (sym == FcitxKey_Escape && !states.testAny(meta) && !states.test(KF::Ctrl))) {
            draft_.reset();
            display(ic);
            return consume();
        }
        if (states.test(KF::Ctrl) || states.testAny(meta)) {
            // Ctrl+C, clipboard, and other terminal shortcuts retain their effect.
            draft_.reset();
            display(ic);
            return false;
        }
        if ((sym == FcitxKey_Return || sym == FcitxKey_KP_Enter) && !states.test(KF::Shift)) {
            auto result = std::move(d.text);
            draft_.reset();
            display(ic);
            if (!result.empty()) ic.commitString(result);
            return consume();
        }
        if (sym == FcitxKey_BackSpace && !states.test(KF::Shift)) {
            d.full = false;
            if (d.change) {
                d.text.replace(d.change->start, std::string::npos, d.change->original);
                d.change.reset();
            } else if (!d.text.empty()) d.text.erase(lastScalar(d.text));
        } else {
            auto character = fcitx::Key::keySymToUTF8(sym);
            if (!printable(character)) {
                draft_.reset(); display(ic); return false;
            }
            d.full = d.text.size() + character.size() > maxBytes;
            if (!d.full) {
                d.text += character;
                d.change.reset();
            }
        }
        display(ic);
        return consume();
    }
};
} // namespace keyjaya
