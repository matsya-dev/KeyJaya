#include "controller.h"
#include "triggereditor.h"
#include <QApplication>
#include <QCheckBox>
#include <QDir>
#include <QFile>
#include <QJsonDocument>
#include <QLineEdit>
#include <QPushButton>
#include <QTreeWidget>
#include <QProcess>
#include <QStandardPaths>
#include <QTemporaryDir>
#include <QThread>
#include <cstdio>
#include <ctime>
#include <unistd.h>

using namespace keyjaya;
#define CHECK(c) do { if (!(c)) { fprintf(stderr,"Tray test failed at %s:%d: %s\n",__FILE__,__LINE__,#c); return 1; } } while (0)
static QByteArray contents(const QString &p) {QFile f(p); if (!f.open(QIODevice::ReadOnly)) return {};return f.readAll();}
static bool write(const QString &p,const QByteArray &data) {QFile f(p);return f.open(QIODevice::WriteOnly|QIODevice::Truncate) && f.write(data)==data.size();}
static int checkTriggerEditor(const QString &file) {
    CHECK(write(file,R"({"Z7":"Original"})"));
    TriggerEditor editor(file);
    auto *name = editor.findChild<QLineEdit *>("triggerKey");
    auto *value = editor.findChild<QLineEdit *>("expansion");
    auto *save = editor.findChild<QPushButton *>("saveTrigger");
    auto *list = editor.findChild<QTreeWidget *>();
    CHECK(size_t(list->topLevelItemCount()) == bundledTriggers().size() + 1);
    for (const auto &[key, expansion] : bundledTriggers()) {
        const auto found = list->findItems(QString::fromStdString(key), Qt::MatchExactly);
        CHECK(found.size() == 1 && found[0]->text(1) == QString::fromStdString(expansion));
    }
    auto *search = editor.findChild<QLineEdit *>("searchTriggers");
    search->setText("Matsya");
    CHECK(!list->findItems("MD",Qt::MatchExactly)[0]->isHidden());
    CHECK(list->findItems("SP",Qt::MatchExactly)[0]->isHidden());
    search->clear();
    list->setCurrentItem(list->findItems("MD",Qt::MatchExactly)[0]);
    editor.findChild<QPushButton *>("removeTrigger")->click();
    CHECK(list->findItems("MD",Qt::MatchExactly).isEmpty());
    CHECK(QJsonDocument::fromJson(contents(file)).object().value("MD").isNull());
    editor.findChild<QCheckBox *>()->setChecked(true);
    list->setCurrentItem(list->findItems("MD",Qt::MatchExactly)[0]);
    editor.findChild<QPushButton *>("restoreTrigger")->click();
    CHECK(!QJsonDocument::fromJson(contents(file)).object().contains("MD"));
    CHECK(list->findItems("MD",Qt::MatchExactly)[0]->text(1) == "Matsya Dāsa");
    editor.findChild<QPushButton *>("newTrigger")->click();
    value->setText("New phrase");
    for (const auto &invalid : {QString(), QString("two words"), QString("Z7"), QString(97,'z')}) {
        name->setText(invalid);
        CHECK(!save->isEnabled());
    }
    name->setText("z7");
    CHECK(save->isEnabled());
    value->setText("  ");
    CHECK(!save->isEnabled());
    value->setText(QString(1025, 'a'));
    CHECK(!save->isEnabled());
    value->setText("New phrase");
    CHECK(save->isEnabled());
    CHECK(write(file,R"({"Z7":"Original","Y7":"another entry"})"));
    save->click();
    auto rows = QJsonDocument::fromJson(contents(file)).object();
    CHECK(rows.size()==3 && rows["Y7"]=="another entry" && rows["z7"]=="New phrase");
    list->setCurrentItem(list->findItems("Z7",Qt::MatchExactly).value(0));
    value->setText("stale edit");
    const QByteArray external=R"({"Z7":"edited elsewhere","z7":"New phrase","Y7":"another entry"})";
    CHECK(write(file,external));
    save->click();
    CHECK(contents(file)==external);
    CHECK(write(file,"broken"));
    TriggerEditor broken(file);
    broken.findChild<QLineEdit *>("triggerKey")->setText("OK");
    broken.findChild<QLineEdit *>("expansion")->setText("text");
    CHECK(!broken.findChild<QPushButton *>("saveTrigger")->isEnabled());
    CHECK(contents(file)=="broken");
    return 0;
}
int main(int argc,char **argv) {
    qunsetenv("OMARCHY_PATH");
    QApplication app(argc,argv);
    CHECK(argc==4);
    QTemporaryDir tmp;CHECK(tmp.isValid());
    CHECK(checkTriggerEditor(tmp.path()+"/short-triggers.json")==0);
    // Exercise the built-in fallback without icons installed on the test host.
    QIcon::setThemeSearchPaths({tmp.path()});
    QIcon::setFallbackSearchPaths({});
    QPalette palette = app.palette();
    palette.setColor(QPalette::WindowText, Qt::black);
    app.setPalette(palette);
    Paths p{tmp.path()+"/config/keyjaya/control.json",tmp.path()+"/run/keyjaya"};
    QDir().mkpath(p.runtime);
    CHECK(QFile::setPermissions(tmp.path()+"/run",QFileDevice::ReadOwner|QFileDevice::WriteOwner|QFileDevice::ExeOwner));
    QList<Controller::Event> events;
    Controller c(p,[&](auto event){events<<event;});
    CHECK(c.action("auto")->isChecked() && c.action("ControlLeft")->isChecked() && c.action("Backquote")->isChecked());
    CHECK(!QFile::exists(p.config)); CHECK(!c.tray.icon().isNull());
    CHECK(c.tray.contextMenu()==&c.menu);
    CHECK(c.tray.toolTip() == "KeyJaya — Auto");
    for (int variant : {2, 3}) {
        palette.setColor(QPalette::WindowText, variant == 2 ? Qt::black : Qt::white);
        app.setPalette(palette);
        c.refresh();
        const QIcon expectedIcon(argv[variant]);
        for (int size : {16, 19, 22, 25, 32, 48, 64, 128, 256}) {
            const auto expected = expectedIcon.pixmap(QSize(size, size), 1.0).toImage();
            CHECK(expected.size() == QSize(size, size));
            CHECK(c.tray.icon().pixmap(QSize(size, size), 1.0).toImage() == expected);
        }
    }
    for (const auto *name : {"spelling", "contractions", "italics"}) {
        CHECK(!c.action(name)->isChecked());
        c.action(name)->trigger();
    }
    Control editorialSettings;
    CHECK(Store(p).load(editorialSettings) && editorialSettings.spelling && editorialSettings.contractions && editorialSettings.italics);
    auto autoIcon=c.tray.icon().pixmap(32).toImage();
    c.action("plain")->trigger();
    CHECK(c.action("plain")->isChecked() && c.state.mode=="plain" && c.tray.toolTip()=="KeyJaya — No diacritics");
    CHECK(c.action("balaram")->text()=="Legacy");
    c.action("balaram")->trigger(); CHECK(c.action("balaram")->isChecked());
    CHECK(c.state.mode=="balaram" && c.tray.toolTip() == "KeyJaya — Legacy");
    auto bIcon=c.tray.icon().pixmap(32).toImage(); CHECK(bIcon==autoIcon);
    bool softened=false;
    for (int y=0;y<bIcon.height();++y) for (int x=0;x<bIcon.width();++x) {
        const int alpha=qAlpha(bIcon.pixel(x,y));
        softened |= alpha>0 && alpha<255;
    }
    CHECK(softened);
    const auto current=[&]{return QJsonDocument::fromJson(contents(p.config)).object();};
    CHECK(current()["mode"]=="balaram" && current()["wordKey"]=="ControlLeft" && current()["version"]==1);
    c.action("unicode")->trigger(); CHECK(c.tray.icon().pixmap(32).toImage()==bIcon);
    CHECK(c.tray.toolTip() == "KeyJaya — Unicode");
    c.action("pause")->trigger(); CHECK(c.state.paused && c.tray.toolTip() == "KeyJaya — Paused");
    CHECK(c.action("pause")->text().contains("Resume"));
    const auto paused=c.tray.icon().pixmap(32).toImage();CHECK(paused==autoIcon);
    c.action("ControlRight")->trigger();c.action("F8")->trigger();
    CHECK(current()["wordKey"]=="ControlRight" && current()["letterKey"]=="F8" && current()["paused"].toBool());
    CHECK(c.action("ControlRight")->isChecked() && c.action("F8")->isChecked());
    bool skip=false;
    auto saved=contents(p.config);
    CHECK(c.store.start(true,skip) && !skip && contents(p.config)==saved); // login preserves Pause
    c.action("pause")->trigger(); CHECK(!c.state.paused);
    auto extension=current();extension["unrelated"]=123;CHECK(write(p.config,QJsonDocument(extension).toJson()));
    c.action("restart")->trigger(); CHECK(current()["unrelated"]==123 && !current()["paused"].toBool());
    CHECK(events==QList<Controller::Event>{Controller::Event::Restart});
    CHECK(!contents(p.runtime+"/restart").isEmpty());
    CHECK(!c.action("wordSettings"));
    c.action("quit")->trigger();CHECK(events.last()==Controller::Event::Quit && current()["paused"].toBool());
    CHECK(c.store.start(true,skip) && skip); CHECK(current()["paused"].toBool());
    CHECK(c.store.start(false,skip) && !skip && !current()["paused"].toBool());
    CHECK(!QFile::exists(p.runtime+"/tray-quit") && current()["mode"]=="unicode");
    c.action("auto")->trigger();
    auto lease=tmp.path()+"/run/keyjaya-word-focus-v1";
    struct timespec now{};clock_gettime(CLOCK_MONOTONIC,&now);
    const qint64 t=static_cast<qint64>(now.tv_sec)*1000000000LL+now.tv_nsec;
    auto record=[&](qint64 pid,qint64 expiry,QByteArray font){
        return QByteArray::number(pid)+" "+QByteArray::number(expiry)+" "+font+"\n";};
    CHECK(write(lease,record(getpid(),t+2000000000LL,"balaram")));
    CHECK(QFile::setPermissions(lease,QFileDevice::ReadOwner|QFileDevice::WriteOwner));
    c.refresh();CHECK(c.tray.toolTip() == "KeyJaya — Auto · Word: Legacy");CHECK(c.tray.icon().pixmap(32).toImage()==bIcon);
    CHECK(write(lease,record(getpid(),t+2000000000LL,"balaram unicode")));c.refresh();
    CHECK(c.tray.toolTip() == "KeyJaya — Auto · Word: Unicode");
    CHECK(write(lease,record(getpid(),t-1,"unicode")));c.refresh();CHECK(c.tray.toolTip() == "KeyJaya — Auto");
    CHECK(write(lease,record(2147483647,t+1000000000LL,"unicode")));c.refresh();CHECK(c.tray.toolTip() == "KeyJaya — Auto");
    CHECK(write(lease,record(getpid(),t+1000000000LL,"a private name")));c.refresh();CHECK(!c.status.contains("private"));
    CHECK(write(lease,record(getpid(),t+1000000000LL,"unicode")));QFile::setPermissions(lease,QFileDevice::ReadOwner|QFileDevice::WriteOwner|QFileDevice::ReadOther);
    c.refresh();CHECK(c.tray.toolTip() == "KeyJaya — Auto");
    CHECK(write(p.config,"{broken"));c.refresh();CHECK(c.status.contains("error") && c.tray.toolTip() == "KeyJaya — Settings error");c.action("ControlLeft")->trigger();
    CHECK(contents(p.config)=="{broken"); // do not replace malformed settings
    CHECK(write(p.config,saved)); c.refresh();CHECK(c.state.paused && c.state.wordKey=="ControlRight");
    QProcess first,second;
    auto env=QProcessEnvironment::systemEnvironment();
    env.insert("XDG_RUNTIME_DIR",tmp.path()+"/run"); env.insert("XDG_CONFIG_HOME",tmp.path()+"/config");
    env.insert("DBUS_SESSION_BUS_ADDRESS","unix:path="+tmp.path()+"/absent-bus");
    first.setProcessEnvironment(env);second.setProcessEnvironment(env);
    first.start(QString::fromLocal8Bit(argv[1]),{"--autostart"}); CHECK(first.waitForStarted());
    for(int i=0;i<100 && !QFile::exists(p.runtime+"/tray.sock");++i)QThread::msleep(10);
    if (!QFile::exists(p.runtime+"/tray.sock")) fprintf(stderr,"%s",first.readAllStandardError().constData());
    CHECK(QFile::exists(p.runtime+"/tray.sock"));
    second.start(QString::fromLocal8Bit(argv[1]),{"--autostart"});
    CHECK(second.waitForFinished(3000) && second.exitCode()==0 && first.state()==QProcess::Running);
    CHECK(contents(p.config)==saved);
    first.terminate();CHECK(first.waitForFinished(3000));
    puts("PASS tray menu actions, scalable logo, mode monitoring, shortcut settings, quit/resume, restart and single instance");
    return 0;
}
