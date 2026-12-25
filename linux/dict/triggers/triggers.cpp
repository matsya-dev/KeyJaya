#include "triggers.hpp"
#include <glib.h>
#include <json-c/json.h>
#include <algorithm>
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <memory>
#include <sys/stat.h>
#include <unistd.h>

namespace keyjaya {
std::filesystem::path personalTriggerPath() {
    return std::filesystem::path(g_get_user_config_dir()) / "keyjaya/short-triggers.json";
}

const TriggerMap &bundledTriggers() {
    static const TriggerMap rows = {
#include "../abbreviations.inc"
    };
    return rows;
}

bool validTriggerName(std::string_view key) {
    return !key.empty() && key.size() <= 96 && std::all_of(key.begin(), key.end(),
        [](unsigned char c){ return g_ascii_isalnum(c); });
}

bool validExpansion(std::string_view text) {
    if (text.empty() || text.size() > maxExpansionBytes ||
        !g_utf8_validate(text.data(), text.size(), nullptr)) return false;
    bool visible = false;
    for (const char *p = text.data(); p < text.data()+text.size(); p = g_utf8_next_char(p)) {
        auto c = g_utf8_get_char(p);
        if (g_unichar_iscntrl(c) || c == 0x2028 || c == 0x2029) return false;
        visible |= !g_unichar_isspace(c);
    }
    return visible;
}

PersonalTriggers::PersonalTriggers(std::filesystem::path file): file_(std::move(file)) {}
TriggerMap PersonalTriggers::available() const {
    auto rows = bundledTriggers();
    for (const auto &[key, expansion] : entries_) {
        if (expansion.empty()) rows.erase(key);
        else rows[key] = expansion;
    }
    return rows;
}
bool PersonalTriggers::refresh() {
    struct stat st{};
    if (lstat(file_.c_str(), &st) != 0) {
        if (errno != ENOENT) { error_ = std::strerror(errno); return false; }
        bool changed = !loaded_ || !entries_.empty();
        entries_.clear(); error_.clear(); loaded_ = true; stamp_ = {};
        return changed;
    }
    auto stamp = [](const struct stat &s) -> Stamp {
        return {s.st_ino, static_cast<uint64_t>(s.st_size), s.st_mtim.tv_sec, s.st_mtim.tv_nsec};
    };
    if (loaded_ && stamp(st) == stamp_ && error_.empty()) return false;
    error_ = "Could not read the personal short triggers.";
    int fd = open(file_.c_str(), O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW);
    if (fd < 0) return false;
    std::string data;
    if (!fstat(fd, &st) && S_ISREG(st.st_mode) && st.st_uid == getuid() &&
        st.st_size > 0 && static_cast<size_t>(st.st_size) <= maxTriggerFile) {
        data.resize(st.st_size);
        for (size_t used = 0; used < data.size();) {
            auto n = read(fd, data.data()+used, data.size()-used);
            if (n < 0 && errno == EINTR) continue;
            if (n <= 0) { data.clear(); break; }
            used += n;
        }
    }
    close(fd);
    if (data.empty()) return false;
    auto parser = std::unique_ptr<json_tokener, decltype(&json_tokener_free)>(json_tokener_new_ex(4),json_tokener_free);
    if (!parser) return false;
    json_tokener_set_flags(parser.get(), JSON_TOKENER_STRICT | JSON_TOKENER_VALIDATE_UTF8);
    auto doc = std::unique_ptr<json_object, decltype(&json_object_put)>(
        json_tokener_parse_ex(parser.get(), data.data(), data.size()), json_object_put);
    if (!doc || json_tokener_get_error(parser.get()) != json_tokener_success ||
        json_tokener_get_parse_end(parser.get()) != data.size() || !json_object_is_type(doc.get(), json_type_object)) return false;
    TriggerMap rows;
    json_object_object_foreach(doc.get(), key, value) {
        if (!validTriggerName(key)) return false;
        if (json_object_is_type(value, json_type_null)) {
            rows.emplace(key, "");
            continue;
        }
        if (!json_object_is_type(value, json_type_string)) return false;
        std::string text(json_object_get_string(value), json_object_get_string_len(value));
        if (!validExpansion(text)) return false;
        rows.emplace(key,std::move(text));
    }
    bool changed = !loaded_ || entries_ != rows;
    entries_ = std::move(rows); stamp_ = stamp(st); loaded_ = true; error_.clear();
    return changed;
}
}
