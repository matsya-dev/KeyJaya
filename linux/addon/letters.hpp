#pragma once

#include "target.hpp"
#include <array>

// Unicode rows from KeyJaya 1.9.11, src/SingleLetters.cs (original MIT notice
// in data/notices/LICENSE). Case is preserved even when cycling wraps.
namespace keyjaya {
// Layouts may report a different keysym on release if Shift changed while
// the key was held. Prefer the physical keycode whenever both events have one.
inline bool sameShortcutKey(int pressedCode, int code, bool sameSymbol) {
    return pressedCode && code ? pressedCode == code : sameSymbol;
}

inline std::string nextLetter(std::string_view letter) {
    constexpr std::array<std::u32string_view, 22> rows = {
        U"aā", U"iī", U"uū", U"rṛṝ", U"lḷḹ", U"nṇṅñ", U"sṣś", U"tṭ", U"dḍ", U"hḥ", U"mṃṁ",
        U"AĀ", U"IĪ", U"UŪ", U"RṚṜ", U"LḶḸ", U"NṆṄÑ", U"SṢŚ", U"TṬ", U"DḌ", U"HḤ", U"MṂṀ"
    };
    if (letter.empty()) return {};
    const auto scalar = fcitx::utf8::getChar(letter);
    if (!fcitx::utf8::isValidChar(scalar) || fcitx::utf8::UCS4ToUTF8(scalar) != letter) return {};
    for (auto row : rows) {
        const auto index = row.find(scalar);
        if (index != row.npos) return fcitx::utf8::UCS4ToUTF8(row[(index + 1) % row.size()]);
    }
    return {};
}

inline std::optional<Word> precedingLetter(const fcitx::SurroundingText &s) {
    if (!s.isValid() || !s.cursor() || s.cursor() != s.anchor()) return {};
    const auto end = byteOffset(s.text(), s.cursor());
    auto start = end - 1;
    while (start && (static_cast<unsigned char>(s.text()[start]) & 0xc0) == 0x80) --start;
    return Word{s.cursor() - 1, 1, s.text().substr(start, end - start)};
}
} // namespace keyjaya
