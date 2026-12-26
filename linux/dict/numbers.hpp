#pragma once
#include <charconv>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>

namespace keyjaya {
inline std::string spellNumber(std::string_view input) {
    if (input.empty() || input.size() > 96 || input.front() < '0' || input.front() > '9') return {};
    auto digits = input;
    bool ordinal = false;
    for (auto suffix : {"st", "nd", "rd", "th"}) {
        if (digits.ends_with(suffix)) {
            digits.remove_suffix(2);
            ordinal = true;
            break;
        }
    }
    std::string raw;
    size_t group = 0;
    bool grouped = false;
    for (char c : digits) {
        if (c == ',') {
            if (!group || group > 3 || (grouped && group != 3)) return {};
            group = 0;
            grouped = true;
        } else if (c >= '0' && c <= '9') {
            raw += c;
            ++group;
        } else return {};
    }
    if (grouped && group != 3) return {};
    uint64_t value = 0;
    if (std::from_chars(raw.data(), raw.data() + raw.size(), value).ec != std::errc{}) return {};
    static constexpr const char *small[] = {"zero","one","two","three","four","five","six","seven","eight","nine","ten","eleven","twelve","thirteen","fourteen","fifteen","sixteen","seventeen","eighteen","nineteen"};
    static constexpr const char *tens[] = {"","","twenty","thirty","forty","fifty","sixty","seventy","eighty","ninety"};
    static constexpr const char *units[] = {"","thousand","million","billion","trillion","quadrillion","quintillion"};
    std::string out;
    for (int unit = 0; value; ++unit, value /= 1000) {
        unsigned n = value % 1000;
        if (!n) continue;
        std::string part;
        if (n >= 100) {
            part = std::string(small[n / 100]) + " hundred";
            n %= 100;
            if (n) part += ' ';
        }
        if (n >= 20) {
            part += tens[n / 10];
            if (n % 10) part += std::string("-") + small[n % 10];
        } else if (n) part += small[n];
        if (unit) part += std::string(" ") + units[unit];
        out = part + (out.empty() ? "" : " " + out);
    }
    if (out.empty()) out = "zero";
    if (!ordinal) return out;
    const auto start = out.find_last_of(" -") + 1;
    const auto last = out.substr(start);
    for (auto [word, ending] : {std::pair{"one","first"},{"two","second"},{"three","third"},
                                {"five","fifth"},{"eight","eighth"},{"nine","ninth"},{"twelve","twelfth"}})
        if (last == word) return out.substr(0,start) + ending;
    if (last.ends_with('y')) return out.substr(0,out.size()-1) + "ieth";
    return out + "th";
}
}
