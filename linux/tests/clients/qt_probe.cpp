#include "probe_state.hpp"
#include <QApplication>
#include <QLineEdit>
#include <QPlainTextEdit>
#include <QTimer>
#include <QTextBlock>
#include <string_view>

int main(int argc, char **argv) {
    const bool formatted = argc == 3 && std::string_view(argv[2]) == "--formatted";
    const bool multiline = formatted || (argc == 3 && std::string_view(argv[2]) == "--multiline");
    if (argc != 2 && !multiline) return 2;
    ProbeState state(argv[1]);
    QApplication app(argc, argv);
    QLineEdit line;
    QPlainTextEdit document;
    if (formatted) {
        auto cursor = document.textCursor();
        cursor.insertText(QStringLiteral("See  "));
        QTextCharFormat italic;
        italic.setFontItalic(true);
        cursor.insertText(QStringLiteral("(note)"), italic);
        cursor.setPosition(4);
        document.setTextCursor(cursor);
    }
    QWidget &field = multiline ? static_cast<QWidget &>(document) : static_cast<QWidget &>(line);
    field.setWindowTitle(QStringLiteral("KeyJaya Qt probe"));
    field.resize(520, multiline ? 220 : 100);
    field.show();
    field.setFocus();
    QTimer timer;
    QObject::connect(&timer, &QTimer::timeout, [&] {
        QString text, selection;
        int offset;
        if (const int edit = state.takeEditOffset(); edit >= 0) {
            text = multiline ? document.document()->toRawText() : line.text();
            const auto chars = text.toStdU32String();
            if (static_cast<size_t>(edit) >= chars.size() || chars[edit] != U' ') std::abort();
            const int pos = QString::fromUcs4(chars.data(), edit).size();
            if (multiline) {
                QTextCursor change(document.document());
                change.setPosition(pos);
                change.movePosition(QTextCursor::NextCharacter, QTextCursor::KeepAnchor);
                change.insertText(QStringLiteral("#"));
            } else {
                const int saved = line.cursorPosition();
                text.replace(pos, 1, QStringLiteral("#")); // driver targets an ASCII space
                line.setText(text);
                line.setCursorPosition(saved);
            }
        }
        if (multiline) {
            const auto cursor = document.textCursor();
            text = document.document()->toRawText().replace(QChar::ParagraphSeparator, '\n');
            selection = cursor.selectedText().replace(QChar::ParagraphSeparator, '\n');
            offset = cursor.position();
        } else {
            text = line.text();
            selection = line.selectedText();
            offset = line.cursorPosition();
        }
        // GTK reports Unicode character offsets. Convert Qt's UTF-16 cursor
        // to the same unit so both snapshots can use the same assertions.
        const auto pos = text.left(offset).toUcs4().size();
        QString italic;
        if (formatted) {
            for (auto block = document.document()->begin(); block.isValid(); block = block.next())
                for (auto part = block.begin(); !part.atEnd(); ++part)
                    if (part.fragment().charFormat().fontItalic()) italic += part.fragment().text();
        }
        state.publish(field.isActiveWindow() && field.hasFocus(), text.toStdString(),
                      static_cast<int>(pos), selection.toStdString(), italic.toStdString());
    });
    timer.start(20);
    return app.exec();
}
