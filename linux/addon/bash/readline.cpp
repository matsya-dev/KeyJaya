#include "prompt_socket.hpp"
#include "../legacy.hpp"
#include "../target.hpp"
#include <fcitx-utils/standardpaths.h>
#include <readline/readline.h>
#include <sys/ioctl.h>
#include <sys/stat.h>
#include <fstream>

extern "C" {
extern int interactive_shell, executing_builtin, bash_readline_initialized;
void initialize_readline(void);
void check_signals(void);
}

namespace {
using namespace keyjaya;
using namespace keyjaya::bash;

struct Change {
    int start, originalPoint;
    std::string original, shown;
    std::vector<std::string> choices;
    size_t next;
    char action;
};

std::optional<Change> previous;
std::optional<Dictionary> dictionary;
PersonalTriggers personal;
ControlReader controls;
rl_vintfunc_t *prep = nullptr;
rl_voidfunc_t *deprep = nullptr;
rl_hook_func_t *otherEvents = nullptr;
int listener = -1, oldTimeout = 0;
pid_t shellPid;
std::string endpoint;

// Only a standalone Foot maps a window PID to a single terminal.
pid_t terminalPid() {
    const pid_t pid = getppid();
    const auto proc = std::filesystem::path("/proc") / std::to_string(pid);
    std::error_code ec;
    if (std::filesystem::read_symlink(proc / "exe", ec).filename() != "foot") return 0;
    std::ifstream args(proc / "cmdline");
    if (!args) return 0;
    for (std::string arg; std::getline(args, arg, '\0');) {
        if (arg == "--server" || arg.starts_with("--server=")) return 0;
        if (arg.starts_with('-') && !arg.starts_with("--")) {
            // A short server option can be grouped or carry its socket path.
            // Stop before any short option's argument (e.g. -ffont:size=12).
            const auto option = arg.find_first_of("cofwWtTaDpdls", 1);
            if (option != arg.npos && arg[option] == 's') return 0;
        }
    }
    return pid;
}

bool foregroundPrompt() {
    return getpid() == shellPid && !executing_builtin && rl_instream &&
           tcgetpgrp(fileno(rl_instream)) == getpgrp();
}

bool normalPrompt() {
    auto map = rl_get_keymap();
    return foregroundPrompt() &&
           (map == rl_get_keymap_by_name("emacs-standard") || map == rl_get_keymap_by_name("vi-insertion")) &&
           !RL_ISSTATE(RL_STATE_ISEARCH | RL_STATE_NSEARCH | RL_STATE_SEARCH | RL_STATE_MOREINPUT |
                       RL_STATE_COMPLETING | RL_STATE_MULTIKEY | RL_STATE_SIGHANDLER | RL_STATE_DONE |
                       RL_STATE_READSTR | RL_STATE_MACROINPUT | RL_STATE_NUMERICARG | RL_STATE_METANEXT);
}

// Readline replaces rl_last_func on ordinary edits and cursor movement.
int editMarker(int, int) { return 0; }

bool current(std::string_view line) {
    return previous && rl_last_func == editMarker &&
           size_t(rl_point) == previous->start + previous->shown.size() &&
           line.substr(previous->start, previous->shown.size()) == previous->shown;
}

std::optional<Change> plan(char action) {
    const bool settingsChanged = controls.refresh();
    if (settingsChanged || action == 'w' || action == 'l') previous.reset();
    if (action == 'w') action = 'W';
    if (action == 'l') action = 'L';
    const auto &ctl = controls.get();
    if (ctl.paused || rl_mark_active_p() || rl_point < 0 || rl_point > rl_end) return {};
    const std::string_view line(rl_line_buffer, rl_end);
    if (!current(line)) previous.reset();
    if (action == 'U') return previous;
    if (previous && action == 'W' && previous->action == action) return previous;

    int start = rl_point, end = rl_point;
    std::vector<std::string> choices;
    if (action == 'L') {
        if (!start || ctl.mode == OutputMode::Plain) return {};
        do {
            --start;
        } while (start && (static_cast<unsigned char>(line[start]) & 0xc0) == 0x80);
        const auto symbol = line.substr(start, end - start);
        if (!fcitx::utf8::validate(symbol)) return {};
        auto next = cycleLetterMode(symbol, ctl.mode == OutputMode::Balaram);
        if (next.empty()) return {};
        choices.push_back(std::move(next));
    } else if (action == 'W') {
        if (!fcitx::utf8::validate(line)) return {};
        // Readline uses byte offsets, Fcitx uses character offsets.
        const auto cursor = fcitx::utf8::length(line.substr(0, rl_point));
        fcitx::SurroundingText surrounding;
        surrounding.setText(std::string(line), cursor, cursor);
        const auto token = tokenAtCaret(surrounding, asciiAlnum);
        const auto ref = scriptureAt(surrounding, cursor);
        if (!token || (ref && *ref != *token)) return {};
        start = byteOffset(line, token->start);
        end = start + token->text.size();
        choices = terminalChoices(token->text, *dictionary, personal, ctl.mode, !ref);
        if (choices.empty()) return {};
    } else {
        return {};
    }

    std::string source(line.substr(start, end - start));
    Change edit{start, rl_point, source, source, std::move(choices), 0, action};
    if (previous && previous->action == 'L' && action == 'L') {
        edit.original = previous->original;
        edit.originalPoint = previous->originalPoint;
    }
    return edit;
}

void apply(Change edit, bool undo) {
    const auto &replacement = undo ? edit.original : edit.choices[edit.next];
    rl_begin_undo_group();
    rl_delete_text(edit.start, edit.start + edit.shown.size());
    rl_point = edit.start;
    rl_insert_text(replacement.c_str());
    rl_end_undo_group();
    if (undo) {
        rl_point = edit.originalPoint;
        previous.reset();
    } else {
        edit.shown = replacement;
        edit.next = (edit.next + 1) % edit.choices.size();
        previous = std::move(edit);
    }
    rl_last_func = editMarker;
    rl_redisplay();
}

int events() {
    // With a Readline event hook, Bash must still dispatch a pending Ctrl+C.
    check_signals();
    const int result = otherEvents ? otherEvents() : 0;
    if (listener < 0 || !readable(listener, 0) || !normalPrompt()) return result;
    // Consume earlier terminal input before looking at the caret for this tap.
    int queued = 0;
    if (ioctl(fileno(rl_instream), FIONREAD, &queued) < 0 || queued || rl_pending_input) return result;

    Fd peer(accept4(listener, nullptr, nullptr, SOCK_CLOEXEC | SOCK_NONBLOCK));
    if (peer.fd < 0) return result;
    try {
        char action;
        if (!readable(peer.fd, 15) || recv(peer.fd, &action, 1, 0) != 1) return result;
        auto edit = plan(action);
        if (edit && put(peer.fd, 'Y') && byte(peer.fd, '!', 100) && normalPrompt()) {
            apply(std::move(*edit), action == 'U');
            put(peer.fd, 'D');
        }
    } catch (const std::exception &) {
        previous.reset();
    }
    return result;
}

void stopListening() {
    if (listener < 0) return;
    if (getpid() == shellPid) unlink(endpoint.c_str());
    close(listener);
    listener = -1;
    if (rl_event_hook == events) rl_event_hook = otherEvents;
    rl_set_keyboard_input_timeout(oldTimeout);
    previous.reset();
}

void prepare(int meta) {
    prep(meta);
    if (listener >= 0 || !foregroundPrompt()) return;
    const auto tmp = endpoint + "." + std::to_string(shellPid);
    sockaddr_un addr{};
    if (!address(tmp, addr)) return;
    int fd = socket(AF_UNIX, SOCK_SEQPACKET | SOCK_NONBLOCK | SOCK_CLOEXEC, 0);
    if (fd < 0) return;
    unlink(tmp.c_str());
    if (bind(fd, reinterpret_cast<sockaddr *>(&addr), sizeof(addr)) || listen(fd, 2) ||
        rename(tmp.c_str(), endpoint.c_str())) {
        close(fd);
        unlink(tmp.c_str());
        return;
    }
    listener = fd;
    otherEvents = rl_event_hook;
    oldTimeout = rl_set_keyboard_input_timeout(15000);
    rl_event_hook = events;
}

void unprepare() {
    stopListening();
    deprep();
}
}

extern "C" int keyjaya_bash_enable() {
    if (prep) return 0;
    try {
        const auto pid = terminalPid();
        const auto dir = promptDirectory();
        if (!interactive_shell || !pid || dir.empty() || !isatty(STDIN_FILENO)) {
            fprintf(stderr, "KeyJaya requires an interactive Bash started by a standalone Foot window.\n");
            return 1;
        }
        if (mkdir(dir.c_str(), 0700) && errno != EEXIST) return 1;
        struct stat st{};
        if (lstat(dir.c_str(), &st) || !S_ISDIR(st.st_mode) || st.st_uid != getuid() || (st.st_mode & 0077)) return 1;
        const auto file = fcitx::StandardPaths::global().locate(
            fcitx::StandardPathsType::PkgData, "keyjaya/conversion.idx");
        if (file.empty()) return 1;
        dictionary.emplace(file.parent_path());
        shellPid = getpid();
        endpoint = dir / std::to_string(pid);
        if (!bash_readline_initialized) initialize_readline();
        prep = rl_prep_term_function;
        deprep = rl_deprep_term_function;
        rl_prep_term_function = prepare;
        rl_deprep_term_function = unprepare;
        return 0;
    } catch (const std::exception &e) {
        fprintf(stderr, "KeyJaya: %s\n", e.what());
        return 1;
    }
}

extern "C" void keyjaya_bash_disable() {
    if (!prep) return;
    stopListening();
    if (rl_prep_term_function == prepare) rl_prep_term_function = prep;
    if (rl_deprep_term_function == unprepare) rl_deprep_term_function = deprep;
    if (rl_last_func == editMarker) rl_last_func = nullptr;
    prep = nullptr;
    dictionary.reset();
}
