#include "prompt_socket.hpp"
#include <json-c/json.h>
#include <array>
#include <cstdint>
#include <memory>

namespace keyjaya::bash {
namespace {
// Read the compositor's focused terminal PID on the gesture itself. A PID
// registered by a background shell is never sufficient to select a prompt.
int focusedPid(json_object *node) {
    json_object *value = nullptr;
    if (json_object_object_get_ex(node, "focused", &value) && json_object_get_boolean(value)) {
        return json_object_object_get_ex(node, "pid", &value) ? json_object_get_int(value) : 0;
    }
    for (auto field : {"nodes", "floating_nodes"}) {
        json_object *children = nullptr;
        if (!json_object_object_get_ex(node, field, &children) || !json_object_is_type(children, json_type_array)) continue;
        for (size_t i = 0; i < json_object_array_length(children); ++i) {
            int pid = focusedPid(json_object_array_get_idx(children, i));
            if (pid > 0) return pid;
        }
    }
    return 0;
}

int terminalWindow() {
    const char *sway = getenv("SWAYSOCK"), *hypr = getenv("HYPRLAND_INSTANCE_SIGNATURE");
    std::string path;
    const bool useSway = sway && *sway == '/';
    if (useSway) {
        path = sway;
    } else if (hypr && *hypr && !strchr(hypr, '/')) {
        path = promptDirectory().parent_path() / "hypr" / hypr / ".socket.sock";
    } else {
        return 0;
    }
    sockaddr_un addr{};
    Fd sock(socket(AF_UNIX, SOCK_STREAM | SOCK_CLOEXEC, 0));
    timeval limit{0, 45000};
    if (sock.fd < 0 || !address(path, addr)) return 0;
    setsockopt(sock.fd, SOL_SOCKET, SO_SNDTIMEO, &limit, sizeof(limit));
    setsockopt(sock.fd, SOL_SOCKET, SO_RCVTIMEO, &limit, sizeof(limit));
    if (connect(sock.fd, reinterpret_cast<sockaddr *>(&addr), sizeof(addr))) return 0;
    std::string json;
    if (useSway) {
        std::array<char, 14> hdr{'i', '3', '-', 'i', 'p', 'c'};
        uint32_t tree = 4, size = 0, type = 0;
        memcpy(hdr.data() + 10, &tree, 4);
        if (send(sock.fd, hdr.data(), hdr.size(), MSG_NOSIGNAL) != ssize_t(hdr.size()) ||
            recv(sock.fd, hdr.data(), hdr.size(), MSG_WAITALL) != ssize_t(hdr.size()) || memcmp(hdr.data(), "i3-ipc", 6)) return 0;
        memcpy(&size, hdr.data() + 6, 4);
        memcpy(&type, hdr.data() + 10, 4);
        if (type != tree || !size || size > 2 * 1024 * 1024) return 0;
        json.resize(size);
        if (recv(sock.fd, json.data(), size, MSG_WAITALL) != size) return 0;
    } else {
        constexpr std::string_view request = "j/activewindow";
        if (send(sock.fd, request.data(), request.size(), MSG_NOSIGNAL) != ssize_t(request.size())) return 0;
        char buf[2048];
        ssize_t count;
        while ((count = recv(sock.fd, buf, sizeof(buf), 0)) > 0 && json.size() < 65536) json.append(buf, count);
        if (count != 0) return 0;
    }
    std::unique_ptr<json_object, decltype(&json_object_put)> root(json_tokener_parse(json.c_str()), json_object_put);
    if (!root) return 0;
    if (useSway) return focusedPid(root.get());
    json_object *pid = nullptr;
    return json_object_object_get_ex(root.get(), "pid", &pid) ? json_object_get_int(pid) : 0;
}
}

bool route(char action, bool ghostty) {
    auto dir = promptDirectory();
    if (ghostty && !dir.empty()) dir.replace_filename("keyjaya-ghostty");
    std::error_code ec;
    if (dir.empty() || std::filesystem::is_empty(dir, ec) || ec) return false;
    const int pid = terminalWindow();
    if (pid <= 0) return false;
    auto path = dir / std::to_string(pid);
    std::filesystem::path active;
    if (ghostty) {
        auto link = dir / (std::to_string(pid) + ".active");
        const auto name = std::filesystem::read_symlink(link, ec);
        if (!ec) {
            if (name.has_parent_path() || !name.string().starts_with(std::to_string(pid) + "-") ||
                name.extension() != ".sock") return false;
            path = dir / name;
            active = std::move(link);
        }
    }
    sockaddr_un addr{};
    if (!address(path, addr)) return false;
    Fd sock(socket(AF_UNIX, SOCK_SEQPACKET | SOCK_CLOEXEC | SOCK_NONBLOCK, 0));
    if (sock.fd < 0 || connect(sock.fd, reinterpret_cast<sockaddr *>(&addr), sizeof(addr))) return false;
    // If Bash is busy or the gesture has no conversion, leave the key alone.
    // Bash changes the buffer only after receiving our commit. A timed-out
    // request can never become a delayed edit beside a literal backtick.
    if (!put(sock.fd, action) || !byte(sock.fd, 'Y', 180) || terminalWindow() != pid) return false;
    if (!active.empty() && !std::filesystem::equivalent(active, path, ec)) return false;
    if (!put(sock.fd, '!')) return false;
    // A TUI may redraw or close its field between prepare and commit. Only an
    // explicit refusal guarantees the original key can be delivered safely.
    return !byte(sock.fd, 'N', 100);
}
}
