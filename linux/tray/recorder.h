#pragma once
#include <QDialog>
#include <QString>

class QLabel;
namespace keyjaya {
class Recorder : public QDialog {
public:
    Recorder(bool word, const QString &other);
    QString binding;
protected:
    bool eventFilter(QObject *watched, QEvent *event) override;
private:
    bool word;
    QString other;
    QLabel *prompt;
    QString pending;
    quint32 pressed = 0;
};
}
