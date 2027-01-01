#include "passage_words.hpp"
#include "passage_encoding.hpp"
#include <glib.h>
#include <algorithm>

namespace keyjaya {
namespace {
bool asciiOnly(std::string_view text) {
    return std::all_of(text.begin(), text.end(), [](unsigned char c){ return c < 128; });
}
bool knownSpelling(const Dictionary &dictionary, const std::string &word) {
    const auto key = withoutDiacritics(word);
    if (dictionary.preferred(key) == word) return true;
    const auto forms = dictionary.candidates(key);
    return std::find(forms.begin(), forms.end(), word) != forms.end();
}
}

std::string passageWord(std::string_view word, PassageMode source, PassageMode destination,
                        const Dictionary &dictionary, const TriggerMap &overrides) {
    std::string original(word), unicode;
    if (word.empty()) return original;
    const bool ascii = asciiOnly(word);
    if (destination == PassageMode::Auto)
        destination = source == PassageMode::Legacy ? PassageMode::Legacy : PassageMode::Unicode;
    if (ascii) {
        auto row = overrides.find(word);
        unicode = row == overrides.end() ? dictionary.abbreviation(word) : row->second;
        if (unicode.empty() && destination != PassageMode::Plain) {
            const bool verseWord = g_ascii_strcasecmp(original.c_str(), "aham") == 0 ||
                                  g_ascii_strcasecmp(original.c_str(), "iha") == 0 ||
                                  g_ascii_strcasecmp(original.c_str(), "evam") == 0;
            // Mixed-case abbreviations in prose (e.g. PhD) are not transliteration.
            const bool mixed = std::any_of(word.begin()+1, word.end(), [](char c){return g_ascii_isupper(c);}) &&
                               !std::all_of(word.begin(), word.end(), [](char c){return g_ascii_isupper(c);});
            if (!verseWord && !mixed) unicode = dictionary.preferred(word);
        }
        if (unicode.empty()) return original;
    } else {
        // ñ occurs in both alphabets. Prefer the font when it is genuinely ambiguous.
        gchar *nfc = g_utf8_normalize(word.data(), word.size(), G_NORMALIZE_NFC);
        if (!nfc) return original;
        bool iast = false;
        constexpr std::u32string_view distinct = U"āīūṛṝḷḹṅṭḍṇśṣḥṁṃĀĪŪṚṜḶḸṄṬḌṆŚṢḤṀṂ";
        constexpr std::u32string_view markers = U"äüåèÿýìïöòëçñùß", consonants = U"ìïöòëçñ";
        bool legacyMarker = false, legacyConsonant = false;
        for (auto p = nfc; *p; p = g_utf8_next_char(p)) {
            const auto ch = g_utf8_get_char(p);
            if (ch < 128) continue;
            iast |= distinct.find(ch) != distinct.npos;
            // é and à alone are common in European prose. Without a Legacy
            // source font they cannot establish Sanskrit, even via a lexicon hit.
            const auto lower = g_unichar_tolower(ch);
            legacyMarker |= markers.find(lower) != markers.npos;
            legacyConsonant |= consonants.find(lower) != consonants.npos;
        }
        const bool visarga = std::string_view(nfc).ends_with("aù");
        g_free(nfc);
        bool legacy = !iast && source == PassageMode::Legacy;
        const auto decoded = convertPassageEncoding(word, PassageEncoding::Unicode);
        if (!iast && !legacy && legacyMarker && decoded != word) {
            // ñ is shared by both alphabets. A canonical kṣatriya is stronger
            // evidence than a recovered kñatriya in the spelling-cycle store.
            legacy = !knownSpelling(dictionary, original) && knownSpelling(dictionary, decoded);
            if (!legacy && (word.find("ñ") != word.npos || word.find("Ñ") != word.npos))
                legacy = dictionary.attestedSpelling(decoded) && !dictionary.attestedSpelling(original);
            // A legacy consonant and terminal aḥ together also identify
            // unattested Sanskrit in a field without source font metadata.
            if (source == PassageMode::Auto && visarga && legacyConsonant) legacy = true;
        }
        if (legacy && destination == PassageMode::Legacy) return original;
        unicode = legacy ? decoded : original;
        if ((destination == PassageMode::Plain || destination == PassageMode::Legacy) && !legacy && !iast &&
            !knownSpelling(dictionary, original)) return original;
    }
    if (destination == PassageMode::Legacy) return convertPassageEncoding(unicode, PassageEncoding::Legacy);
    if (destination == PassageMode::Plain) {
        // Strip only Sanskrit letters, retaining unrelated accents in expansions and prose.
        std::string result;
        for (const char *p = unicode.c_str(); *p;) {
            const char *end = g_utf8_next_char(p);
            while (*end && g_unichar_ismark(g_utf8_get_char(end))) end = g_utf8_next_char(end);
            std::string cluster(p, end);
            if (convertPassageEncoding(cluster, PassageEncoding::Legacy) != cluster)
                result += withoutDiacritics(cluster);
            else result += cluster;
            p = end;
        }
        return result;
    }
    return unicode;
}

std::string passageWords(std::string_view text, bool leftWhole, bool rightWhole, PassageMode source,
                         PassageMode destination, const Dictionary &dictionary, const TriggerMap &overrides,
                         std::vector<SourceFontSpan> *sourceFontSpans) {
    std::string result;
    if (sourceFontSpans) sourceFontSpans->clear();
    const char *start = text.data(), *end = start + text.size();
    auto part = [](gunichar ch){ return g_unichar_isalnum(ch) || g_unichar_ismark(ch) || ch == '_'; };
    auto dash = [](gunichar ch){ return ch == '-' || ch == U'‑' || ch == U'–'; };
    for (auto p = start; p < end;) {
        if (!part(g_utf8_get_char(p))) {
            const auto next = g_utf8_next_char(p);
            result.append(p, next-p);
            p = next;
            continue;
        }
        // Inspect the complete compound before interpreting its components.
        // A marked compound already has a spelling; ASCII pieces inside it
        // must not acquire new accents (gata-vyathāḥ, vis-à-vis).
        auto finish = p;
        bool marked = false;
        while (finish < end) {
            const auto ch = g_utf8_get_char(finish);
            const auto next = g_utf8_next_char(finish);
            if (part(ch)) marked |= ch >= 128;
            else if (!dash(ch) || next == end || !part(g_utf8_get_char(next))) break;
            finish = next;
        }
        const auto tokenStart = p;
        const auto outputStart = result.size();
        while (p < finish) {
            auto next = p;
            while (next < finish && part(g_utf8_get_char(next))) next = g_utf8_next_char(next);
            std::string_view word(p, next-p);
            if ((p != start || leftWhole) && (next != end || rightWhole) &&
                (!marked || !asciiOnly(word))) {
                result += passageWord(word, source, destination, dictionary, overrides);
            } else result += word;
            p = next;
            if (p < finish) {
                next = g_utf8_next_char(p);
                result.append(p, next-p);
                p = next;
            }
        }
        // A Western accent can share a Balaram code point. Preserve its typeface
        // when neither encoding conversion recognizes the token as Sanskrit.
        if (sourceFontSpans && source == PassageMode::Unicode && destination == PassageMode::Legacy && marked) {
            std::string_view token(tokenStart, finish - tokenStart);
            if (std::string_view(result).substr(outputStart) == token &&
                passageWords(token, true, true, source, PassageMode::Unicode, dictionary, overrides) == token)
                sourceFontSpans->push_back({outputStart, token.size()});
        }
    }
    return result;
}
}
