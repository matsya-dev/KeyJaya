#pragma once

#include <cstdint>

namespace keyjaya {

// Private agreement between this addon and the opt-in KeyJaya Qt frontend.
// Before reporting surrounding text, the frontend verifies the native selection
// and both UTF-16 positions against the exact paragraph it is reporting.
// Without that guarantee an out-of-block anchor can look like a collapsed caret.
//
// Fcitx 5.1.24 allocates public capability bits only through 41. There is no
// upstream allocation for this private bit. Review it when updating Fcitx.
// The D-Bus frontend accepts flags only from the owner of an input context
// and intersects them with the mask that owner explicitly declared supported.
inline constexpr std::uint64_t verifiedQtSelection = std::uint64_t{1} << 63;

} // namespace keyjaya
