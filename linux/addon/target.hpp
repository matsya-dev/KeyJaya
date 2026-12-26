#pragma once

#include <fcitx/surroundingtext.h>
#include <fcitx-utils/utf8.h>
#include <algorithm>
#include <optional>
#include <string>
#include <string_view>

namespace keyjaya {
// Fcitx positions are Unicode character offsets. Keep the exact UTF-8 text
// alongside them because a generated spelling need not have the source length.
struct Word {
    unsigned start;
    unsigned length;
    std::string text;
    bool operator==(const Word &) const = default;
};

inline bool asciiLetter(char c) {
    return (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z');
}

// Whitespace and common editorial punctuation can border Roman words.
// Treat ambiguous boundaries such as digits, underscores and adjacent
// non-ASCII letters as part of the token and leave that occurrence unchanged.
inline bool boundary(uint32_t c) {
    if (c < 128)
        return std::string_view(" \t\n\r.,;:!?()[]{}\"'/-").find(static_cast<char>(c))
               != std::string_view::npos;
    return c == 0x00a0 || (c >= 0x2000 && c <= 0x200a) ||
           (c >= 0x2010 && c <= 0x2015) || (c >= 0x2018 && c <= 0x201f) ||
           c == 0x2026 || c == 0x2028 || c == 0x2029 || c == 0x202f;
}

inline bool bounded(std::string_view text, size_t start, size_t end) {
    if (end < text.size() && !boundary(fcitx::utf8::getChar(text.substr(end)))) return false;
    if (!start) return true;
    size_t left = start - 1;
    while (left && (static_cast<unsigned char>(text[left]) & 0xc0) == 0x80) --left;
    return boundary(fcitx::utf8::getChar(text.substr(left, start - left)));
}

// Only use offsets from a valid SurroundingText (Fcitx validates the indices).
inline size_t byteOffset(std::string_view text, unsigned character) {
    return character == 0 ? 0 : static_cast<size_t>(
        fcitx::utf8::ncharByteLength(text.begin(), character));
}

template <class Predicate>
inline std::optional<Word> tokenAtCaret(const fcitx::SurroundingText &s, Predicate allowed) {
    if (!s.isValid() || s.cursor() != s.anchor()) return {};
    const std::string_view text(s.text());
    const size_t caret = byteOffset(text, s.cursor());
    size_t start = caret, end = caret;
    while (start && allowed(text[start - 1])) --start;
    while (end < text.size() && allowed(text[end])) ++end;
    if (start == end || !bounded(text, start, end)) return {};
    // The target contains only ASCII characters, so its byte and character lengths agree.
    return Word{s.cursor() - static_cast<unsigned>(caret - start),
                static_cast<unsigned>(end - start), std::string(text.substr(start, end - start))};
}

inline std::optional<Word> wordAtCaret(const fcitx::SurroundingText &s) {
    return tokenAtCaret(s, asciiLetter);
}

inline bool asciiAlnum(char c) { return asciiLetter(c) || (c >= '0' && c <= '9'); }

inline std::optional<Word> selectedRange(const fcitx::SurroundingText &s) {
    if (!s.isValid() || s.cursor() == s.anchor()) return {};
    const auto start = std::min(s.cursor(), s.anchor());
    const auto end = std::max(s.cursor(), s.anchor());
    return Word{start, end - start, s.selectedText()};
}

// Treat a reference (and a malformed reference such as BG1..1) as one
// candidate before considering its alphanumeric pieces as abbreviations.
// Include range punctuation so a tap targets the whole range, even if it is invalid.
inline bool scriptureLike(std::string_view text) {
    auto starts = [](std::string_view token, std::string_view prefix) {
        if (token.size() < prefix.size()) return false;
        for (size_t i = 0; i < prefix.size(); ++i) {
            char c = token[i];
            if (c >= 'a' && c <= 'z') c = static_cast<char>(c - 'a' + 'A');
            if (c != prefix[i]) return false;
        }
        return true;
    };
    for (std::string_view book : {"BG", "SB", "CC", "CB", "ISO", "BS", "NOI"}) {
        if (!starts(text, book)) continue;
        auto ref = text.substr(book.size());
        if (ref.empty()) return false; // e.g. BG alone is a factory abbreviation
        return (ref[0] >= '0' && ref[0] <= '9') || ref[0] == '.' ||
               starts(ref, "INV") ||
               ((book == "CC" || book == "CB") &&
                (starts(ref, "ADI") || starts(ref, "MADHYA") || starts(ref, "ANTYA")));
    }
    return false;
}

inline bool refChar(uint32_t c) {
    return (c < 128 && asciiAlnum(static_cast<char>(c))) ||
           c == '.' || c == '-' || c == 0x2011 || c == 0x2013;
}

inline std::optional<Word> scriptureAt(const fcitx::SurroundingText &s, unsigned position) {
    const std::string_view text(s.text());
    const size_t caret = byteOffset(text, position);
    size_t start = caret, end = caret;
    unsigned beginPos = position;
    while (start) {
        auto prev = start - 1;
        while (prev && (static_cast<unsigned char>(text[prev]) & 0xc0) == 0x80) --prev;
        if (!refChar(fcitx::utf8::getChar(text.substr(prev)))) break;
        start = prev;
        --beginPos;
    }
    while (end < text.size()) {
        const auto cp = fcitx::utf8::getChar(text.substr(end));
        if (!refChar(cp)) break;
        end += cp < 128 ? 1 : 3; // the only non-ASCII members are three-byte UTF-8 dashes
    }
    while (end > start && text[end - 1] == '.') --end; // sentence punctuation
    if (caret > end || start == end || !bounded(text, start, end)) return {};
    const auto token = text.substr(start, end - start);
    if (!scriptureLike(token)) return {};
    return Word{beginPos, static_cast<unsigned>(fcitx::utf8::length(token)), std::string(token)};
}

// Widen an intentional word tap to a whole compound only at its end. Treat
// numeric punctuation as part of the token so decimal or grouped input cannot
// accidentally spell out just one fragment.
inline std::optional<Word> editorialAtCaret(const fcitx::SurroundingText &s) {
    const std::string_view text(s.text());
    const size_t caret = byteOffset(text, s.cursor());
    auto separator = [](uint32_t cp) {
        return boundary(cp) && cp != '.' && cp != ',' && cp != ':' && cp != '/' &&
               cp != '-' && cp != 0x2011 && cp != 0x2013;
    };
    size_t start = caret, end = caret;
    unsigned position = s.cursor();
    while (start && caret - start <= 256) {
        auto prev = start - 1;
        while (prev && (static_cast<unsigned char>(text[prev]) & 0xc0) == 0x80) --prev;
        if (separator(fcitx::utf8::getChar(text.substr(prev)))) break;
        start = prev;
        --position;
    }
    while (end < text.size() && end - start <= 256) {
        if (separator(fcitx::utf8::getChar(text.substr(end)))) break;
        ++end;
        while (end < text.size() && (static_cast<unsigned char>(text[end]) & 0xc0) == 0x80) ++end;
    }
    if (end - start > 256) return {};
    while (end > start && (text[end-1] == '.' || text[end-1] == ',' || text[end-1] == ':')) --end;
    if (caret > end || start == end) return {};
    const auto token = text.substr(start, end - start);
    const bool numeric = token.front() >= '0' && token.front() <= '9';
    if (!numeric) {
        if (caret != end) return {};
        bool dashed = false, letter = false;
        for (size_t i = 0; i < token.size();) {
            if (asciiLetter(token[i])) { ++i; letter = true; continue; }
            const auto tail = token.substr(i);
            const size_t width = tail.starts_with('-') ? 1 : tail.starts_with("‑") || tail.starts_with("–") ? 3 : 0;
            if (!letter || !width) return {};
            i += width;
            dashed = true;
            letter = false;
        }
        if (!dashed || !letter) return {};
    }
    return Word{position, static_cast<unsigned>(fcitx::utf8::length(token)), std::string(token)};
}

inline std::optional<Word> targetAtCaret(const fcitx::SurroundingText &s) {
    if (!s.isValid()) return {};
    if (s.cursor() != s.anchor()) return selectedRange(s);
    if (auto ref = scriptureAt(s, s.cursor())) return ref;
    if (auto token = editorialAtCaret(s)) return token;
    auto word = tokenAtCaret(s, asciiAlnum);
    if (word && word->text.front() >= '0' && word->text.front() <= '9') return {};
    return word;
}

// Convert complete tokens that are wholly included in the selection. Inspect
// neighbors from the actual field, so selecting "Rama" in "Raman" cannot change it.
// Copy punctuation, spaces, unknown words and pre-existing Unicode verbatim.
template <class Preferred>
std::string convertSelection(const fcitx::SurroundingText &s, const Word &selection,
                             Preferred preferred) {
    if (!s.isValid() || s.cursor() == s.anchor()) return selection.text;
    const unsigned lo = std::min(s.cursor(), s.anchor());
    const unsigned hi = std::max(s.cursor(), s.anchor());
    if (lo != selection.start || hi - lo != selection.length) return selection.text;
    const std::string_view text(s.text());
    const size_t start = byteOffset(text, lo), end = byteOffset(text, hi);
    if (text.substr(start, end - start) != selection.text) return selection.text;
    std::string result;
    result.reserve(end - start);
    for (size_t i = start; i < end;) {
        if (!asciiLetter(text[i])) {
            result += text[i++];
            continue;
        }
        const auto first = i;
        while (i < end && asciiLetter(text[i])) ++i;
        auto token = text.substr(first, i - first);
        if (bounded(text, first, i)) {
            auto replacement = preferred(token);
            if (!replacement.empty()) {
                result += replacement;
                continue;
            }
        }
        result += token;
    }
    return result;
}

// After an IM commit, the toolkit places its caret at the end of the text.
// A passage may begin/end inside a word, so undo checks its exact bytes and
// position; a word cycle also rechecks the neighboring word boundaries.
inline bool rangeAtCaret(const fcitx::SurroundingText &s, const Word &word,
                         bool checkBoundaries = false) {
    if (!s.isValid() || s.cursor() != s.anchor() || s.cursor() < word.start ||
        s.cursor() - word.start != word.length) return false;
    const std::string_view text(s.text());
    const auto start = byteOffset(text, word.start), end = byteOffset(text, s.cursor());
    return text.substr(start, end - start) == word.text &&
           (!checkBoundaries || bounded(text, start, end));
}

inline bool atCaret(const fcitx::SurroundingText &s, const Word &word) {
    return rangeAtCaret(s, word, true);
}
} // namespace keyjaya
