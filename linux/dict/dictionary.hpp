#pragma once

#include <cstddef>
#include <filesystem>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

namespace keyjaya {
std::string withoutDiacritics(std::string_view text);
struct ItalicRange { std::size_t begin, end; }; // UTF-8 byte offsets, exclusive end.

class Dictionary {
public:
    // The files remain immutable for the lifetime of this object.
    explicit Dictionary(const std::filesystem::path &directory);
    ~Dictionary();

    // Exact, case-sensitive Unicode expansion of a complete factory Ctrl trigger.
    // Empty means the caller should continue with normal word conversion.
    std::string abbreviation(std::string_view token) const;

    // Optional formatting refers to the exact text returned by the scripture pack.
    std::string scripture(std::string_view token, std::vector<ItalicRange> *italics = nullptr) const;

    std::string correction(std::string_view input, bool spelling, bool contractions) const;
    bool attestedSpelling(std::string_view word) const;
    bool italicWord(std::string_view input, bool individual = true) const;

    // Canonical passage spelling, even if unchanged. Empty means leave it alone.
    std::string preferred(std::string_view input) const;

    // Unicode replacements for one plain Roman word. The caller owns the
    // final step that restores the user's exact original spelling, unless it
    // is already the editorial first choice in the returned cycle.
    std::vector<std::string> candidates(std::string_view input, bool diacritics = true) const;
private:
    struct Impl;
    std::unique_ptr<const Impl> impl_;
};
} // namespace keyjaya
