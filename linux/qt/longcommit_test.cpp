#include "longcommit.h"

#include <QCoreApplication>
#include <iostream>

namespace {
using keyjaya::LongCommit;

// Report the same UTF-16 query values a Qt input method receives from the editor.
struct Field : QObject {
    QString text, selection;
    QVariant hints = 0;
    bool enabled = true;
    int cursor = 0, anchor = 0;

    bool event(QEvent *e) override {
        if (e->type() != QEvent::InputMethodQuery) return QObject::event(e);
        auto &q = *static_cast<QInputMethodQueryEvent *>(e);
        q.setValue(Qt::ImEnabled, enabled);
        q.setValue(Qt::ImHints, hints);
        q.setValue(Qt::ImSurroundingText, text);
        q.setValue(Qt::ImCursorPosition, cursor);
        q.setValue(Qt::ImAnchorPosition, anchor);
        q.setValue(Qt::ImCurrentSelection, selection);
        return true;
    }

    bool matches(const LongCommit &guard) {
        QInputMethodQueryEvent q(LongCommit::queryFlags);
        QCoreApplication::sendEvent(this, &q);
        return guard.matches(this, text, q);
    }
};
}

#define CHECK(expr) do { if (!(expr)) { std::cerr << __LINE__ << ": " #expr "\n"; return 1; } } while (false)

int main(int argc, char **argv) {
    QCoreApplication app(argc, argv);
    Field field, other;
    LongCommit guard;
    const QString left = QStringLiteral("🙏 "), right = QStringLiteral(" Śrī");
    const QString ref = QStringLiteral("CC1.17.1-200R");
    const QString verse = QString(4096, 'x') + QStringLiteral("🙏");
    field.text = left + ref + right;
    field.cursor = left.size();
    field.anchor = left.size() + ref.size();
    field.selection = ref;
    guard.prepare(&field, verse);
    field.text = left + verse + right;
    field.cursor = field.anchor = left.size() + verse.size();
    field.selection.clear();
    CHECK(field.matches(guard));
    other.text = field.text;
    other.cursor = other.anchor = field.cursor;
    CHECK(!other.matches(guard));
    // A changed prefix, middle, or suffix invalidates even an equal-length update.
    for (const qsizetype i : {qsizetype(0), left.size() + 100, field.text.size() - 1}) {
        const QChar saved = field.text.at(i);
        field.text[i] = 'z';
        CHECK(!field.matches(guard));
        field.text[i] = saved;
    }
    --field.cursor;
    CHECK(!field.matches(guard));
    ++field.cursor;
    --field.anchor;
    CHECK(!field.matches(guard));
    ++field.anchor;
    field.selection = "hidden selection";
    CHECK(!field.matches(guard));
    field.selection.clear();
    for (auto hint : {Qt::ImhHiddenText, Qt::ImhSensitiveData}) {
        field.hints = uint(hint);
        CHECK(!field.matches(guard));
    }
    field.hints = QVariant{};
    CHECK(!field.matches(guard));
    field.hints = 0;
    field.enabled = false;
    CHECK(!field.matches(guard));
    field.enabled = true;
    CHECK(field.matches(guard));

    field.text = "A";
    field.anchor = field.cursor = 1;
    guard.prepare(&field, QString(4094, 'v'));
    CHECK(!guard.owner); // result still fits the stock frontend
    guard.prepare(&field, QString(4095, 'v'));
    CHECK(guard.owner == &field);
    guard.prepare(&field, QString(200000, 'v'));
    CHECK(guard.owner == &field);
    guard.prepare(&field, QString(200001, 'v'));
    CHECK(!guard.owner);
    field.enabled = false;
    guard.prepare(&field, verse);
    CHECK(!guard.owner);
    field.enabled = true;
    field.hints = uint(Qt::ImhSensitiveData);
    guard.prepare(&field, verse);
    CHECK(!guard.owner);
    field.hints = 0;
    field.selection = "unexpected";
    guard.prepare(&field, verse);
    CHECK(!guard.owner);
    field.selection.clear();
    field.text = QString(4096, 'p');
    guard.prepare(&field, verse);
    CHECK(!guard.owner); // unrelated, already long paragraph
}
