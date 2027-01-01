#pragma once
#include "shortcut.hpp"
#include <json-c/json.h>
#include <cstdlib>
#include <fcntl.h>
#include <memory>
#include <string>
#include <string_view>
#include <sys/stat.h>
#include <unistd.h>

namespace keyjaya {
enum class OutputMode { Unicode, Balaram, Plain };
struct ControlSettings {
    OutputMode mode=OutputMode::Unicode;
    bool paused=false;
    std::string wordKey="ControlLeft", letterKey="Backquote";
    bool spelling=false, contractions=false;
    auto otherCtrl() const {return wordKey=="ControlRight" ? FcitxKey_Control_L : FcitxKey_Control_R;}
    bool automatic=true;
    bool operator==(const ControlSettings &) const = default;
};
class ControlReader {
    struct Stamp {
        unsigned long long ino=0;
        long sec=0, nsec=0;
        bool operator==(const Stamp &) const = default;
    };
    static Stamp stamp(const struct stat &s){return {s.st_ino,s.st_mtim.tv_sec,s.st_mtim.tv_nsec};}
    static std::string configPath() {
        if (const char *p=getenv("XDG_CONFIG_HOME"); p && *p=='/') return std::string(p)+"/keyjaya/control.json";
        if (const char *p=getenv("HOME"); p && *p=='/') return std::string(p)+"/.config/keyjaya/control.json";
        return {};
    }
    std::string config_=configPath(), restart_=[]{
        const char *p=getenv("XDG_RUNTIME_DIR");
        return p && *p=='/' ? std::string(p)+"/keyjaya/restart" : std::string{};
    }();
    Stamp last_{}, lastRestart_{};
    ControlSettings settings_;
public:
    const ControlSettings &get() const {return settings_;}
    bool refresh() {
        struct stat st{}; auto before=settings_;
        Stamp nextRestart=stat(restart_.c_str(),&st) ? Stamp{} : stamp(st);
        bool restarted=lastRestart_!=nextRestart; lastRestart_=nextRestart;
        if (stat(config_.c_str(),&st)) {
            settings_={}; last_={}; return restarted || before!=settings_;
        }
        if (last_==stamp(st)) return restarted;
        int fd=open(config_.c_str(), O_RDONLY|O_CLOEXEC|O_NONBLOCK);
        if (fd<0) return restarted;
        char buf[4097]{}; ssize_t n=-1;
        if (!fstat(fd,&st) && S_ISREG(st.st_mode) && st.st_uid==getuid() && st.st_size>0 && st.st_size<=4096)
            n=read(fd,buf,static_cast<size_t>(st.st_size));
        close(fd);
        if(n<=0 || n!=st.st_size) return restarted;
        auto root=std::unique_ptr<json_object,decltype(&json_object_put)>(json_tokener_parse(buf),json_object_put);
        if (!root || !json_object_is_type(root.get(),json_type_object)) return restarted;
        auto field=[&](const char *key) {json_object *v=nullptr; json_object_object_get_ex(root.get(),key,&v);return v;};
        auto str=[&](const char *key){auto v=field(key);return std::string_view(json_object_is_type(v,json_type_string)?json_object_get_string(v):"");};
        if (!json_object_is_type(field("version"),json_type_int) || json_object_get_int(field("version"))!=1) return restarted;
        const auto mode=str("mode"),word=str("wordKey"),letter=str("letterKey");
        if ((mode!="auto" && mode!="unicode" && mode!="balaram" && mode!="plain") ||
            !validShortcut(word,true) || !validShortcut(letter,false) || word==letter ||
            !json_object_is_type(field("paused"),json_type_boolean)) return restarted;
        auto enabled=[&](const char *k){auto v=field(k); return json_object_is_type(v,json_type_boolean) && json_object_get_boolean(v);};
        const auto outputMode = mode=="plain" ? OutputMode::Plain : mode=="balaram" ? OutputMode::Balaram : OutputMode::Unicode;
        last_=stamp(st);settings_={outputMode,bool(json_object_get_boolean(field("paused"))),std::string(word),std::string(letter),enabled("spelling"),enabled("contractions"),mode=="auto"};
        return restarted || before!=settings_;
    }
};
}
