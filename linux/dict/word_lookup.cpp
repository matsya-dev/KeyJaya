// One on-device lookup per invocation. No token or document data is logged.
#include "dictionary.hpp"
#include "passage_words.hpp"
#include "scripture.hpp"
#include "numbers.hpp"
#include "triggers.hpp"
#include <poll.h>
#include <sys/inotify.h>
#include <unistd.h>
#include <cerrno>
#include <glib.h>
#include <json-c/json.h>
#include <algorithm>
#include <cstdint>
#include <iostream>
#include <memory>
#include <optional>
#include <string_view>

namespace {
using Json = std::unique_ptr<json_object, decltype(&json_object_put)>;
constexpr std::string_view extensionOrigin = "chrome-extension://bbhieakoiaichiopembhhleabgmladdp/";
constexpr uint32_t maxRequest = 64*1024;

// Chromium starts this same binary with the extension origin as argv[1].
// Its protocol uses a native-endian length and one UTF-8 JSON object.
std::optional<std::string> readMessage(bool &scripture, bool &styled, std::vector<std::string> &batch) {
    uint32_t size = 0;
    if (!std::cin.read(reinterpret_cast<char *>(&size), sizeof(size)) || size == 0 || size > maxRequest) return {};
    std::string data(size, '\0');
    if (!std::cin.read(data.data(), size)) return {};
    std::unique_ptr<json_tokener,decltype(&json_tokener_free)> parser(json_tokener_new_ex(4), json_tokener_free);
    if (!parser) return {};
    json_tokener_set_flags(parser.get(), JSON_TOKENER_STRICT | JSON_TOKENER_VALIDATE_UTF8);
    Json object(json_tokener_parse_ex(parser.get(), data.data(), size), json_object_put);
    json_object *field = nullptr;
    if (!object || json_tokener_get_error(parser.get()) != json_tokener_success ||
        json_tokener_get_parse_end(parser.get()) != size || !json_object_is_type(object.get(), json_type_object) ||
        json_object_object_length(object.get()) != 1) return {};
    if (json_object_object_get_ex(object.get(), "watchTriggers", &field) &&
        json_object_is_type(field, json_type_boolean) && json_object_get_boolean(field)) return std::string{};
    styled = json_object_object_get_ex(object.get(), "styledWords", &field);
    if (styled || json_object_object_get_ex(object.get(), "words", &field)) {
        if (!json_object_is_type(field, json_type_array)) return {};
        const auto count = json_object_array_length(field);
        if (count < 3 || count > 98) return {};
        for (size_t i = 0; i < count; ++i) {
            auto *entry = json_object_array_get_idx(field, i);
            if (!json_object_is_type(entry, json_type_string)) return {};
            std::string value(json_object_get_string(entry), json_object_get_string_len(entry));
            if (value.empty() || value.size() > 384 || value.find('\0') != value.npos) return {};
            if (i == 0 && value != "balaram" && value != "unicode" && value != "unknown") return {};
            if (i == 1 && value != "balaram" && value != "unicode" && value != "plain") return {};
            bool needLetter = true;
            for (auto ch = value.c_str(); *ch; ch = g_utf8_next_char(ch)) {
                auto letter = g_utf8_get_char(ch);
                if (i >= 2 && !needLetter && (letter == '-' || letter == U'‑' || letter == U'–')) {
                    needLetter = true;
                    continue;
                }
                if (!g_unichar_isalnum(letter) && !g_unichar_ismark(letter)) return {};
                needLetter = false;
            }
            if (needLetter) return {};
            batch.push_back(std::move(value));
        }
        return std::string{};
    }
    styled = json_object_object_get_ex(object.get(), "styledReference", &field);
    scripture = styled || json_object_object_get_ex(object.get(), "reference", &field);
    if ((!scripture && !json_object_object_get_ex(object.get(), "token", &field)) ||
        !json_object_is_type(field, json_type_string)) return {};
    std::string token(json_object_get_string(field), json_object_get_string_len(field));
    if (token.empty() || token.size() > 256) return {};
    if (scripture) return keyjaya::scripture_detail::parse(token) ? std::optional(token) : std::nullopt;
    if (!keyjaya::spellNumber(token).empty()) return token;
    bool needLetter = true;
    for (size_t i = 0; i < token.size();) {
        if (g_ascii_isalpha(token[i])) { needLetter = false; ++i; continue; }
        const auto rest = std::string_view(token).substr(i);
        size_t dash = rest.starts_with("-") ? 1 : rest.starts_with("‑") || rest.starts_with("–") ? 3 : 0;
        if (needLetter || !dash) return {};
        needLetter = true;
        i += dash;
    }
    if (needLetter) return {};
    return token;
}

std::optional<std::string> readLine(bool trigger) {
    std::string token;
    for (char ch; std::cin.get(ch); ) {
        if (ch == '\n') break;
        if (token.size() >= 384 || ch == '\0') return {};
        token.push_back(ch);
    }
    if (trigger) return keyjaya::validTriggerName(token) ? std::optional(token) : std::nullopt;
    if (token.empty() || !g_utf8_validate(token.c_str(), token.size(), nullptr) ||
        g_utf8_strlen(token.c_str(), token.size()) > 96) return {};
    for (const char *p = token.c_str(); *p; p = g_utf8_next_char(p))
        if (!g_unichar_isalpha(g_utf8_get_char(p)) && !g_unichar_ismark(g_utf8_get_char(p))) return {};
    return token;
}

bool writeMessage(json_object *object) {
    size_t len = 0;
    const char *buf = json_object_to_json_string_length(object, JSON_C_TO_STRING_PLAIN, &len);
    if (len > 1024*1024 || !buf) return false;
    auto size = static_cast<uint32_t>(len);
    return bool(std::cout.write(reinterpret_cast<const char *>(&size), sizeof(size)).write(buf, size).flush());
}

// The extension shares one read-only subscription among its open Word editors.
// Chromium closes stdin when the last subscriber leaves or the browser exits.
int watchTriggers() {
    const auto path = keyjaya::personalTriggerPath();
    keyjaya::PersonalTriggers personal(path);
    bool first = true;
    // Watch the directory because the editor atomically replaces the file.
    // Until the first save creates that directory, check occasionally.
    const int notify = inotify_init1(IN_NONBLOCK | IN_CLOEXEC);
    int watch = -1;
    pollfd fds[] = {{STDIN_FILENO, POLLIN, 0}, {notify, POLLIN, 0}};
    for (;;) {
        if (watch < 0 && notify >= 0)
            watch = inotify_add_watch(notify, path.parent_path().c_str(),
                IN_CLOSE_WRITE | IN_MOVED_TO | IN_MOVED_FROM | IN_DELETE | IN_MOVE_SELF | IN_DELETE_SELF);
        if (personal.refresh() || first) {
            first = false;
            Json message(json_object_new_object(), json_object_put);
            auto *entries = json_object_new_array();
            json_object_object_add(message.get(), "triggers", entries);
            for (const auto &[key, value] : personal.entries()) {
                auto *pair = json_object_new_array();
                json_object_array_add(pair, json_object_new_string(key.c_str()));
                json_object_array_add(pair, value.empty() ? nullptr : json_object_new_string(value.c_str()));
                json_object_array_add(entries, pair);
            }
            if (!writeMessage(message.get())) return 1;
        }
        const int result = poll(fds, 2, watch < 0 ? 250 : -1);
        if (result < 0) {
            if (errno == EINTR) continue;
            return 1;
        }
        if (fds[0].revents) return 0;
        if (fds[1].revents & POLLIN) {
            alignas(inotify_event) char buffer[4096];
            const auto count = read(notify, buffer, sizeof(buffer));
            for (ssize_t offset = 0; offset < count;) {
                const auto *event = reinterpret_cast<const inotify_event *>(buffer + offset);
                if (event->mask & IN_MOVE_SELF) inotify_rm_watch(notify, event->wd);
                if (event->wd == watch && (event->mask & (IN_IGNORED | IN_MOVE_SELF | IN_DELETE_SELF))) watch = -1;
                offset += sizeof(inotify_event) + event->len;
            }
        }
    }
}

bool writeCandidates(const std::vector<std::string> &forms, bool italic, bool current) {
    Json object(json_object_new_object(), json_object_put);
    json_object_object_add(object.get(), "italic", json_object_new_boolean(italic));
    json_object_object_add(object.get(), "current", json_object_new_boolean(current));
    auto *arr = json_object_new_array();
    json_object_object_add(object.get(), "candidates", arr);
    for (const auto &form : forms) json_object_array_add(arr, json_object_new_string_len(form.data(), form.size()));
    return writeMessage(object.get());
}
}

int main(int argc, char **argv) {
    const bool native = argc == 2 && argv[1] == extensionOrigin;
    const bool setting = argc == 2 && std::string_view(argv[1]) == "--trigger-setting";
    const bool trigger = setting || (argc == 2 && std::string_view(argv[1]) == "--personal-trigger");
    if (argc != 1 && !native && !trigger) return 2;
    try {
        bool scripture = false, styled = false;
        std::vector<std::string> batch;
        auto token = native ? readMessage(scripture, styled, batch) : readLine(trigger);
        if (!token) return 2;
        if (native && token->empty() && batch.empty()) return watchTriggers();
        if (trigger) {
            keyjaya::PersonalTriggers personal;
            personal.refresh();
            auto row = personal.entries().find(*token);
            if (setting) {
                // null inherits the factory entry, false disables it, a string overrides it.
                Json result(row == personal.entries().end() ? nullptr : row->second.empty()
                    ? json_object_new_boolean(false) : json_object_new_string(row->second.c_str()), json_object_put);
                std::cout << json_object_to_json_string_ext(result.get(), JSON_C_TO_STRING_PLAIN);
            } else if (row != personal.entries().end()) std::cout << row->second;
            return 0;
        }
        std::error_code ec;
        const auto self = std::filesystem::read_symlink("/proc/self/exe", ec);
        const auto bundled = self.parent_path().parent_path().parent_path() / "share/fcitx5/keyjaya";
        const auto data = !ec && self.parent_path().filename() == "keyjaya"
            ? bundled : std::filesystem::path(KEYJAYA_INSTALLED_DATA);
        const keyjaya::Dictionary dictionary(data);
        if (!batch.empty()) {
            auto mode = [](const std::string &value) {
                if (value == "balaram") return keyjaya::PassageMode::Legacy;
                if (value == "plain") return keyjaya::PassageMode::Plain;
                if (value == "unknown") return keyjaya::PassageMode::Auto;
                return keyjaya::PassageMode::Unicode;
            };
            keyjaya::PersonalTriggers personal;
            personal.refresh();
            Json result(json_object_new_array(), json_object_put);
            const auto source = mode(batch[0]), destination = mode(batch[1]);
            for (size_t i = 2; i < batch.size(); ++i) {
                const auto &token = batch[i];
                auto convert = [&](keyjaya::PassageMode to) {
                    return keyjaya::passageWords(token, true, true, source, to, dictionary, personal.entries());
                };
                const auto text = convert(destination);
                auto *value = json_object_new_string_len(text.data(), text.size());
                if (styled) {
                    const auto setting = personal.entries().find(token);
                    const bool trigger = setting == personal.entries().end() ? !dictionary.abbreviation(token).empty()
                                                                            : !setting->second.empty();
                    // Use the same input spelling as a single Ctrl tap. Already-encoded
                    // text needs decoding in its source font before the editorial lookup.
                    std::string spelling = token;
                    if (!g_str_is_ascii(token.c_str()))
                        spelling = destination == keyjaya::PassageMode::Unicode ? text : convert(keyjaya::PassageMode::Unicode);
                    for (const std::string_view dash : {"‑", "–"}) {
                        for (size_t p = 0; (p = spelling.find(dash, p)) != spelling.npos; ++p)
                            spelling.replace(p, dash.size(), "-");
                    }
                    auto *pair = json_object_new_array();
                    json_object_array_add(pair, value);
                    json_object_array_add(pair, json_object_new_boolean(!trigger && dictionary.italicWord(spelling)));
                    value = pair;
                }
                json_object_array_add(result.get(), value);
            }
            return writeMessage(result.get()) ? 0 : 1;
        }
        if (scripture) {
            std::vector<keyjaya::ItalicRange> italics;
            const auto passage = dictionary.scripture(*token, styled ? &italics : nullptr);
            Json response(json_object_new_object(), json_object_put);
            if (styled) {
                auto *runs = json_object_new_array();
                auto append = [&](size_t begin, size_t end, bool italic) {
                    if (begin == end) return;
                    auto *run = json_object_new_array();
                    json_object_array_add(run, json_object_new_string_len(passage.data() + begin, end - begin));
                    json_object_array_add(run, json_object_new_boolean(italic));
                    json_object_array_add(runs, run);
                };
                size_t start = 0;
                for (const auto &range : italics) {
                    append(start, range.begin, false);
                    append(range.begin, range.end, true);
                    start = range.end;
                }
                append(start, passage.size(), false);
                json_object_object_add(response.get(), "runs", runs);
            } else json_object_object_add(response.get(), "passage", json_object_new_string_len(passage.data(), passage.size()));
            return writeMessage(response.get()) ? 0 : 1;
        }
        const auto words = dictionary.candidates(*token);
        if (native) return writeCandidates(words, dictionary.italicWord(*token), dictionary.preferred(*token) == *token) ? 0 : 1;
        for (const auto &word : words) std::cout << word << '\n';
        return 0;
    } catch (const std::exception &) {
        return 1;
    }
}
