#include "dictionary.hpp"
#include "scripture.hpp"

#include <glib.h>
#include <iostream>
#include <string_view>

int main(int argc, char **argv) {
    if (argc != 2) return 2;
    keyjaya::Dictionary d(argv[1]);
    // Fixed SHA-256 of the rendered Unicode text. Includes every newline and
    // diacritic, without duplicating book texts as test fixtures.
    struct Sample { const char *token; const char *digest; };
    constexpr Sample samples[] = {
        {"BG1.1", "a99bc768f13141ba77caaad7417116896493bddb633138382454cbb3b8bcfeca"},
        {"bg1.1v", "a99bc768f13141ba77caaad7417116896493bddb633138382454cbb3b8bcfeca"},
        {"bG1.1t", "92f2cfc00893bc466208ccdd942d8f6181de1601f68546c974e23ec6536975a4"},
        {"BG1.2", "6ba751f662609c64bb9a80e0069577c1f71d2b56463d99dc42157b1f69b679ec"},
        {"SB1.1.1", "2ed6c6098ceb8c5c2e3572166e1bc3ba0056f9e35bfa8338cbd7a80187eaac8c"},
        {"CCAdi1.1", "13c3ff25bbaea894f6ff4fb41f098767b0599fd98cde5747307d3bd4e4336992"},
        {"CC1.1.1", "13c3ff25bbaea894f6ff4fb41f098767b0599fd98cde5747307d3bd4e4336992"},
        {"CB1.1.23T", "a411de768442c86a2ba68119e3782205a2364b409c2701fc97d8c4ba3bb459c7"},
        {"cbAdi1.0023T", "a411de768442c86a2ba68119e3782205a2364b409c2701fc97d8c4ba3bb459c7"},
        {"isoinv", "ea420e40d08ab2193f9832a94e58641f343ff9470b8ccfe86b88c94332cabc0e"},
        {"NOI1", "f613e0607526983e5d501ce295d6d0ef95d1f4aa6d9673b043de8a5ec5aad2c7"},
        {"BS5.1", "b8538640702f5fdfc6478f61f2bb7dfa5c61e454ffe4d8a289f99626a12524ab"},
        // Independent golden outputs built from the pinned Unicode records.
        // Two LF characters separate verses and their respective translations.
        {"BG1.1VT", "e9fb6fc62a92caf3b9fe2aa2eb56fb2cc091732eb0a8a1ad0e14de15a7649e50"},
        {"BG1.1-3", "72cc333dfd9f11d72ed9c34d9479a1a482a1a6b77c37fa6b6deab45a9f9052a3"},
        {"BG1.1-3T", "b90705b4d260aed710593eca7dc7c2bfb1817e4c6385a3e595b2a32bef4f4fe6"},
        {"BG1.1-3VT", "0e279b0f75a9f845aeffe986e4ab926e844380d880f0040b9e861385bbb89f9f"},
        // BG1.16 through 1.18 share one translation. All three verses precede
        // that translation, with separate verse/translation pairs on either side.
        {"BG1.15-19VT", "d836a37d85925599c417a909e430be219298e52f8a71881c3aba208744a74e1c"},
        {"BG1.16-18T", "c2e533e546a8e982e6b11814de81ca09f74584abb4e2e421698cdbefcf00b79c"},
        {"NOI1-2", "fc72f8b0e93df01443a08be8aa4b0d905a11034bf0a4261e0b1350edb9635250"},
        {"isoINVvt", "cdfaed04b72a21aaf1cb3a7ce9be1239e2828f4b93bc7ea8f6af4519c02a84b1"},
        {"SB1.1.1-1.3VT", "501cd94d66b160000ae92ec963f75f78be159a3610f07457c769064580f8acf5"},
        {"cbAdi1.0023-1.24vt", "0d9e4cf8e19a6d219d979bc6899cd3dd2b7c0b36b7a5bdf1ddc98fd5f40757a5"},
        {"CC1.17.1-200", "ef3b8106c5130a0fa6dcfffbdb810e4bb71b3a05ddfaf028a138495ca419dec2"}
    };
    for (auto [token, digest] : samples) {
        const auto text = d.scripture(token);
        auto actual = g_compute_checksum_for_string(G_CHECKSUM_SHA256, text.data(), text.size());
        const bool ok = std::string_view(actual) == digest;
        g_free(actual);
        if (!ok) { std::cerr << "Unexpected scripture output for " << token << '\n'; return 1; }
    }
    struct Equivalent { const char *token; const char *canonical; };
    for (const auto &[token, canonical] : {
             Equivalent{"bg1.1–1.3v", "BG1.1-3"}, Equivalent{"BG1.1‑3", "BG1.1-3"},
             Equivalent{"Bg1.1-1vT", "BG1.1VT"}, Equivalent{"SB1.1.1-1.1.3VT", "SB1.1.1-1.3VT"}}) {
        if (d.scripture(token) != d.scripture(canonical)) {
            std::cerr << "Different output for equivalent references: " << token << " and " << canonical << '\n';
            return 1;
        }
    }
    // Each passage below is covered by a fixed digest above. The R suffix
    // leaves that whole passage intact and appends one blank line and citation.
    // Core.Scripture uses the normalized reference, retaining the exact dash,
    // padding and spelling of a qualified endpoint.
    struct Citation { const char *token; const char *passage; const char *citation; };
    constexpr Citation citations[] = {
        {"BG1.1R", "BG1.1", "Bhagavad-gītā 1.1"},
        {"bg1.1vR", "BG1.1", "Bhagavad-gītā 1.1"},
        {"BG1.1Tr", "BG1.1T", "Bhagavad-gītā 1.1"},
        {"BG1.1VTR", "BG1.1VT", "Bhagavad-gītā 1.1"},
        {"BG1.1-3VTR", "BG1.1-3VT", "Bhagavad-gītā 1.1-3"},
        {"BG1.1–1.03vtr", "BG1.1-3VT", "Bhagavad-gītā 1.1–1.03"},
        {"BG1.16‑18TR", "BG1.16-18T", "Bhagavad-gītā 1.16‑18"},
        {"SB1.1.1-1.3vtr", "SB1.1.1-1.3VT", "Śrīmad-Bhāgavatam 1.1.1-1.3"},
        {"ccAdi1.1R", "CC1.1.1", "Śrī Caitanya-caritāmṛta 1.1.1"},
        {"cbAdi1.0023-1.24vtr", "cbAdi1.0023-1.24vt", "Śrī Caitanya-bhāgavata 1.1.0023-1.24"},
        {"isoINVr", "isoinv", "Śrī Īśopaniṣad INV"},
        {"isoINVvtr", "isoINVvt", "Śrī Īśopaniṣad INV"},
        {"bs5.1VR", "BS5.1", "Brahma-saṁhitā 5.1"},
        {"NOI1-2r", "NOI1-2", "Nectar of Instruction 1-2"}
    };
    for (const auto &[token, passage, citation] : citations) {
        if (d.scripture(token) != d.scripture(passage) + "\n\n" + citation) {
            std::cerr << "Wrong cited passage for " << token << ", expected citation " << citation << '\n';
            return 1;
        }
    }

    // The citation and its blank line count toward the existing output limit.
    // A record exactly at the new boundary fits. One more unit must return
    // nothing, even though the verse alone would still fit.
    const auto ref = keyjaya::scripture_detail::parse("BG1.1R");
    if (!ref) return 1;
    const std::string ending = "\n\nBhagavad-gītā 1.1";
    std::string record(200000 - g_utf8_strlen(ending.c_str(), -1), 'a');
    auto get = [&](const std::string &key) -> std::string_view {
        return key == "BG1.1>" ? std::string_view(record) : std::string_view{};
    };
    if (keyjaya::scripture_detail::read(*ref, get) != record + ending) {
        std::cerr << "Rejected cited passage at the character limit\n";
        return 1;
    }
    record.push_back('a');
    if (!keyjaya::scripture_detail::read(*ref, get).empty()) {
        std::cerr << "Returned part of an oversized cited passage\n";
        return 1;
    }
    for (auto token : {"", "bg", "SP", "1.1T", "BG1.", "BG1..1", "BG1.1.1.1", "BG1.1XYZ",
                       "BG1.1T.", "BG9999.1T", "BG1.1>", "BG1.1TV", "BG1.1VTT",
                       "BGR", "BG1.1RR", "BG1.1VTRR", "BG1.1RT", "BG1.1VRT",
                       "BG1.1TVR", "BG1.1-3RV", "BG1.1R-3", "BG1.1-2.3VTR", "BG1.1R.",
                       "CCAdi", "SB0.0.0", "xBG1.1", "BG 1.1", "BG１.１",
                       "BG1.3-1", "BG1.0-3", "BG1.1-", "BG1.-3", "BG1.1--3", "BG1.1-3-4",
                       "BG1.1-2.3", "BG1.1-1.1.3", "SB1.1.1-2.1.3", "BG1.1-2147483648",
                       // BG1.46 exists but BG1.47 does not. Never return a partial range.
                       "BG1.46-47", "BG1.46-47T", "BG1.46-47VT", "BG1.46-47VTR",
                       // These 201 verses exist, but upstream caps an expansion at 200.
                       "CC1.17.1-201"}) {
        if (!d.scripture(token).empty()) {
            std::cerr << "Accepted invalid, unsupported, or missing reference: " << token << '\n';
            return 1;
        }
    }
    return 0;
}
