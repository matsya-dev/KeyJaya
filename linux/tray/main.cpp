#include "controller.h"
#include <QApplication>
#include <QCursor>
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QLocalServer>
#include <QLocalSocket>
#include <QLockFile>
#include <cstdio>
#include <cstring>
#include <unistd.h>

int main(int argc,char **argv) {
    const auto option=argc==2 ? argv[1] : "";
    if (!std::strcmp(option,"--help")) {
        puts("Usage: keyjaya-tray [--autostart | --status | --version]\nOpen the KeyJaya controls. In the tray, click the icon for its menu.");
        return 0;
    }
    if (!std::strcmp(option,"--version")) {puts("KeyJaya tray " KEYJAYA_TRAY_VERSION);return 0;}
    if (!std::strcmp(option,"--status")) {
        QCoreApplication app(argc,argv);keyjaya::Store store(keyjaya::Paths::system());keyjaya::Control s;
        if (!store.load(s)) {qWarning().noquote()<<store.error;return 1;}
        puts(QJsonDocument(QJsonObject{{"version",1},{"mode",s.mode},{"wordKey",s.wordKey},{"letterKey",s.letterKey},{"paused",s.paused},
                {"spelling",s.spelling},{"contractions",s.contractions},{"italics",s.italics}})
                 .toJson(QJsonDocument::Compact).constData());
        return 0;
    }
    const bool autostart=std::strcmp(option,"--autostart")==0;
    if (argc!=1 && !(argc==2 && autostart)) {fputs("Unknown option. Try --help.\n",stderr);return 2;}
    QApplication app(argc,argv);app.setApplicationName("keyjaya-tray");app.setApplicationDisplayName("KeyJaya");
    app.setDesktopFileName("keyjaya-tray");app.setQuitOnLastWindowClosed(false);
    const auto paths=keyjaya::Paths::system();
    if (!QDir().mkpath(paths.runtime)) {qWarning()<<"Cannot create KeyJaya session directory";return 1;}
    const QString socketName=paths.runtime+"/tray.sock";
    QLockFile lock(paths.runtime+"/tray.lock"); lock.setStaleLockTime(0);
    if (!lock.tryLock(0)) {
        if(lock.error()!=QLockFile::LockFailedError) {qWarning()<<"Cannot lock KeyJaya session";return 1;}
        if (!autostart) {
            QLocalSocket s;s.connectToServer(socketName);
            if (s.waitForConnected(500)) {s.write("open\n");s.flush();s.waitForBytesWritten(200);}
        }
        return 0;
    }
    keyjaya::Store store(paths);bool skip=false;
    if (!store.start(autostart,skip)) {qWarning().noquote()<<store.error;return 1;}
    if (skip) return 0;
    bool restarting=false;
    keyjaya::Controller control(paths,[&](auto event){
        restarting=event==keyjaya::Controller::Event::Restart;
        app.quit();
    });
    QLocalServer server; server.setSocketOptions(QLocalServer::UserAccessOption);
    QLocalServer::removeServer(socketName);
    if (!server.listen(socketName)) {qWarning().noquote()<<server.errorString();return 1;}
    QObject::connect(&server,&QLocalServer::newConnection,[&]{
        while (auto *peer=server.nextPendingConnection()) {
            // A second launcher invocation opens the menu. The socket offers
            // no commands for changing settings or executing programs.
            peer->disconnectFromServer();peer->deleteLater();control.menu.popup(QCursor::pos());
        }
    });
    control.tray.show();
    if (!autostart) QTimer::singleShot(100,&control.menu,[&] {control.menu.popup(QCursor::pos());});
    int result=app.exec();
    if (restarting) {
        control.tray.hide();server.close();lock.unlock();
        const auto binary=QFile::encodeName(QCoreApplication::applicationFilePath());
        execl(binary.constData(),binary.constData(),"--autostart",static_cast<char*>(nullptr));
        perror("Cannot restart KeyJaya tray");return 1;
    }
    return result;
}
