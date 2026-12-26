#pragma once

#include <fcitx-utils/key.h>
#include <string>
#include <string_view>

namespace keyjaya {
inline bool ctrlTap(std::string_view binding) {
    return binding == "ControlLeft" || binding == "ControlRight";
}

struct NamedKey { fcitx::KeySym sym; std::string_view name; };
inline constexpr NamedKey namedKeys[] = {
    {FcitxKey_grave,"Backquote"}, {FcitxKey_plus,"Plus"}, {FcitxKey_space,"Space"},
    {FcitxKey_Insert,"Insert"}, {FcitxKey_Delete,"Delete"}, {FcitxKey_Home,"Home"},
    {FcitxKey_End,"End"}, {FcitxKey_Page_Up,"PageUp"}, {FcitxKey_Page_Down,"PageDown"},
    {FcitxKey_Left,"ArrowLeft"}, {FcitxKey_Right,"ArrowRight"}, {FcitxKey_Up,"ArrowUp"},
    {FcitxKey_Down,"ArrowDown"}, {FcitxKey_Tab,"Tab"}, {FcitxKey_ISO_Left_Tab,"Tab"},
    {FcitxKey_Return,"Enter"}, {FcitxKey_KP_Enter,"Enter"}, {FcitxKey_BackSpace,"Backspace"}
};

inline bool validShortcut(std::string_view binding, bool word) {
    if (ctrlTap(binding)) return word;
    if (binding == "Ctrl+C" || binding == "Ctrl+Shift+J" || binding == "Backspace" || binding == "Enter")
        return false;
    for (std::string_view prefix : {"Ctrl+","Alt+","Shift+","Super+"}) {
        if (binding.substr(0,prefix.size()) == prefix) binding.remove_prefix(prefix.size());
    }
    if (binding.size() == 1) {
        char c = binding.front();
        return c >= '!' && c <= '~' && !(c >= 'a' && c <= 'z') && c != '+' && c != '`';
    }
    for (auto key : namedKeys) if (key.name == binding) return true;
    if (binding.size() < 2 || binding.size() > 3 || binding[0] != 'F') return false;
    for (int i = 1; i <= 24; ++i) if (binding == "F" + std::to_string(i)) return true;
    return false;
}

// Use the logical key symbol, so custom layouts and virtual keyboards agree
// with Chromium's KeyboardEvent.key even when their hardware keycodes differ.
inline std::string shortcutFor(fcitx::Key key) {
    using State = fcitx::KeyState;
    auto mods = key.states();
    if (mods.testAny(fcitx::KeyStates{State::Mod5,State::Hyper,State::Hyper2,State::MousePressed})) return {};
    auto sym = key.sym();
    if (sym == FcitxKey_Control_L || sym == FcitxKey_Control_R) {
        if (mods.testAny(fcitx::KeyStates{State::Alt,State::Shift,State::Super,State::Super2,State::Meta})) return {};
        return sym == FcitxKey_Control_L ? "ControlLeft" : "ControlRight";
    }
    std::string name;
    for (auto k : namedKeys) if (sym == k.sym) {name = k.name; break;}
    if (sym >= FcitxKey_F1 && sym <= FcitxKey_F24) name = "F" + std::to_string(sym - FcitxKey_F1 + 1);
    if (name.empty()) {
        auto c = fcitx::Key::keySymToUnicode(sym);
        if (c < '!' || c > '~') return {};
        name = static_cast<char>(c >= 'a' && c <= 'z' ? c - 'a' + 'A' : c);
    }
    std::string binding;
    if (mods.test(State::Ctrl)) binding += "Ctrl+";
    if (mods.test(State::Alt)) binding += "Alt+";
    if (mods.test(State::Shift)) binding += "Shift+";
    if (mods.testAny(fcitx::KeyStates{State::Super,State::Super2,State::Meta})) binding += "Super+";
    return binding + name;
}
}
