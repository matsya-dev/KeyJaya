// Keep source URL, HTML and plain text associated with one Wayland offer.
// The controller validates origin before READ, and focus before SET. This
// helper never sends keyboard events, uses the primary selection, or logs data.
#include <wayland-client.h>
#include "ext-data-control.h"
#include <array>
#include <cerrno>
#include <charconv>
#include <csignal>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <string>
#include <string_view>
#include <strings.h>
#include <unistd.h>

namespace {
using Offer = ext_data_control_offer_v1;
using Device = ext_data_control_device_v1;
using Source = ext_data_control_source_v1;
struct Formats { std::string html, text, url; };

wl_display *display;
wl_seat *seat;
ext_data_control_manager_v1 *manager;
Offer *current;
unsigned generation;
bool cancelled;
std::string resultText, resultHtml;

[[noreturn]] void fail(const char *err) { std::fprintf(stderr, "KeyJaya: %s\n", err); std::exit(1); }
void syncDisplay() { if (wl_display_roundtrip(display) < 0) fail("Wayland connection lost"); }
void discard(Offer *offer) {
    if (!offer) return;
    delete static_cast<Formats *>(ext_data_control_offer_v1_get_user_data(offer));
    ext_data_control_offer_v1_destroy(offer);
}
void offered(void *p, Offer *, const char *mime) {
    auto &f = *static_cast<Formats *>(p);
    if (std::strcmp(mime, "text/html") == 0) f.html = mime;
    if (!strcasecmp(mime, "text/plain;charset=utf-8") ||
        (!strcasecmp(mime, "text/plain") && f.text.empty())) f.text = mime;
    if (!std::strcmp(mime, "chromium/x-source-url")) f.url = mime;
}
constexpr ext_data_control_offer_v1_listener offerListener{offered};
void addOffer(void *, Device *, Offer *o) {
    ext_data_control_offer_v1_add_listener(o, &offerListener, new Formats);
}
void select(void *, Device *, Offer *o) {
    discard(current);
    current = o;
    ++generation;
}
void finished(void *, Device *) { fail("clipboard device disconnected"); }
void primary(void *, Device *, Offer *o) { discard(o); }
constexpr ext_data_control_device_v1_listener deviceListener{addOffer, select, finished, primary};

void global(void *, wl_registry *r, uint32_t id, const char *name, uint32_t) {
    if (!std::strcmp(name, wl_seat_interface.name)) {
        if (seat) fail("more than one Wayland seat");
        seat = static_cast<wl_seat *>(wl_registry_bind(r, id, &wl_seat_interface, 1));
    } else if (!std::strcmp(name, ext_data_control_manager_v1_interface.name)) {
        manager = static_cast<ext_data_control_manager_v1 *>(
            wl_registry_bind(r, id, &ext_data_control_manager_v1_interface, 1));
    }
}
void removed(void *, wl_registry *, uint32_t) {}
constexpr wl_registry_listener globals{global, removed};

void sendData(void *, Source *, const char *mime, int fd) {
    const auto &data = !std::strcmp(mime, "text/html") ? resultHtml : resultText;
    size_t at = 0;
    alarm(3);
    while (at < data.size()) {
        auto n = write(fd, data.data() + at, data.size() - at);
        if (n < 0 && errno == EINTR) continue;
        if (n <= 0) break;
        at += n;
    }
    close(fd);
    alarm(0);
}
void stop(void *, Source *) { cancelled = true; }
constexpr ext_data_control_source_v1_listener sourceListener{sendData, stop};

std::string contents(const std::string &mime, size_t limit, unsigned epoch) {
    if (mime.empty() || !current || epoch != generation) fail("the copied selection changed or lacks a required format");
    int io[2];
    if (pipe2(io, O_CLOEXEC)) fail("cannot read the selection");
    ext_data_control_offer_v1_receive(current, mime.c_str(), io[1]);
    close(io[1]);
    if (wl_display_flush(display) < 0) fail("cannot request the copied data");
    std::array<char, 4096> chunk;
    std::string data;
    for (;;) {
        auto n = read(io[0], chunk.data(), chunk.size());
        if (n < 0 && errno == EINTR) continue;
        if (n < 0 || data.size() + n > limit) fail("the copied selection exceeds a safe size");
        if (!n) break;
        data.append(chunk.data(), n);
    }
    close(io[0]);
    syncDisplay();
    if (generation != epoch) fail("clipboard changed while reading");
    return data;
}
std::string command() {
    char buf[96];
    if (!fgets(buf, sizeof(buf), stdin)) std::exit(0);
    std::string line(buf);
    if (line.empty() || line.back() != '\n') fail("invalid controller command");
    line.pop_back();
    return line;
}
size_t length(std::string_view value, size_t max, bool allowEmpty = false) {
    size_t n = 0;
    auto [end, error] = std::from_chars(value.begin(), value.end(), n);
    if (error != std::errc{} || end != value.end() || (!allowEmpty && !n) || n > max) fail("invalid replacement size");
    return n;
}
std::string input(size_t n) {
    std::string data(n, '\0');
    if (fread(data.data(), 1, n, stdin) != n) fail("incomplete replacement");
    return data;
}
} // namespace

int main(int argc, char **argv) {
    bool existing = argc == 2 && !std::strcmp(argv[1], "--from-copy");
    if (argc != 1 && !existing) return 2;
    signal(SIGPIPE, SIG_IGN);
    alarm(10);
    display = wl_display_connect(nullptr);
    if (!display) fail("no Wayland compositor");
    auto registry = wl_display_get_registry(display);
    wl_registry_add_listener(registry, &globals, nullptr);
    syncDisplay();
    if (!seat || !manager) fail("compositor has no ext-data-control seat");
    auto device = ext_data_control_manager_v1_get_data_device(manager, seat);
    ext_data_control_device_v1_add_listener(device, &deviceListener, nullptr);
    syncDisplay(); // announce the initial offer, without requesting any of its contents
    puts("READY"); fflush(stdout);
    unsigned baseline = generation;
    if (!existing) {
        if (command() != "ARM") return 2;
        syncDisplay();
        baseline = generation;
        puts("ARMED"); fflush(stdout);
    }
    if (command() != "CAPTURE") return 2;
    syncDisplay();
    if (existing) {
        // Explicit manual copy refers to the offer observed at startup. It
        // must not silently switch to a newer Word copy before the handshake.
        if (generation != baseline) fail("clipboard changed before capture");
    } else {
        while (generation == baseline && wl_display_dispatch(display) >= 0) {}
        if (generation != baseline + 1) fail("ambiguous or missing fresh clipboard offer");
    }
    if (!current) fail("no copied selection");
    const auto target = generation;
    const auto formats = *static_cast<Formats *>(ext_data_control_offer_v1_get_user_data(current));
    if (formats.html.empty() || formats.text.empty() || formats.url.empty()) fail("copy must contain browser HTML, text, and an origin");
    auto sourceUrl = contents(formats.url, 8192, target);
    printf("SOURCE %zu\n", sourceUrl.size()); fwrite(sourceUrl.data(), 1, sourceUrl.size(), stdout); fflush(stdout);
    if (command() != "READ") return 2;
    syncDisplay();
    auto html = contents(formats.html, 512 * 1024, target);
    auto text = contents(formats.text, 4096, target);
    printf("OFFER %zu %zu\n", html.size(), text.size());
    fwrite(html.data(), 1, html.size(), stdout); fwrite(text.data(), 1, text.size(), stdout); fflush(stdout);
    for (auto *blob : {&sourceUrl, &html, &text}) {
        if (!blob->empty()) explicit_bzero(blob->data(), blob->size());
        blob->clear();
    }
    auto next = command();
    if (next.substr(0, 4) != "SET ") return 2;
    auto split = next.find(' ', 4);
    if (split == std::string::npos) return 2;
    resultHtml = input(length(std::string_view(next).substr(4, split - 4), 4096, true));
    resultText = input(length(std::string_view(next).substr(split + 1), 2048));
    syncDisplay();
    if (generation != target) fail("clipboard changed before replacement");
    auto source = ext_data_control_manager_v1_create_data_source(manager);
    ext_data_control_source_v1_add_listener(source, &sourceListener, nullptr);
    if (!resultHtml.empty()) ext_data_control_source_v1_offer(source, "text/html");
    for (auto type : {"text/plain;charset=utf-8", "text/plain"})
        ext_data_control_source_v1_offer(source, type);
    ext_data_control_device_v1_set_selection(device, source);
    syncDisplay();
    puts("SET"); fflush(stdout);
    fclose(stdin); fclose(stdout); fclose(stderr);
    alarm(0);
    // Now only serve the requested replacement. Stop observing other offers.
    ext_data_control_device_v1_destroy(device);
    discard(current);
    while (!cancelled && wl_display_dispatch(display) >= 0) {}
    wl_display_disconnect(display);
}
