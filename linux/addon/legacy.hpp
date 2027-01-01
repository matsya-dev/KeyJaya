#pragma once
#include "letters.hpp"
#include "passage_encoding.hpp"
#include "controls.hpp"
#include "dictionary.hpp"
#include "triggers.hpp"
#include <algorithm>
#include <iterator>
#include <utility>

namespace keyjaya {
inline std::string toBalaram(std::string_view word) {
    return convertPassageEncoding(word, PassageEncoding::Legacy);
}
inline std::string legacyTrigger(std::string_view key, std::string_view unicode) {
    static constexpr std::pair<std::string_view,std::string_view> pairs[]={
#include "../dict/balaram.inc"
    };
    auto it=std::lower_bound(std::begin(pairs),std::end(pairs),key,[](auto p,auto s){return p.first<s;});
    return it!=std::end(pairs) && it->first==key ? std::string(it->second) : toBalaram(unicode);
}
inline std::string encodePersonal(std::string_view unicode, OutputMode mode) {
    if (mode == OutputMode::Plain) return withoutDiacritics(unicode);
    if (mode == OutputMode::Balaram) return toBalaram(unicode);
    return std::string(unicode);
}
inline std::string shortExpansion(std::string_view key, OutputMode mode,
                                  PersonalTriggers &personal, const Dictionary &dictionary) {
    personal.refresh();
    const auto own = personal.entries().find(key);
    if (own != personal.entries().end()) return encodePersonal(own->second, mode);
    auto unicode = dictionary.abbreviation(key);
    if (unicode.empty()) return {};
    if (mode == OutputMode::Balaram) return legacyTrigger(key, unicode);
    return mode == OutputMode::Plain ? withoutDiacritics(unicode) : unicode;
}
inline std::vector<std::string> terminalChoices(std::string_view word, const Dictionary &dictionary,
                                                PersonalTriggers &personal, OutputMode mode, bool allowWord) {
    auto expansion = shortExpansion(word, mode, personal, dictionary);
    if (!expansion.empty()) return {std::move(expansion)};
    if (!allowWord) return {};
    auto choices = dictionary.candidates(word, mode != OutputMode::Plain);
    if (choices.empty()) return {};
    if (mode == OutputMode::Balaram) {
        for (auto &choice : choices) choice = toBalaram(choice);
    }
    if (choices.front() != word) choices.emplace_back(word);
    return choices;
}
inline std::string cycleLetterMode(std::string_view value, bool legacy) {
    if (!legacy) return nextLetter(value);
    constexpr std::u32string_view rows[] = {U"aä",U"ié",U"uü",U"råè",U"lÿý",U"nëìï",U"sñç",U"tö",U"dò",U"hù",U"mà",
                                             U"AÄ",U"IÉ",U"UÜ",U"RÅÈ",U"LßÝ",U"NËÌÏ",U"SÑÇ",U"TÖ",U"DÒ",U"HÙ",U"MÀ"};
    if(value.empty())return {};
    const auto c=fcitx::utf8::getChar(value);
    if(!fcitx::utf8::isValidChar(c) || fcitx::utf8::UCS4ToUTF8(c)!=value) return {};
    for(auto row:rows) if(auto i=row.find(c); i!=row.npos) return fcitx::utf8::UCS4ToUTF8(row[(i+1)%row.size()]);
    auto converted=toBalaram(value);return converted!=value ? converted : std::string{};
}
}
