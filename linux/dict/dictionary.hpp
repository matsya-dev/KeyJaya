#pragma once

#include <filesystem>
#include <memory>
#include <string>
#include <string_view>
#include <vector>

namespace keyjaya {
std::string withoutDiacritics(std::string_view text);

class Dictionary {
public:
    // The files remain immutable for the lifetime of this object.
    explicit Dictionary(const std::filesystem::path &directory);
    ~Dictionary();

    // Exact, case-sensitive Unicode expansion of a complete factory Ctrl trigger.
    // Empty means the caller should continue with normal word conversion.
    std::string abbreviation(std::string_view token) const;

    // Resolve verses, translations, ranges and citations from the bundled
    // Look up a verse, translation or range in the local scripture pack.
    std::string scripture(std::string_view token) const;

    std::string correction(std::string_view input, bool spelling, bool contractions) const;
    bool italicWord(std::string_view input) const;

    // Canonical passage spelling, even if unchanged. Empty means leave it alone.
    std::string preferred(std::string_view input) const;

    // Unicode replacements for one plain Roman word. The caller owns the
    // final step that restores the user's exact original spelling.
    std::vector<std::string> candidates(std::string_view input, bool diacritics = true) const;
private:
    struct Impl;
    std::unique_ptr<const Impl> impl_;
};
} // namespace keyjaya
