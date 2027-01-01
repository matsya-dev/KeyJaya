#include "controller.h"
#include <QActionGroup>
#include <QApplication>
#include <QCursor>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QLockFile>
#include <QMessageBox>
#include <QProcess>
#include "recorder.h"
#include "triggereditor.h"
#include "../addon/shortcut.hpp"
#include <QSaveFile>
#include <QSettings>
#include <QStandardPaths>
#include <algorithm>
#include <iterator>
#include <csignal>
#include <ctime>
#include <fcntl.h>
#include <limits>
#include <sys/stat.h>
#include <unistd.h>

namespace keyjaya {
static const QList<QPair<QString, QString>> encodingModes = {
    {"auto", "Auto"}, {"unicode", "Unicode"}, {"balaram", "Legacy"}, {"plain", "No diacritics"}
};
static auto encoding(const QString &mode) {
    return std::find_if(encodingModes.cbegin(), encodingModes.cend(),
                        [&](const auto &entry) { return entry.first == mode; });
}
Paths Paths::system() {
    return {QStandardPaths::writableLocation(QStandardPaths::GenericConfigLocation)+"/keyjaya/control.json",
            QStandardPaths::writableLocation(QStandardPaths::RuntimeLocation)+"/keyjaya"};
}
bool Store::load(Control &out,QJsonObject *raw) {
    error.clear();
    QFile file(path.config);
    QJsonObject doc;
    if (file.exists()) {
        if (!file.open(QIODevice::ReadOnly)) {error=file.errorString(); return false;}
        if (file.size()>16384) {error="Settings file is too large.";return false;}
        QJsonParseError e;
        auto json=QJsonDocument::fromJson(file.readAll(),&e);
        if (!json.isObject() || e.error!=QJsonParseError::NoError) {error="Settings are not valid JSON.";return false;}
        doc=json.object();
    }
    if (doc.contains("version") && doc.value("version")!=QJsonValue(1)) {error="Unknown settings version.";return false;}
    Control c;
    auto key = [&](const char *field, QString &binding, bool word) {
        if (doc.contains(field)) binding = doc.value(field).toString();
        return validShortcut(binding.toStdString(),word);
    };
    if (doc.contains("mode")) c.mode = doc.value("mode").toString();
    if (encoding(c.mode) == encodingModes.cend() ||
        !key("wordKey",c.wordKey,true) || !key("letterKey",c.letterKey,false) || c.wordKey == c.letterKey ||
        (doc.contains("paused") && !doc.value("paused").isBool())) {
        error="Unknown encoding, shortcut or pause setting."; return false;
    }
    for (const auto *key : {"spelling","contractions","italics"}) {
        if (doc.contains(key) && !doc.value(key).isBool()) { error="Invalid editorial setting."; return false; }
    }
    c.spelling=doc.value("spelling").toBool(); c.contractions=doc.value("contractions").toBool(); c.italics=doc.value("italics").toBool();
    c.paused=doc.value("paused").toBool(false); out=c;
    if (raw) *raw=doc;
    return true;
}
bool Store::write(const QString &key,const QJsonValue &value) {
    return update([&](const Control &current, QJsonObject &doc) {
        if (key=="wordKey" || key=="letterKey") {
            const bool word = key=="wordKey";
            if (!validShortcut(value.toString().toStdString(),word)) {error="Choose another shortcut.";return false;}
            if (value.toString()==(word ? current.letterKey : current.wordKey)) {
                error="The other conversion uses this shortcut.";return false;
            }
        }
        doc[key] = value;
        return true;
    });
}
bool Store::cycleEncoding(QString &displayName) {
    return update([&](const Control &current, QJsonObject &doc) {
        auto next = std::next(encoding(current.mode));
        if (next == encodingModes.cend()) next = encodingModes.cbegin();
        doc["mode"] = next->first;
        displayName = next->second;
        return true;
    });
}
bool Store::update(const std::function<bool(const Control &, QJsonObject &)> &edit) {
    auto parent=QFileInfo(path.config).absolutePath();
    if (!QDir().mkpath(parent)) {error="Cannot create settings directory.";return false;}
    QLockFile lock(path.config+".lock");
    if (!lock.tryLock(300)) {error="Another process is updating KeyJaya settings.";return false;}
    QJsonObject doc; Control current;
    if (!load(current,&doc)) return false;
    doc["version"]=1;doc["mode"]=current.mode;doc["paused"]=current.paused;
    doc["letterKey"]=current.letterKey;doc["wordKey"]=current.wordKey;
    if (!edit(current, doc)) return false;
    QSaveFile out(path.config);
    const auto data=QJsonDocument(doc).toJson();
    if (!out.open(QIODevice::WriteOnly) ||
        !out.setPermissions(QFileDevice::ReadOwner|QFileDevice::WriteOwner) ||
        out.write(data)!=data.size() || !out.commit()) {error=out.errorString();return false;}
    return true;
}
bool Store::marker(const QString &name,const QByteArray &value) {
    const auto file=path.runtime+"/"+name;
    if (value.isEmpty()) {
        if (!QFileInfo::exists(file) || QFile::remove(file)) return true;
        error="Cannot clear KeyJaya session marker."; return false;
    }
    if (!QDir().mkpath(path.runtime)) {error="Cannot create KeyJaya session directory.";return false;}
    QSaveFile out(file);
    if (!out.open(QIODevice::WriteOnly) || out.write(value)!=value.size() || !out.commit()) {
        error=out.errorString();return false;
    }
    return true;
}
bool Store::start(bool autostart,bool &exitWithoutTray) {
    exitWithoutTray=false;
    if (!QFileInfo::exists(path.runtime+"/tray-quit")) return true;
    if (autostart) {exitWithoutTray=true;return true;}
    return write("paused",false) && marker("tray-quit");
}
static QString label(const QString &mode) {
    const auto entry = encoding(mode);
    return entry == encodingModes.cend() ? QString() : entry->second;
}
static QString wordMode(const Paths &path) {
    // Read only the short-lived font category supplied by KeyJaya's Word
    // host. Never inspect document names, browser windows or the clipboard.
    const auto name=QFile::encodeName(QFileInfo(path.runtime).dir().filePath("keyjaya-word-focus-v1"));
    int fd=open(name.constData(),O_RDONLY|O_NOFOLLOW|O_NONBLOCK|O_CLOEXEC);
    if(fd<0) return {};
    struct stat st{}; char buf[128];ssize_t n=-1;
    if(fstat(fd,&st)==0 && S_ISREG(st.st_mode) && st.st_uid==getuid() && (st.st_mode&0777)==0600 &&
       st.st_size>0 && st.st_size<static_cast<off_t>(sizeof(buf)))
        n=read(fd,buf,sizeof(buf));
    close(fd);
    if(n<=0 || n>=static_cast<ssize_t>(sizeof(buf))) return {};
    const auto tokens=QByteArray(buf,n).trimmed().split(' ');
    const auto valid=[](const QByteArray &s){ return s=="unicode" || s=="balaram" || s=="unknown"; };
    if((tokens.size()!=3 && tokens.size()!=4) || !valid(tokens[2]) || (tokens.size()==4 && tokens[3]!="plain" && !valid(tokens[3]))) return {};
    bool okPid=false,okTime=false;
    const auto pid=tokens[0].toLongLong(&okPid), expiry=tokens[1].toLongLong(&okTime);
    timespec now{};
    if(!okPid || pid<=0 || pid>std::numeric_limits<pid_t>::max() || !okTime ||
       clock_gettime(CLOCK_MONOTONIC,&now)!=0 || kill(static_cast<pid_t>(pid),0)!=0) return {};
    const qint64 t=static_cast<qint64>(now.tv_sec)*1000000000LL+now.tv_nsec;
    if (expiry<=t || expiry>t+5000000000LL) return {};
    const auto &effective = tokens.last();
    return effective == "unknown" ? QString() : QString::fromLatin1(effective);
}
Controller::Controller(Paths path,Handler cb):store(std::move(path)),handler(std::move(cb)) {
    summary=menu.addAction("KeyJaya");summary->setEnabled(false);
    auto *mode=menu.addMenu("Encoding");choice(mode,"mode",encodingModes);
    auto *editorial = menu.addMenu("Editorial");
    const QList<QPair<QString,QString>> switches = {{"spelling","auto-correct"},
        {"contractions","auto-contraction"},{"italics","auto-italics"}};
    for (const auto &[field,title] : switches) {
        auto *item=editorial->addAction(title);
        item->setObjectName(field);
        item->setCheckable(true);
        connect(item,&QAction::triggered,this,[this,field](bool enabled){set(field,enabled);});
    }
    auto *triggers = menu.addAction("Short triggers…");
    triggers->setObjectName("shortTriggers");
    connect(triggers, &QAction::triggered, this, [this] {
        TriggerEditor editor(QFileInfo(store.path.config).dir().filePath("short-triggers.json"));
        editor.anchorToBar(tray.geometry());
        editor.exec();
    });
    auto *keys=menu.addMenu("Keyboard shortcuts");
    choice(keys->addMenu("Convert word"),"wordKey",{{"ControlLeft","Tap Left Ctrl"},{"ControlRight","Tap Right Ctrl"}});
    choice(keys->addMenu("Cycle letter"),"letterKey",{{"Backquote","Backtick (`)"},{"F8","F8"}});
    encodingMenu=keys->addMenu("Encoding mode");
    encodingUnassigned = encodingMenu->addAction("Unassigned");
    encodingUnassigned->setEnabled(false);
    encodingUnassigned->setVisible(false);
    choice(encodingMenu,"encodingKey",{{"Shift+Super+K","Super+Shift+K"}});
    encodingMenu->addAction("Disable shortcut", this, [this] {
        configureEncodingKey({"disable-encoding"});
    });
    encodingMenu->setEnabled(!qEnvironmentVariableIsEmpty("OMARCHY_PATH") &&
                             !qEnvironmentVariableIsEmpty("HYPRLAND_INSTANCE_SIGNATURE"));
    if (encodingMenu->isEnabled()) configureEncodingKey({"install-encoding-default"});
    menu.addSeparator();pause=menu.addAction("Pause conversions");pause->setObjectName("pause");
    connect(pause,&QAction::triggered,this,[this]{Control current;if (!store.load(current)) {fail();return;}set("paused",!current.paused);});
    auto *restart=menu.addAction("Restart KeyJaya");restart->setObjectName("restart");
    connect(restart,&QAction::triggered,this,[this]{
        if (!set("paused",false)) return;
        if (!store.marker("restart",QByteArray::number(QDateTime::currentMSecsSinceEpoch())+'\n') || !store.marker("tray-quit")) {fail();return;}
        handler(Event::Restart);
    });
    auto *quit=menu.addAction("Quit KeyJaya");quit->setObjectName("quit");
    connect(quit,&QAction::triggered,this,[this]{
        if (!set("paused",true)) return;
        if (!store.marker("tray-quit","1\n")) {fail();return;}
        handler(Event::Quit);
    });
    tray.setContextMenu(&menu);
    connect(&tray,&QSystemTrayIcon::activated,this,[this](auto why){
        if (why==QSystemTrayIcon::Trigger) menu.popup(QCursor::pos());
    });
    connect(&menu,&QMenu::aboutToShow,this,&Controller::refresh);
    connect(&timer,&QTimer::timeout,this,&Controller::refresh);timer.start(1000);
    refresh();
}
void Controller::choice(QMenu *sub,const QString &field,const QList<QPair<QString,QString>>& entries) {
    auto *group=new QActionGroup(sub);group->setExclusive(true);
    for (const auto &entry: entries) {
        auto *item=sub->addAction(entry.second);item->setObjectName(entry.first);
        item->setCheckable(true);group->addAction(item);
        connect(item,&QAction::triggered,this,[this,field,value=entry.first]{
            if (field == "encodingKey") configureEncodingKey({"set-encoding", value});
            else set(field,value);
        });
    }
    if (field=="mode") return;
    auto *item=sub->addAction("Record shortcut…");
    item->setObjectName(field+"Custom");
    item->setCheckable(true);
    group->addAction(item);
    connect(item,&QAction::triggered,this,[this,field] {
        const bool word=field=="wordKey";
        const bool encoding = field == "encodingKey";
        QStringList reserved{state.wordKey, state.letterKey, encodingBinding};
        reserved.removeAll(encoding ? encodingBinding : word ? state.wordKey : state.letterKey);
        Recorder dialog(word, reserved, encoding);
        if (dialog.exec()!=QDialog::Accepted) {refresh();return;}
        if (encoding) configureEncodingKey({"set-encoding", dialog.binding, QString::number(dialog.scanCode)});
        else set(field,dialog.binding);
    });
}
QAction *Controller::action(const QString &name) const {return menu.findChild<QAction*>(name);}
void Controller::configureEncodingKey(const QStringList &arguments) {
    auto *process = new QProcess(this);
    encodingMenu->setEnabled(false);
    const bool interactive = arguments.first() != "install-encoding-default";
    if (interactive) refresh();
    auto finish = [this, process, interactive](bool success) {
        encodingMenu->setEnabled(true);
        if (success) {
            encodingBinding = QString::fromUtf8(process->readAllStandardOutput()).trimmed();
            encodingUnassigned->setVisible(encodingBinding.isEmpty());
        } else if (interactive) {
            auto reason = QString::fromUtf8(process->readAllStandardError()).trimmed();
            QMessageBox::warning(nullptr, "Encoding shortcut", reason.isEmpty() ? process->errorString() : reason);
        }
        process->deleteLater();
        refresh();
    };
    connect(process, &QProcess::errorOccurred, this, [finish](auto error) {
        if (error == QProcess::FailedToStart) finish(false);
    });
    connect(process, &QProcess::finished, this, [finish](int code, QProcess::ExitStatus status) {
        finish(status == QProcess::NormalExit && code == 0);
    });
    process->start(QCoreApplication::applicationDirPath() + "/keyjaya-setup-shortcuts", arguments);
}
bool Controller::set(const QString &key,const QJsonValue &value) {
    if ((key == "wordKey" || key == "letterKey") && value.toString() == encodingBinding) {
        QMessageBox::warning(nullptr, "Keyboard shortcuts", "Encoding mode uses this shortcut.");
        refresh();
        return false;
    }
    if (!store.write(key,value)) {fail();return false;}
    refresh();return true;
}
void Controller::fail() {
    status="KeyJaya settings error — "+store.error;summary->setText(status);
    tray.setToolTip(QStringLiteral("KeyJaya — Settings error"));
}
static QColor trayForeground() {
    if (qEnvironmentVariableIsSet("OMARCHY_PATH")) {
        // Omarchy can theme the panel independently from Qt applications.
        const auto theme = QDir::homePath() + "/.local/state/omarchy/current/theme/";
        const auto barText = QSettings(theme + "shell.toml", QSettings::IniFormat).value("bar/text");
        const QColor barColor(barText.toString());
        if (barColor.isValid()) return barColor;
        const auto foreground = QSettings(theme + "colors.toml", QSettings::IniFormat).value("foreground");
        const QColor color(foreground.toString());
        return color.isValid() ? color : QColor("#cacccc"); // Stock shell foreground.
    }
    return QApplication::palette().color(QPalette::Active, QPalette::WindowText);
}
void Controller::refresh() {
    // Some panels threshold symbolic masks. Publish the full antialiased artwork.
    const QString name = trayForeground().lightness() < 128 ? "keyjayamark-dark" : "keyjayamark-light";
    if (name != trayIconName) {
        tray.setIcon(QIcon::fromTheme(name, QIcon(":/keyjaya/" + name + ".svg")));
        trayIconName = name;
    }
    if (!store.load(state)) {fail();return;}
    const auto wordEncoding = state.mode == "auto" && !state.paused ? wordMode(store.path) : QString();
    status=QString("KeyJaya — %1%2").arg(state.paused ? "Paused · " : "",label(state.mode));
    if (!wordEncoding.isEmpty()) status += " · Word: " + label(wordEncoding);
    summary->setText(status);pause->setText(state.paused ? "Resume conversions" : "Pause conversions");
    action(state.mode)->setChecked(true);
    auto showShortcut=[this](const QString &field,const QString &value) {
        auto *custom=action(field+"Custom");
        if (value.isEmpty()) {
            if (auto *checked = custom->actionGroup()->checkedAction()) checked->setChecked(false);
            custom->setText("Record shortcut…");
            return;
        }
        for (auto *item : custom->actionGroup()->actions()) {
            if (item->objectName()==value) {item->setChecked(true);custom->setText("Record shortcut…");return;}
        }
        custom->setText(value+" — Record shortcut…");
        custom->setChecked(true);
    };
    showShortcut("wordKey",state.wordKey);
    showShortcut("letterKey",state.letterKey);
    showShortcut("encodingKey",encodingBinding);
    action("spelling")->setChecked(state.spelling);
    action("contractions")->setChecked(state.contractions);
    action("italics")->setChecked(state.italics);
    tray.setToolTip(state.paused ? QStringLiteral("KeyJaya — Paused") : status);
}
}
