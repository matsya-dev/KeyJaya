#pragma once
#include <QDialog>
#include <QStringList>

class QLabel;
namespace keyjaya {
class Recorder : public QDialog {
public:
    Recorder(bool word, QStringList reserved, bool encoding = false);
    QString binding;
    quint32 scanCode = 0;
protected:
    bool eventFilter(QObject *watched, QEvent *event) override;
private:
    bool word;
    QStringList reserved;
    QLabel *prompt;
    QString pending;
    quint32 pressed = 0;
};
}
