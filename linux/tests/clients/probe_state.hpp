#pragma once

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <string>
#include <utility>

// The runner gives each probe its own private directory. Publish complete
// snapshots with rename so the driver cannot mistake a partial write for a failure.
class ProbeState {
public:
    explicit ProbeState(std::string path) : path_(std::move(path)) {}

    // A test may request an application-side edit without sending a key.
    // The driver atomically publishes a Unicode character offset in this file.
    int takeEditOffset() const {
        const auto path = path_ + ".edit";
        std::ifstream command(path);
        if (!command) return -1;
        int offset = -1;
        if (!(command >> offset) || offset < 0 || std::remove(path.c_str()) != 0)
            std::abort();
        return offset;
    }

    void publish(bool focused, const std::string &text, int caret,
                 const std::string &selection, const std::string &italicText = {}, const std::string &legacyText = {}) {
        const auto json = std::string("{\"focused\":") + (focused ? "true" : "false") +
                          ",\"text\":" + quoted(text) + ",\"caret\":" +
                          std::to_string(caret) + ",\"selection\":" + quoted(selection) +
                          ",\"italic\":" + quoted(italicText) + ",\"legacy\":" + quoted(legacyText) + "}\n";
        if (json == previous_) return;
        const auto tmp = path_ + ".tmp";
        std::ofstream stream(tmp, std::ios::binary | std::ios::trunc);
        stream << json;
        stream.close();
        if (!stream || std::rename(tmp.c_str(), path_.c_str()) != 0) {
            std::fprintf(stderr, "Could not publish probe state to %s\n", path_.c_str());
            std::exit(EXIT_FAILURE);
        }
        previous_ = json;
    }

private:
    static std::string quoted(const std::string &s) {
        constexpr char hex[] = "0123456789abcdef";
        std::string out = "\"";
        for (unsigned char c : s) {
            if (c == '"' || c == '\\') out += '\\';
            if (c < 0x20) {
                out += "\\u00";
                out += hex[c >> 4];
                out += hex[c & 15];
            } else {
                out += static_cast<char>(c);
            }
        }
        return out + '"';
    }
    std::string path_;
    std::string previous_;
};
