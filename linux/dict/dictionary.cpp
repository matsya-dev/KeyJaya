#include "dictionary.hpp"
#include "numbers.hpp"
#include "triggers.hpp"
#include "scripture.hpp"
#include <glib.h>

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <iterator>
#include <utility>
#include <stdexcept>
#include <unordered_map>
#include <unordered_set>

namespace keyjaya {
namespace {
#include "policy.inc"

using View = std::string_view;
#include "compounds.inc"
using GlibString = std::unique_ptr<char, decltype(&g_free)>;

class Mapping {
public:
    explicit Mapping(const std::filesystem::path &path)
        : file_(g_mapped_file_new(path.c_str(), FALSE, nullptr), g_mapped_file_unref) {
        if (!file_) throw std::runtime_error("Cannot open KeyJaya data: " + path.string());
    }
    size_t size() const { return g_mapped_file_get_length(file_.get()); }
    const char *bytes() const { return g_mapped_file_get_contents(file_.get()); }
private:
    std::unique_ptr<GMappedFile, decltype(&g_mapped_file_unref)> file_;
};

// Unaligned little-endian loads: each row begins 20 bytes after the last.
uint64_t u64(const char *p) {
    uint64_t value;
    std::memcpy(&value, p, sizeof(value));
    return GUINT64_FROM_LE(value);
}
uint32_t u32(const char *p) {
    uint32_t value;
    std::memcpy(&value, p, sizeof(value));
    return GUINT32_FROM_LE(value);
}
uint64_t hash(View key) {
    uint64_t h = 14695981039346656037ULL;
    for (unsigned char b : key) h = (h ^ b) * 1099511628211ULL;
    return h;
}
size_t lower(const Mapping &m, size_t stride, uint64_t target) {
    size_t low = 0, high = m.size() / stride;
    while (low < high) {
        const size_t mid = low + (high - low) / 2;
        if (u64(m.bytes() + mid * stride) < target) low = mid + 1;
        else high = mid;
    }
    return low * stride;
}

class Store {
public:
    Store(const std::filesystem::path &dir, const std::string &name)
        : index_(dir / (name + ".idx")), data_(dir / (name + ".dat")) {
        if (index_.size() % 20 || !index_.size() || !data_.size())
            throw std::runtime_error("Invalid KeyJaya store: " + name);
    }
    View get(View key) const {
        const auto h = hash(key);
        for (size_t i = lower(index_, 20, h); i < index_.size(); i += 20) {
            const char *row = index_.bytes() + i;
            if (u64(row) != h) break;
            const uint64_t pos = u64(row + 8);
            const uint32_t len = u32(row + 16);
            if (!len || len > 4000000 || pos > data_.size() || len > data_.size() - pos)
                throw std::runtime_error("Invalid KeyJaya record bounds");
            const View r(data_.bytes() + pos, len);
            size_t sep = r.find('\0');
            if (sep == View::npos) throw std::runtime_error("Malformed KeyJaya record");
            // Equal hashes can name different keys.
            if (r.substr(0, sep) == key) return r.substr(sep + 1);
        }
        return {};
    }
private:
    Mapping index_, data_;
};

std::string lowercase(View s) {
    GlibString lower(g_utf8_strdown(s.data(), s.size()), g_free);
    return lower.get();
}
std::string removeMarks(View s, bool lowerCase) {
    GlibString decomp(g_utf8_normalize(s.data(), s.size(), G_NORMALIZE_NFD), g_free);
    std::string key;
    for (const char *p = decomp.get(); *p; p = g_utf8_next_char(p)) {
        const auto c = g_utf8_get_char(p);
        if (g_unichar_type(c) != G_UNICODE_NON_SPACING_MARK) {
            char b[6];
            key.append(b, g_unichar_to_utf8(lowerCase ? g_unichar_tolower(c) : c, b));
        }
    }
    return key;
}
std::string plainKey(View s) { return removeMarks(s, true); }
std::string matchCase(View input, View form) {
    if (std::all_of(input.begin(), input.end(), [](char c){ return c >= 'A' && c <= 'Z'; })) {
        GlibString upper(g_utf8_strup(form.data(), form.size()), g_free);
        return upper.get();
    }
    if (input.front() >= 'A' && input.front() <= 'Z') {
        char upper[6];
        const auto n = g_unichar_to_utf8(g_unichar_toupper(g_utf8_get_char(form.data())), upper);
        return std::string(upper, n) + std::string(form.substr(g_utf8_next_char(form.data()) - form.data()));
    }
    return std::string(form);
}
bool validWord(View word) {
    if (word.empty() || !g_utf8_validate(word.data(), word.size(), nullptr)) return false;
    for (const char *p = word.data(); p < word.data() + word.size(); p = g_utf8_next_char(p)) {
        const auto c = g_utf8_get_char(p);
        if (!g_unichar_isalpha(c) && !g_unichar_ismark(c)) return false;
    }
    return true;
}
std::vector<View> forms(View s) {
    // Only use the Unicode segment. Bytes after the NUL contain Balarama.
    s = s.substr(0, s.find('\0'));
    std::vector<View> out;
    while (!s.empty()) {
        const auto sep = s.find('\x1f');
        View v = s.substr(0, sep);
        if (validWord(v)) out.push_back(v);
        if (sep == View::npos) break;
        s.remove_prefix(sep + 1);
    }
    return out;
}
std::string morphologyKey(View v) {
    auto key = lowercase(v);
    // Both anusvara forms are acceptable in the comparison used by Core.Cycle.
    for (size_t pos = 0; (pos = key.find("ṃ", pos)) != std::string::npos; pos += 3)
        key.replace(pos, sizeof("ṃ") - 1, "ṁ");
    return key;
}

// Editorial first choices apply to both passage spelling and word cycles.
View editorialFirst(View key) {
    static const std::unordered_map<View, View> first = {
        {"bhagavatam", "bhāgavatam"}, {"das", "dās"}, {"gita", "gītā"},
        {"gurukula", "gurukula"}, {"hiranyakasipu", "hiraṇyakaśipu"}, {"maya", "māyā"},
        {"prasadam", "prasādam"}, {"radhe", "rādhe"}, {"raja", "rāja"},
        {"rahu", "rāhu"}, {"sambara", "śambara"}, {"santanu", "śantanu"}, {"vasistha", "vasiṣṭha"}
    };
    const auto it = first.find(key);
    return it == first.end() ? View{} : it->second;
}
} // namespace

struct Dictionary::Impl {
    explicit Impl(const std::filesystem::path &dir)
        : conversion(dir, "conversion"), cycle(dir, "cycle"), morph(dir, "sanskrit-morphology"),
          guard(dir / "english.hash"), aliasesFile(dir / "common-aliases.tsv"),
          corrections(dir, "english-corrections"), contractions(dir / "contractions.hash"),
          namesFile(dir / "bbt-roman-names.tsv"), compoundsFile(dir / "book-compounds.tsv") {
        // Older word-only installations continue to work if this optional pair
        // is absent. Both files are checked against upstream hashes at build time.
        if (std::filesystem::exists(dir / "scripture.idx") &&
            std::filesystem::exists(dir / "scripture.dat"))
            scripture.emplace(dir, "scripture");
        if (!guard.size() || guard.size() % 8) throw std::runtime_error("Invalid English guard");
        if (!contractions.size() || contractions.size() % 8) throw std::runtime_error("Invalid contraction index");
        auto readSet = [](const Mapping &file, auto &set) {
            View rows(file.bytes(), file.size());
            while (!rows.empty()) {
                auto end = rows.find('\n');
                auto row = rows.substr(0, end);
                if (row.ends_with('\r')) row.remove_suffix(1);
                if (!row.empty() && row.front() != '#') set.insert(row);
                rows.remove_prefix(end == View::npos ? rows.size() : end + 1);
            }
        };
        readSet(namesFile, names);
        readSet(compoundsFile, attested);
        View rest(aliasesFile.bytes(), aliasesFile.size());
        while (!rest.empty()) {
            const auto end = rest.find('\n');
            View row = rest.substr(0, end);
            rest.remove_prefix(end == View::npos ? rest.size() : end + 1);
            if (row.empty() || row.front() == '#') continue;
            if (row.back() == '\r') row.remove_suffix(1);
            const auto a = row.find('\t');
            if (a == View::npos) continue;
            const auto b = row.find('\t', a + 1);
            if (b == View::npos) continue;
            View form = row.substr(b + 1);
            form = form.substr(0, form.find('\t'));
            if (validWord(form)) aliases[row.substr(0, a)] = form;
        }
    }
    View bookWord(View key) const {
        if (auto it = terms.find(key); it != terms.end()) return it->second;
        if (auto it = aliases.find(key); it != aliases.end()) return it->second;
        return conversion.get(key);
    }
    bool protectedEnglish(View key) const {
        auto h = hash(key);
        auto i = lower(guard, 8, h);
        return i < guard.size() && u64(guard.bytes() + i) == h && !englishExceptions.contains(key);
    }
    bool properName(View key) const {
        return names.contains(key) || key == "kaurava" || key == "prabhupada";
    }
    bool properPlural(View input, View key) const {
        return key.size() > 1 && key.ends_with('s') && g_ascii_isupper(input.front()) &&
               properName(key.substr(0, key.size() - 1));
    }
    std::string lookupKey(View input) const {
        if (input.empty() || input.size() > 256 || input == "Brahman" ||
            !std::all_of(input.begin(), input.end(), [](char c) {
                return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z');
            })) return {};
        auto key = lowercase(input);
        return protectedEnglish(key) ? std::string{} : key;
    }
    Store conversion, cycle, morph;
    std::optional<Store> scripture;
    Mapping guard, aliasesFile;
    Store corrections;
    Mapping contractions, namesFile, compoundsFile;
    std::unordered_set<View> names, attested;
    std::unordered_map<View, View> aliases;
};

Dictionary::Dictionary(const std::filesystem::path &dir) : impl_(std::make_unique<Impl>(dir)) {}
Dictionary::~Dictionary() = default;

std::string Dictionary::scripture(View token, std::vector<ItalicRange> *italics) const {
    if (italics) italics->clear();
    const auto ref = scripture_detail::parse(token);
    if (!ref) return {};
    scripture_detail::OnPart onPart;
    std::vector<ItalicRange> ranges;
    if (italics) onPart = [&](scripture_detail::Part kind, size_t base, const std::string &text) {
        if (kind == scripture_detail::Part::Verse) {
            ranges.push_back({base, base + text.size()});
        } else if (kind == scripture_detail::Part::Translation) {
            // Classify the existing manuscript words. Never respell a word or
            // expand a trigger inside the supplied translation.
            static const std::unique_ptr<GRegex, decltype(&g_regex_unref)> words(
                g_regex_new(R"([\p{L}\p{M}]+(?:[-‑–][\p{L}\p{M}]+)*)", G_REGEX_OPTIMIZE, {}, nullptr), g_regex_unref);
            GMatchInfo *match = nullptr;
            g_regex_match(words.get(), text.c_str(), {}, &match);
            std::unique_ptr<GMatchInfo, decltype(&g_match_info_free)> owner(match, g_match_info_free);
            while (g_match_info_matches(match)) {
                int begin, end;
                g_match_info_fetch_pos(match, 0, &begin, &end);
                if (italicWord(View(text).substr(begin, end - begin), false))
                    ranges.push_back({base + begin, base + end});
                g_match_info_next(match, nullptr);
            }
        }
    };
    auto fallback = [&](const std::string &number, bool translation) {
        if (ref->book != "BG") return std::string{};
        static const std::unordered_map<View, View> references = {
#include "scripture-references.inc"
        };
        auto entry = references.find("BG" + number + (translation ? "T" : ""));
        return entry == references.end() ? std::string{} : std::string(entry->second);
    };
    auto text = impl_->scripture ? scripture_detail::read(*ref, [&](const std::string &k) { return impl_->scripture->get(k); }, onPart)
                                 : scripture_detail::render(*ref, fallback, onPart);
    if (italics && !text.empty()) *italics = std::move(ranges);
    return text;
}

std::string withoutDiacritics(View text) { return removeMarks(text, false); }

std::string Dictionary::abbreviation(View token) const {
    const auto &rows = bundledTriggers();
    const auto it = rows.find(token);
    return it == rows.end() ? std::string{} : it->second;
}

std::string Dictionary::preferred(View input) const {
    const auto key = impl_->lookupKey(input);
    if (key.empty()) return {};
    if (auto first = editorialFirst(key); !first.empty()) return matchCase(input, first);
    // An English plural of a proper name retains the singular's spelling.
    if (impl_->properPlural(input, key)) {
        auto singular = preferred(input.substr(0, input.size()-1));
        if (!singular.empty()) return singular + input.back();
    }
    View canonical = impl_->bookWord(key);
    if (canonical.empty()) {
        const auto matches = forms(impl_->morph.get(key));
        if (matches.empty()) return {};
        canonical = matches.front();
    }
    return validWord(canonical) ? matchCase(input, canonical) : std::string{};
}

bool Dictionary::attestedSpelling(View word) const {
    const auto key = plainKey(word);
    const auto spelling = morphologyKey(word);
    if (impl_->names.contains(key) && morphologyKey(preferred(key)) == spelling) return true;
    const auto grammatical = forms(impl_->morph.get(key));
    return std::any_of(grammatical.begin(), grammatical.end(), [&](View v){ return morphologyKey(v) == spelling; });
}

std::string Dictionary::correction(View input, bool spelling, bool contractions) const {
    if ((!spelling && !contractions) || input.empty() || input.size() > 96 || input == "ID") return {};
    auto key = lowercase(input);
    for (size_t pos = 0; (pos = key.find("’", pos)) != key.npos; ++pos) key.replace(pos, 3, "'");
    static const std::unordered_set<View> ambiguous = {"well","were","ill","hell","shell","its","wed","shed"};
    if (ambiguous.contains(key)) return {};
    static const std::unordered_map<View, View> extra = {{"lets","let’s"},{"wont","won’t"},{"id","I’d"}};
    const auto special = extra.find(key);
    const auto h = hash(key);
    const auto index = lower(impl_->contractions, 8, h);
    const bool isContraction = special != extra.end() ||
        (index < impl_->contractions.size() && u64(impl_->contractions.bytes() + index) == h);
    if (!(isContraction ? contractions : spelling)) return {};
    View value = special != extra.end() ? special->second : impl_->corrections.get(key);
    return value.empty() ? std::string{} : matchCase(input,value);
}

namespace {
bool compoundParts(View input, std::vector<View> &parts, std::vector<View> &separators) {
    size_t start = 0;
    for (size_t i = 0; i < input.size();) {
        const char c = input[i];
        if ((c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z')) { ++i; continue; }
        const auto tail = input.substr(i);
        size_t dash = c == '-' ? 1 : tail.starts_with("‑") || tail.starts_with("–") ? 3 : 0;
        if (!dash || i == start) return false;
        parts.push_back(input.substr(start, i-start));
        separators.push_back(input.substr(i,dash));
        start = i += dash;
    }
    if (start == input.size() || separators.empty()) return false;
    parts.push_back(input.substr(start));
    return true;
}
}

bool Dictionary::italicWord(View input, bool individual) const {
    if (input.empty() || input.size() > 256) return false;
    // Stripping arbitrary accents would classify French and Spanish words by
    // a coincidental Sanskrit dictionary entry. Only accept Roman Sanskrit.
    GlibString nfc(g_utf8_normalize(input.data(), input.size(), G_NORMALIZE_NFC), g_free);
    if (!nfc) return false;
    constexpr std::u32string_view signs = U"āīūṛṝḷḹṅñṭḍṇśṣḥṁṃ";
    for (const char *p = nfc.get(); *p; p = g_utf8_next_char(p)) {
        auto ch = g_unichar_tolower(g_utf8_get_char(p));
        if (!(ch >= 'a' && ch <= 'z') && ch != '-' && ch != U'‑' && ch != U'–' &&
            signs.find(ch) == signs.npos) return false;
    }
    const auto key = plainKey(input);
    static const std::unordered_set<View> loans = {"guru","gurus","dharma","dharmas","karma","karmas","yoga","yogas"};
    if (loans.contains(key)) {
        if (!individual) return false;
        if (g_ascii_islower(input.front())) return true;
    }
    // The translation-derived name index omits the author's own honorific.
    if (impl_->properName(key) || romanCompounds.contains(key) ||
        (key.ends_with('s') && impl_->properName(View(key).substr(0, key.size()-1)))) return false;
    if (compoundForms.contains(key)) return true;
    auto canonical = preferred(key);
    if (canonical.empty()) return false;
    return !impl_->names.contains(plainKey(canonical));
}

std::vector<std::string> Dictionary::candidates(View input, bool diacritics) const {
    if (auto number = spellNumber(input); !number.empty()) return {number};
    if (!diacritics || input.size() > 256) return {};
    const auto &dict = *impl_;
    std::vector<View> parts, separators;
    if (compoundParts(input, parts, separators)) {
        std::string key;
        for (auto part : parts) {
            if (!key.empty()) key += '-';
            auto component = lowercase(part);
            static const std::unordered_map<View,View> aliases = {{"krishna","krsna"},{"pooja","puja"},{"shuddha","suddha"},{"shakti","sakti"},{"vrindavana","vrndavana"},{"navadwipa","navadvipa"},{"gyana","jnana"}};
            auto alias = aliases.find(component);
            key += alias == aliases.end() ? View(component) : alias->second;
        }
        auto known = compoundForms.find(key);
        View canonical = known == compoundForms.end() ? View{} : known->second;
        if (canonical.empty()) {
            const bool allowed = dict.attested.contains(key) ||
                std::none_of(parts.begin(), parts.end(), [&](View part) {
                    return dict.protectedEnglish(lowercase(part));
                });
            if (allowed) {
                auto fits = [&](View value) {
                    size_t index = 0;
                    while (!value.empty()) {
                        auto end = value.find('-');
                        if (!validWord(value.substr(0,end))) return false;
                        ++index;
                        if (end == View::npos) return index == parts.size();
                        value.remove_prefix(end+1);
                    }
                    return false;
                };
                auto value = dict.conversion.get(key);
                if (fits(value)) canonical = value;
                else for (auto form : forms(dict.cycle.get(key))) {
                    if (fits(form)) { canonical = form; break; }
                }
            }
        }
        std::string output;
        for (size_t i = 0; i < parts.size(); ++i) {
            if (i) output += separators[i-1];
            auto end = canonical.find('-');
            auto piece = canonical.substr(0,end);
            bool usable = validWord(piece) && ((i+1==parts.size()) == (end==View::npos));
            auto first = editorialFirst(lowercase(parts[i]));
            auto form = !first.empty() ? matchCase(parts[i], first) :
                        usable ? matchCase(parts[i],piece) : preferred(parts[i]);
            output += form.empty() ? std::string(parts[i]) : form;
            canonical = end == View::npos ? View{} : canonical.substr(end+1);
        }
        return output == input ? std::vector<std::string>{} : std::vector<std::string>{output};
    }
    const auto key = dict.lookupKey(input);
    if (key.empty()) return {};
    auto canonical = dict.bookWord(key);
    auto grammatical = forms(dict.morph.get(key));
    if (canonical.empty() && !grammatical.empty()) canonical = grammatical.front();
    if (!validWord(canonical)) return {};
    const auto canonKey = plainKey(canonical);
    auto alternatives = dict.cycle.get(key);
    if (alternatives.empty() && canonKey != key) alternatives = dict.cycle.get(canonKey);
    if (grammatical.empty() && canonKey != key) grammatical = forms(dict.morph.get(canonKey));

    // Core.Cycle keeps the book spelling first. It discards recovered partial
    // spellings only when the grammatical source corroborates the book form.
    std::unordered_set<std::string> validated;
    for (auto form : grammatical) validated.emplace(morphologyKey(form));
    const bool prune = validated.contains(morphologyKey(canonical));
    auto recovered = forms(alternatives);
    recovered.insert(recovered.end(), grammatical.begin(), grammatical.end());
    std::vector<std::string> out;
    std::unordered_set<std::string> seen{lowercase(input)};
    auto add = [&](View form) {
        if (prune && !validated.contains(morphologyKey(form))) return;
        auto cased = matchCase(input, form);
        if (seen.emplace(lowercase(cased)).second) out.emplace_back(std::move(cased));
    };
    if (!editorialFirst(key).empty() || dict.properPlural(input, key)) {
        auto spelling = preferred(input);
        out.push_back(spelling);
        seen.emplace(lowercase(spelling));
    }
    add(canonical);
    for (auto v : recovered) add(v);
    return out;
}
} // namespace keyjaya
