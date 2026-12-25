#pragma once
#include "letters.hpp"
#include "controls.hpp"
#include "dictionary.hpp"
#include "triggers.hpp"
#include <algorithm>
#include <iterator>
#include <utility>

namespace keyjaya {
inline std::string toBalaram(std::string_view word) {
    constexpr std::u32string_view uni=U"āīūṛṝḷḹṅñṭḍṇśṣḥṁṃĀĪŪṚṜḶḸṄÑṬḌṆŚṢḤṀṂ";
    constexpr std::u32string_view leg=U"äéüåèÿýìïöòëçñùààÄÉÜÅÈßÝÌÏÖÒËÇÑÙÀÀ";
    static_assert(uni.size()==leg.size());
    std::string result;
    for(auto it=word.begin();it!=word.end();) {
        uint32_t c; it=fcitx::utf8::getNextChar(it,word.end(),&c);
        auto i=uni.find(c); result+=fcitx::utf8::UCS4ToUTF8(i==uni.npos ? c : leg[i]);
    }
    return result;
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
