#include "target.hpp"

#include <iostream>

int main() {
    struct Example {
        const char *text;
        unsigned int caret;
        unsigned int anchor;
        const char *expected;
        unsigned int start = 0;
    };
    const Example cases[] = {
        {"Krishna", 7, 7, "Krishna"},
        {"Krishna Krishna", 7, 7, "Krishna"},
        {"Śrī-Krishna!", 11, 11, "Krishna", 4},
        {"🙏 Krishna", 9, 9, "Krishna", 2},
        {"Hare Krishna.", 12, 12, "Krishna", 5},
        {"Hare Krishna.", 13, 13, nullptr},
        {"Krishna", 7, 0, nullptr},
        {"Krishna", 0, 7, nullptr},
        {"Krishna", 6, 6, "Krishna"},
        {"Krishna", 0, 0, "Krishna"},
        {"Hare Krishna!", 5, 5, "Krishna", 5},
        {"Śrī-Krishna!", 6, 6, "Krishna", 4},
        {"Krishna", 8, 8, nullptr},
        {"Krishnas", 7, 7, "Krishnas"},
        {"śKrishna", 8, 8, nullptr},
        {"Krishnaś", 7, 7, nullptr},
        {"_Krishna", 8, 8, nullptr},
        {"1Krishna", 8, 8, nullptr},
        {"Kṛṣṇa", 5, 5, nullptr},
        {"", 0, 0, nullptr},
        {"‘Rama’", 5, 5, "Rama", 1},
        {"x rama", 6, 6, "rama", 2},
        {"[sastra]", 7, 7, "sastra", 1},
        {"Rama2", 4, 4, nullptr}
    };
    fcitx::SurroundingText context;
    if (keyjaya::wordAtCaret(context)) return 1;
    for (const auto &example : cases) {
        context.setText(example.text, example.caret, example.anchor);
        const auto word = keyjaya::wordAtCaret(context);
        if (word.has_value() != (example.expected != nullptr) ||
            (word && (word->text != example.expected || word->start != example.start ||
                      word->length != word->text.size() ||
                      example.caret < word->start || example.caret > word->start + word->length))) {
            std::cerr << "Failed for " << example.text << " at "
                      << example.caret << ", anchor " << example.anchor << '\n';
            return 1;
        }
    }
    for (const Example &example : std::initializer_list<Example>{
            {"“1,042nd”",4,4,"1,042nd",1}, {"(Vyasa‑puja).",11,11,"Vyasa‑puja",1},
            {"Vyasa-puja.",8,8,"puja",6}, {"Śrī-Krishna!",11,11,"Krishna",4}, {"3.14",1,1,"3.14"}, {"1/2",3,3,"1/2"}}) {
        context.setText(example.text,example.caret,example.anchor);
        auto word = keyjaya::targetAtCaret(context);
        if (!word || word->text != example.expected || word->start != example.start) return 1;
    }
    // A bare Ctrl resolves the same reference at every character, including
    // periods. Leave the final sentence period outside the owned range.
    for (std::string token : {"BG1.1", "bg1.1t", "CCMadhya1.2", "ISOINV",
                              "BG1.1-3", "BG1.1VT", "BG1.1-1.3T", "bg1.1–3vt",
                              "BG1.1VTR", "BG1.1-3VTR", "bg1.1–1.3vtr", "ISOINVr",
                              "SB1.1.1‑1.3V", "BG1..1", "SB1.2.3X", "BG1.1--3"}) {
        const auto length = static_cast<unsigned>(fcitx::utf8::length(token));
        for (unsigned pos = 2; pos <= 2 + length; ++pos) {
            context.setText("Ś " + token + ". Next", pos, pos);
            if (keyjaya::targetAtCaret(context) != keyjaya::Word{2, length, token}) {
                std::cerr << "Wrong scripture span in " << token << " at " << pos << '\n';
                return 1;
            }
        }
    }
    context.setText("BG.", 2, 2);
    if (keyjaya::scriptureAt(context, 2) ||
        keyjaya::targetAtCaret(context) != keyjaya::Word{0, 2, "BG"}) return 1;
    context.setText("XBG1.1", 3, 3);
    if (keyjaya::scriptureAt(context, 3)) return 1;
    // Owned cycle choices can include diacritics or spaces. Reuse requires
    // the exact observed span, caret, and an empty selection in the client.
    keyjaya::Word rendered{2, 5, "Kṛṣṇa"};
    context.setText("🙏 Kṛṣṇa.", 7, 7);
    if (!keyjaya::atCaret(context, rendered)) return 1;
    context.setText("🙏xKṛṣṇa.", 7, 7);
    if (keyjaya::atCaret(context, rendered)) return 1;
    context.setText("🙏 Kṛṣṇax", 7, 7);
    if (keyjaya::atCaret(context, rendered)) return 1;
    context.setText("🙏 Kṛṣṇa.", 7, 2);
    if (keyjaya::atCaret(context, rendered)) return 1;
    context.setText("x Rāma Rāma", 11, 11);
    if (keyjaya::atCaret(context, {2, 4, "Rāma"})) return 1;
    if (!keyjaya::atCaret(context, {2, 9, "Rāma Rāma"})) return 1;

    // Both orientations of a selection use the same exact range. A lookup is
    // allowed only on whole bounded words, including at the selection edges.
    struct Passage {
        std::string prefix, selected, suffix, expected;
    };
    for (const auto &test : {
        Passage{"🙏 ", "Rama,  Krishna! 24th — Kṛṣṇa.", " untouched", "Rāma,  Kṛṣṇa! 24th — Kṛṣṇa."},
        Passage{"Śrī ", "Rama", ".", "Rāma"},
        Passage{"x", "Rama Rama", "n", "Rama Rama"},
        Passage{"x", "Rama: Krishna; Rama", "n", "Rama: Kṛṣṇa; Rama"},
        Passage{"", "Ramá? 2Rama Krishna_1 ŚrīKrishna", "", "Ramá? 2Rama Krishna_1 ŚrīKrishna"},
        Passage{"", "unknown\tRama\nKrishna", "", "unknown\tRāma\nKṛṣṇa"},
        Passage{"", "123…", "", "123…"}
    }) {
        auto count = [](const std::string &t) { return static_cast<unsigned>(fcitx::utf8::length(t)); };
        const unsigned lo = count(test.prefix), hi = lo + count(test.selected);
        for (bool forward : {true, false}) {
            context.setText(test.prefix + test.selected + test.suffix,
                            forward ? hi : lo, forward ? lo : hi);
            const auto range = keyjaya::targetAtCaret(context);
            if (!range || *range != keyjaya::Word{lo, hi - lo, test.selected}) {
                std::cerr << "Wrong selection range in: " << test.selected << '\n';
                return 1;
            }
            const auto converted = keyjaya::convertSelection(context, *range,
                [](std::string_view token) -> std::string {
                    if (token == "Rama") return "Rāma";
                    if (token == "Krishna") return "Kṛṣṇa";
                    return {};
                });
            if (converted != test.expected) {
                std::cerr << "Wrong selection conversion: " << converted << '\n';
                return 1;
            }
        }
    }
    context.setText("xfa Rāma bey", 11, 11);
    // The selection "fa Rama be" included pieces of both neighboring words.
    // Its replacement can still be checked exactly prior to Backspace undo.
    if (!keyjaya::rangeAtCaret(context, {1, 10, "fa Rāma be"}) ||
        keyjaya::atCaret(context, {1, 10, "fa Rāma be"})) return 1;
}
