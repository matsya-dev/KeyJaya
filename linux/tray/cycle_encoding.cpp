#include "controller.h"

#include <QCoreApplication>
#include <QDBusConnectionInterface>
#include <QDBusMessage>
#include <QDBusReply>
#include <QDebug>
#include <QDir>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <sys/file.h>

static QByteArray output(const QString &program, const QStringList &args) {
    QProcess process;
    process.start(program, args);
    if (!process.waitForFinished(800)) {
        process.kill();
        process.waitForFinished(200);
        return {};
    }
    if (process.exitStatus() != QProcess::NormalExit || process.exitCode() != 0) return {};
    return process.readAllStandardOutput().trimmed();
}

static bool osdOnFocusedMonitor() {
    const auto monitors = QJsonDocument::fromJson(output("hyprctl", {"-j", "monitors"})).array();
    for (const auto &entry : monitors) {
        const auto monitor = entry.toObject();
        if (!monitor.value("focused").toBool()) continue;
        const auto layers = QJsonDocument::fromJson(output("hyprctl", {"-j", "layers"})).object();
        const auto levels = layers.value(monitor.value("name").toString()).toObject().value("levels").toObject();
        for (const auto &level : levels) {
            for (const auto &surface : level.toArray()) {
                if (surface.toObject().value("namespace") == QStringLiteral("omarchy-osd")) return true;
            }
        }
        break;
    }
    return false;
}

static bool showOmarchyMode(const QString &mode) {
    if (qEnvironmentVariableIsEmpty("OMARCHY_PATH") || qEnvironmentVariableIsEmpty("HYPRLAND_INSTANCE_SIGNATURE"))
        return false;
    const auto quiet = output("omarchy-shell", {"notifications", "isDnd"});
    if (quiet == "on") return true;
    if (quiet != "off") return false;

    // An open OSD keeps its Wayland output. A fresh mapping is placed on
    // the focused monitor by Hyprland, independently of the notification deck.
    if (!osdOnFocusedMonitor() && output("omarchy-shell", {"osd", "close"}) != "ok") return false;
    const QJsonObject message{{"icon", "keyboard"}, {"message", "KeyJaya - " + mode}, {"duration", 1800}};
    return output("omarchy-shell", {"osd", "show", QString::fromUtf8(QJsonDocument(message).toJson(QJsonDocument::Compact))}) == "ok";
}

static bool notify(QFile &state, const QString &mode) {
    if (showOmarchyMode(mode)) return true;
    const auto bus = QDBusConnection::sessionBus();
    if (!bus.isConnected()) {
        qWarning() << "Encoding changed but the desktop notification service is unavailable.";
        return false;
    }
    const QString service = QStringLiteral("org.freedesktop.Notifications");
    auto owner = bus.interface()->serviceOwner(service);
    if (!owner.isValid()) {
        bus.interface()->startService(service);
        owner = bus.interface()->serviceOwner(service);
    }
    if (!owner.isValid()) {
        qWarning().noquote() << "Encoding changed but the notification service is unavailable:" << owner.error().message();
        return false;
    }
    // Notification IDs belong to one server instance and may be reused on restart.
    const auto previous = state.readLine(256).trimmed().split(' ');
    uint replace = 0;
    if (previous.size() == 2 && previous[0] == owner.value().toUtf8())
        replace = previous[1].toUInt();

    auto call = QDBusMessage::createMethodCall(owner.value(),
        "/org/freedesktop/Notifications", service, "Notify");
    call << QString("KeyJaya") << replace << QString("keyjaya") << ("KeyJaya - " + mode)
         << QString() << QStringList() << QVariantMap{{"transient", true}} << 1800;
    const auto response = bus.call(call, QDBus::Block, 2000);
    const QDBusReply<uint> id(response);
    if (!id.isValid()) {
        qWarning().noquote() << "Encoding changed but the notification failed:" << id.error().message();
        return false;
    }
    const auto receipt = owner.value().toUtf8() + ' ' + QByteArray::number(id.value()) + '\n';
    return state.resize(0) && state.seek(0) && state.write(receipt) == receipt.size() && state.flush();
}

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    keyjaya::Store store(keyjaya::Paths::system());
    QFile state(store.path.runtime + "/encoding-notification");
    // Keep the notification and setting in the same order on rapid keypresses.
    if (!QDir().mkpath(store.path.runtime) || !state.open(QIODevice::ReadWrite)
        || flock(state.handle(), LOCK_EX) != 0) {
        qWarning() << "Cannot access the KeyJaya session directory.";
        return 1;
    }
    QString mode;
    if (!store.cycleEncoding(mode)) {
        qWarning().noquote() << store.error;
        return 1;
    }
    return notify(state, mode) ? 0 : 1;
}
