// Drive the real tray action and dialog inside an integration test's temporary profile.
#include "controller.h"
#include "triggers.hpp"
#include <QApplication>
#include <QCheckBox>
#include <QLineEdit>
#include <QPushButton>
#include <QTimer>
#include <QTreeWidget>
#include <QDir>
#include <QDialog>
#include <cstdio>

int main(int argc, char **argv) {
    QApplication app(argc, argv);
    const auto args = app.arguments();
    const bool restoring = args.size() == 6 && args[5] == "restore";
    if (args.size() != 5 && !restoring) return 2;
    const QString directory = args[1], old = args[2], key = args[3], expansion = args[4];
    keyjaya::Paths paths{directory+"/control.json",directory+"/runtime"};
    keyjaya::Controller controller(paths, [](auto){});
    auto action = controller.action("shortTriggers");
    if (!action || action->text() != "Short triggers…") return 1;
    bool success = false;
    QTimer::singleShot(0, [&] {
        auto *dialog = qobject_cast<QDialog *>(QApplication::activeModalWidget());
        if (!dialog) qFatal("Short triggers menu did not open the editor");
        auto *list = dialog->findChild<QTreeWidget *>();
        auto *name = dialog->findChild<QLineEdit *>("triggerKey");
        auto *text = dialog->findChild<QLineEdit *>("expansion");
        auto *save = dialog->findChild<QPushButton *>("saveTrigger");
        auto *remove = dialog->findChild<QPushButton *>("removeTrigger");
        auto *add = dialog->findChild<QPushButton *>("newTrigger");
        if (restoring) dialog->findChild<QCheckBox *>()->setChecked(true);
        if (!old.isEmpty()) {
            const auto rows = list->findItems(old, Qt::MatchExactly);
            if (rows.size() != 1) qFatal("Missing personal trigger in the editor");
            list->setCurrentItem(rows.first());
        } else add->click();
        if (!key.isEmpty()) {
            name->setText(key); text->setText(expansion);
            if (!save->isEnabled()) qFatal("Cannot save test trigger");
            if (keyjaya::bundledTriggers().contains(key.toStdString()) && old != key && save->text() != "Override")
                qFatal("Missing explicit override action");
            save->click();
        } else if (restoring) {
            auto *restore = dialog->findChild<QPushButton *>("restoreTrigger");
            if (!restore->isVisible() || !restore->isEnabled()) qFatal("Cannot restore test trigger");
            restore->click();
        } else {
            if (!remove->isEnabled()) qFatal("Cannot remove test trigger");
            remove->click();
        }
        keyjaya::PersonalTriggers stored((directory+"/short-triggers.json").toStdString());
        stored.refresh();
        const auto entries = stored.available();
        if (restoring) {
            success = stored.error().empty() && !stored.entries().contains(old.toStdString()) &&
                entries.at(old.toStdString()) == keyjaya::bundledTriggers().at(old.toStdString());
            dialog->accept();
            return;
        }
        success = stored.error().empty() && (old.isEmpty() || old==key || !entries.contains(old.toStdString())) &&
            (key.isEmpty() || (entries.contains(key.toStdString()) && entries.at(key.toStdString()) == expansion.toStdString()));
        dialog->accept();
    });
    action->trigger();
    return success ? 0 : 1;
}
