#include "passage_encoding.hpp"
#include <glib.h>

namespace keyjaya {
namespace {
bool isMark(gunichar ch) {
    if (ch < 0x300) return false;
    const auto type = g_unichar_type(ch);
    return type == G_UNICODE_NON_SPACING_MARK || type == G_UNICODE_SPACING_MARK ||
           type == G_UNICODE_ENCLOSING_MARK;
}
}

std::string convertPassageEncoding(std::string_view text, PassageEncoding destination) {
    constexpr std::u32string_view unicode = U"āīūṛṝḷḹṅñṭḍṇśṣḥṁṃĀĪŪṚṜḶḸṄÑṬḌṆŚṢḤṀṂ";
    constexpr std::u32string_view legacy  = U"äéüåèÿýìïöòëçñùààÄÉÜÅÈßÝÌÏÖÒËÇÑÙÀÀ";
    static_assert(unicode.size() == legacy.size());
    const auto from = destination == PassageEncoding::Legacy ? unicode : legacy;
    const auto to = destination == PassageEncoding::Legacy ? legacy : unicode;
    if (text.empty() || !g_utf8_validate_len(text.data(), text.size(), nullptr)) return std::string(text);
    std::string result;
    result.reserve(text.size());
    auto appendMapped = [&](gunichar letter) {
        if (letter < 128) {
            result.push_back(static_cast<char>(letter));
            return false;
        }
        const auto at = from.find(letter);
        char bytes[6];
        result.append(bytes, g_unichar_to_utf8(at == from.npos ? letter : to[at], bytes));
        return at != from.npos;
    };
    for (size_t pos = 0; pos < text.size();) {
        const char *start = text.data() + pos;
        const auto ch = g_utf8_get_char(start);
        const char *end = g_utf8_next_char(start);
        if (end < text.data() + text.size() && isMark(g_utf8_get_char(end)) && !isMark(ch)) {
            do { end = g_utf8_next_char(end); }
            while (end < text.data() + text.size() && isMark(g_utf8_get_char(end)));
            // Canonical mark ordering matters, for example R + macron + dot
            // below. Keep the original bytes if this cluster has no mapping.
            gchar *normalized = g_utf8_normalize(start, end - start, G_NORMALIZE_NFC);
            const auto previousSize = result.size();
            bool changed = false;
            for (auto *p = normalized; *p; p = g_utf8_next_char(p))
                changed |= appendMapped(g_utf8_get_char(p));
            g_free(normalized);
            if (!changed) {
                result.resize(previousSize);
                result.append(start, end);
            }
        } else {
            appendMapped(ch);
        }
        pos += end - start;
    }
    return result;
}
}
