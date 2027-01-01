#pragma once
#include "dictionary.hpp"
#include "triggers.hpp"

namespace keyjaya {
enum class PassageMode { Auto, Unicode, Legacy, Plain };
struct SourceFontSpan { size_t start, length; }; // UTF-8 offsets in the converted text
std::string passageWord(std::string_view word, PassageMode source, PassageMode destination,
                        const Dictionary &dictionary, const TriggerMap &overrides);
std::string passageWords(std::string_view text, bool leftWhole, bool rightWhole, PassageMode source,
                         PassageMode destination, const Dictionary &dictionary, const TriggerMap &overrides,
                         std::vector<SourceFontSpan> *sourceFontSpans = nullptr);
}
