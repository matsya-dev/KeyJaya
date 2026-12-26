#pragma once
#include <QDialog>
#include "triggers.hpp"

class QCheckBox;
class QLabel;
class QLineEdit;
class QTreeWidget;
class QPushButton;

namespace keyjaya {
class TriggerEditor : public QDialog {
public:
    explicit TriggerEditor(QString path, QWidget *parent = nullptr);
    void anchorToBar(const QRect &icon);
protected:
    bool event(QEvent *event) override;
private:
    enum class Change { Save, Delete, Restore };
    void populate(const QString &select = {});
    void filterRows();
    void selectRow();
    void validate();
    void showMessage(const QString &text);
    void commit(Change change);
    QString path_, selected_;
    PersonalTriggers personal_;
    QTreeWidget *list_;
    QLineEdit *search_, *key_, *text_;
    QCheckBox *showDeleted_;
    QLabel *message_;
    QPushButton *save_, *remove_, *restore_;
    bool anchored_ = false;
};
}
