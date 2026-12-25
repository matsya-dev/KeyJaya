#include "letters.hpp"
#include <iostream>

int main() {
    // Independent expected orders from the pinned Unicode settings. Check a
    // cycle starting at every position, including upper and accented inputs.
    constexpr std::u32string_view expected[] = {
        U"aā", U"iī", U"uū", U"rṛṝ", U"lḷḹ", U"nṇṅñ", U"sṣś", U"tṭ", U"dḍ", U"hḥ", U"mṃṁ",
        U"AĀ", U"IĪ", U"UŪ", U"RṚṜ", U"LḶḸ", U"NṆṄÑ", U"SṢŚ", U"TṬ", U"DḌ", U"HḤ", U"MṂṀ"
    };
    for (auto row : expected) {
        for (size_t i = 0; i < row.size(); ++i) {
            const auto value = fcitx::utf8::UCS4ToUTF8(row[i]);
            if (keyjaya::nextLetter(value) != fcitx::utf8::UCS4ToUTF8(row[(i + 1) % row.size()])) {
                std::cerr << "Incorrect backtick successor for " << value << '\n';
                return 1;
            }
        }
    }
    for (const auto *input : {"", "b", " ", "!", "aa", "ā", "🙏", "暗"}) {
        if (!keyjaya::nextLetter(input).empty()) return 1;
    }

    if (!keyjaya::sameShortcutKey(49, 49, false) || // Shift changed keysym
        keyjaya::sameShortcutKey(49, 50, true) ||   // another physical key
        !keyjaya::sameShortcutKey(0, 0, true) ||
        keyjaya::sameShortcutKey(0, 0, false)) return 1;

    fcitx::SurroundingText s;
    if (keyjaya::precedingLetter(s)) return 1;
    s.setText("🙏 śa", 3, 3);
    if (keyjaya::precedingLetter(s) != keyjaya::Word{2, 1, "ś"}) return 1;
    s.setCursor(0, 0);
    if (keyjaya::precedingLetter(s)) return 1;
    s.setCursor(3, 2);
    if (keyjaya::precedingLetter(s)) return 1;
    s.setText("before 4REGS. After", 9, 9);
    if (keyjaya::targetAtCaret(s) != keyjaya::Word{7, 5, "4REGS"}) return 1;
    s.setText("bad_4REGS", 9, 9);
    if (keyjaya::targetAtCaret(s)) return 1;
}
