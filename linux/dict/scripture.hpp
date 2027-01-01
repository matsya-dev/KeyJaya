#pragma once

#include <algorithm>
#include <array>
#include <charconv>
#include <functional>
#include <optional>
#include <string>
#include <string_view>
#include <iterator>
#include <vector>
#include <utility>
#include <glib.h>

namespace keyjaya::scripture_detail {

enum class Kind { Verse, Translation, Both };
enum class Part { Verse, Translation, Citation };
using OnPart = std::function<void(Part, size_t, const std::string &)>;

struct Reference {
    std::string book;
    std::vector<std::string> numbers;
    Kind kind;
    std::string citation;
};

// Split a one- to three-component number, preserving the digits as written.
// A qualified right endpoint must repeat the corresponding chapter/canto exactly.
inline std::vector<std::string_view> components(std::string_view number) {
    std::vector<std::string_view> parts;
    for (;;) {
        const size_t dot = number.find('.');
        const auto part = number.substr(0, dot);
        if (parts.size() == 3 || part.empty() || part.find_first_not_of("0123456789") != part.npos)
            return {};
        parts.push_back(part);
        if (dot == number.npos) return parts;
        number.remove_prefix(dot + 1);
    }
}

inline bool positiveInt(std::string_view digits, int &n) {
    const char *end = digits.data() + digits.size();
    const auto result = std::from_chars(digits.data(), end, n);
    return result.ec == std::errc{} && result.ptr == end && n > 0;
}

inline std::optional<Reference> parse(std::string_view token) {
    if (token.empty() || token.size() > 160) return {};
    std::string upper(token);
    for (auto &c : upper)
        if (c >= 'a' && c <= 'z') c = char(c - 'a' + 'A');

    std::string_view body(upper);
    struct Book { std::string_view code, title; };
    constexpr Book books[] = {
        {"BG", "Bhagavad-gītā"}, {"SB", "Śrīmad-Bhāgavatam"},
        {"CC", "Śrī Caitanya-caritāmṛta"}, {"CB", "Śrī Caitanya-bhāgavata"},
        {"ISO", "Śrī Īśopaniṣad"}, {"BS", "Brahma-saṁhitā"},
        {"NOI", "Nectar of Instruction"}
    };
    const auto book = std::find_if(std::begin(books), std::end(books),
        [&](const Book &b) { return body.starts_with(b.code); });
    if (book == std::end(books)) return {};
    body.remove_prefix(book->code.size());

    const bool cited = body.ends_with('R');
    if (cited) body.remove_suffix(1);
    Kind kind = Kind::Verse;
    // The V in the invocation key INV is part of its identifier.
    const size_t identifierEnd = body.starts_with("INV") ? 3 : 0;
    const auto tail = body.substr(identifierEnd);
    if (tail.ends_with("VT")) { kind = Kind::Both; body.remove_suffix(2); }
    else if (tail.ends_with("T")) { kind = Kind::Translation; body.remove_suffix(1); }
    else if (tail.ends_with("V")) body.remove_suffix(1);

    std::string number;
    if (book->code == "CC" || book->code == "CB") {
        constexpr std::array<std::string_view, 3> names{"ADI", "MADHYA", "ANTYA"};
        for (size_t i = 0; i < names.size(); ++i) {
            if (body.starts_with(names[i])) {
                number = std::to_string(i + 1) + ".";
                body.remove_prefix(names[i].size());
                break;
            }
        }
    }
    number += body;
    Reference ref{std::string(book->code), {}, kind, {}};
    // Upstream cites the normalized identifier (including INV or a numeric
    // CC/CB section), retaining range punctuation and written endpoint digits.
    if (cited) ref.citation = std::string(book->title) + " " + number;
    if (number == "INV") { ref.numbers.emplace_back(number); return ref; }
    const std::string_view full(number);
    const size_t dash = full.find_first_not_of("0123456789.");
    const auto left = full.substr(0, dash);
    const auto start = components(left);
    if (start.empty()) return {};
    if (dash == full.npos) { ref.numbers.emplace_back(left); return ref; }

    auto right = full.substr(dash);
    if (right.starts_with('-')) right.remove_prefix(1);
    else if (right.starts_with("\u2011") || right.starts_with("\u2013")) right.remove_prefix(3);
    else return {};
    const auto stop = components(right);
    if (stop.empty() || stop.size() > start.size() ||
        !std::equal(stop.begin(), stop.end() - 1, start.end() - stop.size())) return {};

    constexpr int maxVerses = 200; // Core.MaximumScriptureRange
    int first, last;
    if (!positiveInt(start.back(), first) || !positiveInt(stop.back(), last) ||
        last < first || last - first >= maxVerses) return {};

    const std::string prefix(left.substr(0, left.size() - start.back().size()));
    for (int n = first;; ++n) {
        ref.numbers.push_back(prefix + std::to_string(n));
        if (n == last) break; // last can be INT_MAX
    }
    return ref;
}

template <typename GetRecord>
std::string readPart(const std::string &book, const std::string &number,
                     bool translation, const GetRecord &get) {
    std::string key = book + number;
    if (book == "CB" && number.size() >= 3 && number[1] == '.' &&
        number[0] >= '1' && number[0] <= '3') {
        constexpr const char *names[] = {"Adi", "Madhya", "Antya"};
        key = book + names[number[0] - '1'] + number.substr(2);
    }
    const std::string_view suffix = translation ? "T>" : ">";
    auto probe = [&](const std::string &base) { return get(base + std::string(suffix)); };
    auto value = probe(key);
    if (value.empty() && book == "CB") {
        // Caitanya-bhagavata source records use inconsistent final-number widths.
        const size_t dot = key.rfind('.');
        if (dot != key.npos) {
            auto last = key.substr(dot + 1);
            const auto nonzero = last.find_first_not_of('0');
            last = nonzero == last.npos ? "0" : last.substr(nonzero);
            for (size_t width = 1; width <= 4 && value.empty(); ++width) {
                if (last.size() < width) last.insert(0, width - last.size(), '0');
                value = probe(key.substr(0, dot + 1) + last);
            }
        }
    }
    if (value.empty() || value.size() > 200000 || value.find('\0') != value.npos ||
        !g_utf8_validate(value.data(), value.size(), nullptr)) return {};
    // Core.ScriptureVerse omits the opening speaker cue from the verse only.
    if (!translation) {
        const auto newline = value.find('\n');
        auto first = value.substr(0, newline);
        if (first.ends_with('\r')) first.remove_suffix(1);
        if (first.ends_with("uvāca") || first.ends_with("uvaca") || first.ends_with("uväca")) {
            if (newline == value.npos) return {};
            value.remove_prefix(newline + 1);
        }
    }
    std::string result(value);
    // Render a Linux LF for every stored CRLF. Never flatten verse lines here.
    for (size_t i = 0; (i = result.find("\r\n", i)) != result.npos; ++i) result.erase(i, 1);
    constexpr std::string_view from = "Bhagavad-Gītā", to = "Bhagavad-gītā";
    for (size_t i = 0; (i = result.find(from, i)) != result.npos; i += to.size())
        result.replace(i, from.size(), to);
    return result;
}

// Build the complete result locally. Never return a partial range when a later
// verse or translation is absent. Hold one translation back so consecutive
// verses with the same translation can share it, as in upstream Core.Scripture.
template <typename GetPart>
std::string render(const Reference &ref, const GetPart &getPart, const OnPart &onPart = {}) {
    std::string result, pendingTranslation;
    size_t units = 0;
    const auto append = [&](const std::string &part, Part kind) {
        const size_t gap = result.empty() ? 0 : 2;
        // Core limits the combined passage to 200,000 UTF-16 code units.
        // readPart has already validated UTF-8. Each scalar uses one unit,
        // plus one for a four-byte UTF-8 sequence.
        units += gap;
        for (unsigned char c : part)
            units += ((c & 0xc0) != 0x80) + (c >= 0xf0);
        if (units > 200000) return false;
        if (gap) result += "\n\n";
        if (onPart) onPart(kind, result.size(), part);
        result += part;
        return true;
    };
    for (const auto &number : ref.numbers) {
        if (ref.kind != Kind::Verse) {
            auto translation = getPart(number, true);
            if (translation.empty()) return {};
            if (!pendingTranslation.empty() && translation != pendingTranslation &&
                !append(pendingTranslation, Part::Translation)) return {};
            pendingTranslation = std::move(translation);
        }
        if (ref.kind != Kind::Translation) {
            const auto verse = getPart(number, false);
            if (verse.empty() || !append(verse, Part::Verse)) return {};
        }
    }
    if (!pendingTranslation.empty() && !append(pendingTranslation, Part::Translation)) return {};
    if (!ref.citation.empty() && !append(ref.citation, Part::Citation)) return {};
    return result;
}

template <typename GetRecord>
std::string read(const Reference &ref, const GetRecord &get, const OnPart &onPart = {}) {
    return render(ref, [&](const std::string &number, bool translation) {
        return readPart(ref.book, number, translation, get);
    }, onPart);
}

} // namespace keyjaya::scripture_detail
