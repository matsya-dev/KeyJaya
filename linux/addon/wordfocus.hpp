// A Word extension may claim its own focused editor, so Fcitx must leave its
// gestures untouched. The active desktop window is rechecked by the per-port
// host; no text, keys or app names are sent to it.
#pragma once
#include <charconv>
#include <cstdlib>
#include <cstring>
#include <fcntl.h>
#include <poll.h>
#include <string>
#include <string_view>
#include <sys/socket.h>
#include <sys/stat.h>
#include <sys/un.h>
#include <time.h>
#include <unistd.h>

namespace keyjaya {
inline bool plausibleWordClient(std::string_view app, std::string_view frontend) {
    // Native Wayland input contexts may omit the application name. In that
    // case the host still verifies the actual Chromium window at key time.
    if (app.empty()) return frontend=="wayland" || frontend=="wayland_v2";
    if (app=="chromium" || app=="chrome" || app=="org.chromium.Chromium" || app=="com.google.Chrome" ||
        app=="chromium-browser" || app=="google-chrome" ||
        app=="google-chrome-stable" || app=="microsoft-edge" || app=="microsoft-edge-stable") return true;
    for (std::string_view prefix : {"chrome-", "msedge-"}) {
        if (!app.starts_with(prefix)) continue;
        const auto rest=app.substr(prefix.size());
        // An extension-created popup uses a Chromium application ID. This
        // preliminary check only permits consulting the native host, which
        // verifies the exact installed Word launcher and focused window.
        if (prefix=="chrome-" && rest.size()>33 && rest.size()<=64 && rest[32]=='-' &&
            rest.substr(0,32).find_first_not_of("abcdefghijklmnop")==rest.npos) return true;
        const auto sep=rest.find("__");
        if (sep==rest.npos) continue;
        const auto host=rest.substr(0,sep);
        return host=="word.cloud.microsoft" || host=="word.office.com" || host=="onedrive.live.com" ||
               host=="word-edit.officeapps.live.com" || host.ends_with(".word-edit.officeapps.live.com");
    }
    return false;
}

struct FocusFd {
    int fd;
    ~FocusFd(){ if(fd>=0) close(fd); }
};

inline bool focusedWordEditor(const char *runtime) {
    if (!runtime || runtime[0]!='/') return false;
    const std::string root(runtime);
    const auto file=root+"/keyjaya-word-focus-v1";
    FocusFd record{open(file.c_str(),O_RDONLY|O_CLOEXEC|O_NOFOLLOW|O_NONBLOCK)};
    if (record.fd<0) return false;
    struct stat r{}, d{};
    if(fstat(record.fd,&r) || !S_ISREG(r.st_mode) || r.st_uid!=getuid() ||
       (r.st_mode&0077) || r.st_size<=0 || r.st_size>64 ||
       lstat(runtime,&d) || !S_ISDIR(d.st_mode) || d.st_uid!=getuid() || (d.st_mode&0077)) return false;
    char data[65]; const auto count=read(record.fd,data,sizeof(data));
    if (count!=r.st_size || data[count-1]!='\n') return false;
    int pid=0; long long expiry=0;
    auto a=std::from_chars(data,data+count-1,pid);
    if(a.ec!=std::errc{} || pid<=0 || a.ptr==data+count-1 || *a.ptr!=' ') return false;
    auto b=std::from_chars(a.ptr+1,data+count-1,expiry);
    if(b.ec!=std::errc{} || b.ptr==data+count-1 || *b.ptr!=' ') return false;
    std::string_view detected(b.ptr+1, (data+count-1)-(b.ptr+1));
    auto valid=[](std::string_view mode){return mode=="unknown" || mode=="balaram" || mode=="unicode";};
    const auto sep=detected.find(' ');
    if(!valid(detected.substr(0,sep)) || (sep!=detected.npos && detected.substr(sep+1)!="plain" && !valid(detected.substr(sep+1)))) return false;
    struct timespec ts{};
    if(clock_gettime(CLOCK_MONOTONIC,&ts)) return false;
    long long now=static_cast<long long>(ts.tv_sec)*1'000'000'000LL+ts.tv_nsec;
    if(expiry<=now || expiry>now+1'800'000'000LL) return false;
    struct sockaddr_un addr{};
    std::string path=root+"/keyjaya-word-focus-"+std::to_string(pid)+".sock";
    if(path.size()>=sizeof(addr.sun_path)) return false;
    addr.sun_family=AF_UNIX;
    std::memcpy(addr.sun_path,path.c_str(),path.size()+1);
    FocusFd s{socket(AF_UNIX,SOCK_STREAM|SOCK_CLOEXEC|SOCK_NONBLOCK,0)};
    if(s.fd<0 || connect(s.fd,reinterpret_cast<sockaddr*>(&addr),sizeof(addr))!=0) return false;
    struct ucred cred{}; socklen_t len=sizeof(cred);
    if(getsockopt(s.fd,SOL_SOCKET,SO_PEERCRED,&cred,&len)<0 ||
       len!=sizeof(cred) || cred.uid!=getuid() || cred.pid!=pid) return false;
    struct pollfd pfd{s.fd,POLLIN,0};
    if(poll(&pfd,1,25)<=0 || !(pfd.revents&POLLIN)) return false;
    char answer=0;
    return recv(s.fd,&answer,1,0)==1 && answer=='1';
}
} // namespace keyjaya
