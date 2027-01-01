#include "recorder.h"
#include "../addon/shortcut.hpp"
#include <QApplication>
#include <QDialogButtonBox>
#include <QKeyEvent>
#include <QLabel>
#include <QVBoxLayout>

namespace keyjaya {
Recorder::Recorder(bool word, QStringList reserved, bool encoding)
    : word(word), reserved(std::move(reserved)), prompt(new QLabel("Press and release your shortcut.")) {
    setWindowTitle(encoding ? "Record encoding shortcut" : word ? "Record word shortcut" : "Record letter shortcut");
    auto *layout = new QVBoxLayout(this);
    layout->addWidget(prompt);
    auto *buttons = new QDialogButtonBox(QDialogButtonBox::Cancel);
    layout->addWidget(buttons);
    connect(buttons,&QDialogButtonBox::rejected,this,&QDialog::reject);
    qApp->installEventFilter(this);
}

bool Recorder::eventFilter(QObject *watched, QEvent *event) {
    auto *widget = qobject_cast<QWidget *>(watched);
    if (!widget || widget->window() != this) return false;
    if (event->type() == QEvent::WindowDeactivate) { pressed=0; pending.clear(); }
    if (event->type() != QEvent::KeyPress && event->type() != QEvent::KeyRelease) return false;
    auto *e = static_cast<QKeyEvent *>(event);
    if (e->isAutoRepeat()) return true;
    const quint32 sym = e->nativeVirtualKey();
    const auto code = e->nativeScanCode() ? e->nativeScanCode() : sym;
    if (event->type() == QEvent::KeyRelease) {
        if (pressed && pressed == code) {
            binding = pending;
            accept();
        }
        return true;
    }
    pressed=0; pending.clear();
    if (e->key() == Qt::Key_Escape) {reject();return true;}
    using S = fcitx::KeyState;
    fcitx::KeyStates mods;
    const auto m = e->modifiers();
    if (m & Qt::ControlModifier) mods |= S::Ctrl;
    if (m & Qt::AltModifier) mods |= S::Alt;
    if (m & Qt::ShiftModifier) mods |= S::Shift;
    if (m & Qt::MetaModifier) mods |= S::Super;
    if (m & Qt::GroupSwitchModifier) mods |= S::Mod5;
    auto shortcut = shortcutFor(fcitx::Key(static_cast<fcitx::KeySym>(sym), mods));
    if (e->key()==Qt::Key_Shift || e->key()==Qt::Key_Meta || e->key()==Qt::Key_Alt ||
        (e->key()==Qt::Key_Control && !word)) {
        prompt->setText("Press another key while holding the modifier.");
        return true;
    }
    if (!validShortcut(shortcut,word)) {
        prompt->setText("Choose another key or key combination.");
        return true;
    }
    auto value = QString::fromStdString(shortcut);
    if (reserved.contains(value)) {
        prompt->setText("KeyJaya already uses this shortcut. Try another.");
        return true;
    }
    scanCode=e->nativeScanCode(); pressed=code; pending=value;
    return true;
}
}
