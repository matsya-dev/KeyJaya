#pragma once
#include <QJsonObject>
#include <QMenu>
#include <QSystemTrayIcon>
#include <QTimer>
#include <functional>

namespace keyjaya {
struct Paths { QString config, runtime; static Paths system(); };
struct Control {
    QString mode="auto", wordKey="ControlLeft", letterKey="Backquote";
    bool paused=false, spelling=false, contractions=false, italics=false;
    bool operator==(const Control &o) const {
        return mode==o.mode && wordKey==o.wordKey && letterKey==o.letterKey && paused==o.paused && spelling==o.spelling && contractions==o.contractions && italics==o.italics;
    }
};
class Store {
public:
    Paths path;
    QString error;
    explicit Store(Paths p):path(std::move(p)) {}
    bool load(Control &out, QJsonObject *raw=nullptr);
    bool write(const QString &key, const QJsonValue &value);
    bool cycleEncoding(QString &displayName);
    bool marker(const QString &name, const QByteArray &value={});
    bool start(bool autostart, bool &exitWithoutTray);
private:
    bool update(const std::function<bool(const Control &, QJsonObject &)> &edit);
};
class Controller: public QObject {
public:
    enum class Event { Restart, Quit };
    using Handler=std::function<void(Event)>;
    Controller(Paths,Handler);
    Store store;
    QMenu menu;
    QSystemTrayIcon tray;
    Control state;
    QString status;
    QAction *action(const QString &name) const;
    void refresh();
private:
    Handler handler;
    QString trayIconName;
    QMenu *encodingMenu;
    QAction *encodingUnassigned;
    QString encodingBinding;
    QAction *summary=nullptr, *pause=nullptr;
    QTimer timer;
    void choice(QMenu *,const QString &field,const QList<QPair<QString,QString>> &choices);
    void configureEncodingKey(const QStringList &arguments);
    bool set(const QString &, const QJsonValue &);
    void fail();
};
}
