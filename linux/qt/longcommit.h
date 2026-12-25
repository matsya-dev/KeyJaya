#pragma once

#include <QGuiApplication>
#include <QInputMethodEvent>
#include <QPointer>

namespace keyjaya {

// A long paragraph may go back over D-Bus only if it contains exactly the
// input method's latest commit and its previously small surrounding context.
// Qt positions here are UTF-16 offsets. The frontend converts to Fcitx
// character offsets only after verification.
struct LongCommit {
    static constexpr int normalLimit = 4096; // exclusive limit in fcitx5-qt
    static constexpr int maxCommit = 200000; // scripture reader's UTF-16 cap
    static constexpr auto positions = Qt::ImSurroundingText | Qt::ImCursorPosition |
                                      Qt::ImAnchorPosition | Qt::ImCurrentSelection;
    static constexpr auto queryFlags = positions | Qt::ImHints | Qt::ImEnabled;

    QPointer<QObject> owner;
    QString text;
    qsizetype caret = -1;

    static bool allowed(const QInputMethodQueryEvent &q) {
        const auto hints = q.value(Qt::ImHints);
        return q.value(Qt::ImEnabled).toBool() && hints.isValid() &&
               !(hints.toUInt() & (Qt::ImhHiddenText | Qt::ImhSensitiveData));
    }

    void prepare(QObject *input, const QString &commit) {
        *this = {};
        if (commit.isEmpty() || commit.size() > maxCommit) return;
        QInputMethodQueryEvent q(queryFlags);
        QGuiApplication::sendEvent(input, &q);
        if (!allowed(q) || !q.value(Qt::ImSurroundingText).isValid() ||
            !q.value(Qt::ImCurrentSelection).isValid()) return;
        const auto before = q.value(Qt::ImSurroundingText).toString();
        if (before.size() >= normalLimit) return;
        bool cursorOk, anchorOk;
        const int cursor = q.value(Qt::ImCursorPosition).toInt(&cursorOk);
        const int anchor = q.value(Qt::ImAnchorPosition).toInt(&anchorOk);
        const auto lo = qMin(cursor, anchor), hi = qMax(cursor, anchor);
        if (!cursorOk || !anchorOk || lo < 0 || hi > before.size() ||
            before.size() - (hi - lo) + commit.size() < normalLimit ||
            q.value(Qt::ImCurrentSelection).toString() != before.mid(lo, hi - lo)) return;
        owner = input;
        text = before.left(lo) + commit + before.mid(hi);
        caret = lo + commit.size();
    }

    bool matches(QObject *input, const QString &actual, const QInputMethodQueryEvent &q) const {
        return owner && owner == input && allowed(q) && actual == text &&
               q.value(Qt::ImCursorPosition).isValid() && q.value(Qt::ImAnchorPosition).isValid() &&
               q.value(Qt::ImCursorPosition).toInt() == caret &&
               q.value(Qt::ImAnchorPosition).toInt() == caret &&
               q.value(Qt::ImCurrentSelection).isValid() &&
               q.value(Qt::ImCurrentSelection).toString().isEmpty();
    }
};

} // namespace keyjaya
