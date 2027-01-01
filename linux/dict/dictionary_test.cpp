#include "dictionary.hpp"
#include "passage_encoding.hpp"
#include <iostream>
#include <initializer_list>
#include <utility>
#include <stdexcept>

int main(int argc, char **argv) {
    if (argc != 2 && argc != 3) return 2;
    if (argc == 3) {
        try {
            for (const auto &value : keyjaya::Dictionary(argv[1]).candidates(argv[2]))
                std::cout << value << '\n';
            return 0;
        } catch (const std::runtime_error &e) {
            std::cerr << e.what() << '\n';
            return 1;
        }
    }
    keyjaya::Dictionary dict(argv[1]);
    using Choices = std::vector<std::string>;
    auto check = [&](std::string_view input, Choices expected) {
        auto actual = dict.candidates(input);
        if (actual != expected) {
            std::cerr << "Unexpected dictionary choices for " << input << ":";
            for (const auto &value : actual) std::cerr << " [" << value << "]";
            std::cerr << "\n";
            return false;
        }
        return true;
    };
    // Rama has a duplicate case variant and Balarama spellings in the raw
    // cycle record. Neither should appear as an extra Unicode step.
    bool ok = check("Rama", {"Rāma", "Ramā", "Rāmā"});
    using keyjaya::convertPassageEncoding;
    using keyjaya::PassageEncoding;
    ok &= convertPassageEncoding("R\u0304\u0323 — e\u0301 ṃṁ", PassageEncoding::Legacy) == "È — e\u0301 àà";
    ok &= convertPassageEncoding("Kåñëa\nC\u0327re\u0301", PassageEncoding::Unicode) == "Kṛṣṇa\nŚrī";
    ok &= check("rama", {"rāma", "ramā", "rāmā"});
    ok &= check("RAMA", {"RĀMA", "RAMĀ", "RĀMĀ"});
    ok &= check("Krishna", {"Kṛṣṇa", "Kṛṣṇā"});
    ok &= check("raja", {"rāja", "rājā"});
    ok &= check("Raja", {"Rāja", "Rājā"});
    ok &= check("RAJA", {"RĀJA", "RĀJĀ"});
    // The raw cycle starts with śobhayā. For ordinary words the indexed
    // conversion winner takes priority over the recovered cycle order.
    ok &= check("shobhaya", {"śobhaya", "śobhayā", "śobhāya"});
    // A real lexicon record outside the curated vocabulary. The grammatical
    // table excludes an incomplete form in the raw cycle and adds a new one.
    ok &= check("Adhoksaja", {"Adhokṣaja", "Adhokṣajā"});
    ok &= check("mandala", {"maṇḍala", "maṇḍalā"});
    ok &= check("24th", {"twenty-fourth"});
    ok &= check("1,001", {"one thousand one"});
    ok &= check("0th", {"zeroth"});
    ok &= check("12rd", {"twelfth"}); // Windows recognizes any ordinal suffix.
    ok &= check("12,12", {});
    ok &= check("4.2", {});
    ok &= check("18446744073709551616", {});
    ok &= check("Bhagavad-gita", {"Bhagavad-gītā"});
    ok &= check("Vyasa-puja", {"Vyāsa-pūjā"});
    ok &= check("Vyasa‑puja", {"Vyāsa‑pūjā"});
    ok &= dict.correction("teh",true,false) == "the";
    ok &= dict.correction("teh",false,true).empty();
    ok &= dict.correction("Doesnt",false,true) == "Doesn’t";
    ok &= dict.correction("dont",true,false).empty();
    ok &= dict.correction("well",true,true).empty();
    ok &= dict.correction("ID",true,true).empty();
    ok &= !dict.italicWord("Krishna") && dict.italicWord("guru");
    ok &= check("the", {});  // A Sanskrit-looking entry exists, English guard wins.
    ok &= check("Brahman", {});
    ok &= check("zzqqzzunknown", {});
    ok &= check("abc123", {});
    ok &= dict.preferred("Govardhana") == "Govardhana"; // has alternatives
    ok &= dict.preferred("Rama") == "Rāma";
    ok &= dict.preferred("raja") == "rāja";
    ok &= dict.preferred("Raja") == "Rāja";
    ok &= dict.preferred("shobhaya") == "śobhaya";
    ok &= dict.preferred("the").empty();
    // Every generated Unicode expansion must be reachable by exact lookup.
    constexpr std::pair<std::string_view, std::string_view> shortcuts[] = {
#include "abbreviations.inc"
    };
    for (const auto &[key, expansion] : shortcuts) {
        if (dict.abbreviation(key) != expansion) {
            std::cerr << "Shortcut mismatch for " << key << '\n';
            ok = false;
        }
    }
    // Factory trigger lookup is by whole, case-sensitive key. Dates, literal
    // snippets and the plain/legacy encoding suffixes are separate features.
    for (const auto &[key, expansion] : std::initializer_list<std::pair<std::string, std::string>>{
            {"K", "Kṛṣṇa"}, {"SP", "Śrīla Prabhupāda"}, {"6G", "six Gosvāmīs"},
            {"4REGS", "four regulative principles"}, {"BB", "Bṛhad-bhāgavatāmṛta"},
            {"SSR", "The Science of Self-Realization"}, {"YS", "Your servant,"},
            {"k", ""}, {"XK", ""}, {"K2", ""}, {"K!", ""}, {"K>", ""}, {" K", ""},
            {"sp", ""}, {"Sp", ""}, {"SP!", ""}, {"SP>", ""}, {"SPI", ""},
            {"XSP", ""}, {"SP ki", ""}, {":date", ""}, {":shell", ""}, {"", ""}}) {
        if (dict.abbreviation(key) != expansion) {
            std::cerr << "Unexpected abbreviation result for " << key << '\n';
            ok = false;
        }
    }
    return ok ? 0 : 1;
}
