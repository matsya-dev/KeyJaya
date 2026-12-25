#pragma once

#include <cstdint>
#include <filesystem>
#include <map>
#include <string>
#include <string_view>

namespace keyjaya {
using TriggerMap = std::map<std::string, std::string, std::less<>>;
inline constexpr size_t maxTriggerFile = 512 * 1024;
inline constexpr size_t maxExpansionBytes = 1024;

std::filesystem::path personalTriggerPath();
const TriggerMap &bundledTriggers();
bool validTriggerName(std::string_view key);
bool validExpansion(std::string_view text);

class PersonalTriggers {
public:
    explicit PersonalTriggers(std::filesystem::path file = personalTriggerPath());
    // Returns true on the first read and when the effective snapshot changes.
    bool refresh();
    // User overrides only. An empty value suppresses a bundled trigger.
    const TriggerMap &entries() const { return entries_; }
    TriggerMap available() const;
    const std::string &error() const { return error_; }
private:
    std::filesystem::path file_;
    TriggerMap entries_;
    std::string error_;
    struct Stamp {
        uint64_t inode, size;
        int64_t seconds, nanos;
        bool operator==(const Stamp &) const = default;
    };
    Stamp stamp_{};
    bool loaded_ = false;
};
}
