#pragma once
#include <string>
#include <string_view>

namespace keyjaya {
enum class PassageEncoding { Unicode, Legacy };
std::string convertPassageEncoding(std::string_view text, PassageEncoding destination);
}
