// Private local transport between Fcitx and an opted-in Bash prompt.
#pragma once
#include <cerrno>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <string>
#include <poll.h>
#include <sys/socket.h>
#include <sys/un.h>
#include <unistd.h>

namespace keyjaya::bash {
struct Fd {
    int fd = -1;
    explicit Fd(int value = -1) : fd(value) {}
    ~Fd() { if (fd >= 0) close(fd); }
    Fd(const Fd &) = delete;
    Fd &operator=(const Fd &) = delete;
};
inline std::filesystem::path promptDirectory() {
    const char *run = getenv("XDG_RUNTIME_DIR");
    return run && *run == '/' ? std::filesystem::path(run) / "keyjaya-bash" : std::filesystem::path{};
}
inline bool address(const std::string &path, sockaddr_un &addr) {
    if (path.empty() || path.size() >= sizeof(addr.sun_path)) return false;
    addr.sun_family = AF_UNIX;
    memcpy(addr.sun_path, path.c_str(), path.size() + 1);
    return true;
}
inline bool readable(int fd, int ms) {
    pollfd p{fd, POLLIN, 0};
    return poll(&p, 1, ms) == 1 && (p.revents & POLLIN);
}
inline bool byte(int fd, char expected, int ms) {
    char value;
    return readable(fd, ms) && recv(fd, &value, 1, MSG_DONTWAIT) == 1 && value == expected;
}
inline bool put(int fd, char value) {
    return send(fd, &value, 1, MSG_NOSIGNAL | MSG_DONTWAIT) == 1;
}
}
