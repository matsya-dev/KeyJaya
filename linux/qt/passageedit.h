#pragma once
#include "../dict/passage_words.hpp"
#include "../addon/controls.hpp"
#include <QStandardPaths>
#include <QHash>
#include <chrono>
#include <optional>
#include <QPlainTextEdit>
#include <QPointer>
#include <QTextBlock>
#include <QTextEdit>

namespace keyjaya {
// QTextEdit exposes only one paragraph over the input-method protocol. Edit
// the actual selected fragments in one undo group, keeping their formats.
struct PassageEdit {
    QPointer<QTextDocument> document;
    int revision = -1;
    int endPosition = -1;

    struct Tap {
        QPointer<QObject> owner;
        QPointer<QTextDocument> document;
        int position, anchor, revision;
        std::chrono::steady_clock::time_point time;
    };
    static std::optional<PassageMode> sourceFont(const QString &font) {
        static const QHash<QString,QString> fonts = {
#include "passage_fonts.inc"
        };
        auto family = font.simplified().toCaseFolded();
        if (family.startsWith('@')) family.remove(0,1);
        const auto mode = fonts.value(family);
        if (mode == "ignore") return {};
        return mode == "balaram" ? PassageMode::Legacy : PassageMode::Unicode;
    }

    template<class Editor>
    bool apply(Editor &editor, const ControlSettings &settings) {
        auto cursor = editor.textCursor();
        if (editor.isReadOnly() || !cursor.hasSelection() || cursor.hasComplexSelection()) return false;
        const int start = cursor.selectionStart(), end = cursor.selectionEnd();
        auto *doc = cursor.document();
        static const auto path = QStandardPaths::locate(QStandardPaths::GenericDataLocation,
            QStringLiteral("fcitx5/keyjaya/conversion.idx"));
        if (path.isEmpty()) return false;
        static const Dictionary dictionary(std::filesystem::path(path.toStdString()).parent_path());
        static PersonalTriggers personal;
        personal.refresh();
        const auto destination = settings.automatic ? PassageMode::Auto : settings.mode == OutputMode::Plain
            ? PassageMode::Plain : settings.mode == OutputMode::Balaram ? PassageMode::Legacy : PassageMode::Unicode;
        auto boundary = [doc](int pos) {
            if (pos < 0 || pos >= doc->characterCount()-1) return true;
            auto ch = doc->characterAt(pos);
            return !ch.isLetterOrNumber() && !ch.isMark() && !ch.isSurrogate() && ch != '_';
        };
        struct Replacement {
            int begin, end;
            std::string text;
            QTextCharFormat format, originalFormat;
            std::vector<SourceFontSpan> sourceFontSpans;
        };
        QList<Replacement> changes;
        for (auto block = doc->findBlock(start); block.isValid() && block.position() < end; block = block.next()) {
            for (auto it = block.begin(); !it.atEnd(); ++it) {
                const auto fragment = it.fragment();
                const int begin = qMax(start, fragment.position());
                const int finish = qMin(end, fragment.position() + fragment.length());
                if (begin >= finish) continue;
                const auto source = fragment.text().mid(begin - fragment.position(), finish - begin);
                auto format = fragment.charFormat();
                auto families = format.fontFamilies().toStringList();
                const auto font = sourceFont(families.isEmpty() ? doc->defaultFont().family() : families.first());
                if (!font && settings.automatic) continue;
                const auto original = source.toStdString();
                std::vector<SourceFontSpan> spans;
                const auto encoded = passageWords(original, boundary(begin-1), boundary(finish),
                    font.value_or(PassageMode::Auto), destination, dictionary, personal.entries(),
                    std::is_same_v<Editor,QTextEdit> ? &spans : nullptr);
                if constexpr (std::is_same_v<Editor,QTextEdit>) {
                    if (font && encoded != original && (destination == PassageMode::Legacy || destination == PassageMode::Unicode) &&
                        *font != destination) format.setFontFamilies({destination == PassageMode::Legacy ? "ScaGoudy" : "Aptos"});
                }
                if (encoded != original)
                    changes.append({begin, finish, encoded, format, fragment.charFormat(), std::move(spans)});
            }
        }
        if (changes.empty()) return false;
        cursor.setPosition(end);
        QTextCursor edit(doc);
        edit.beginEditBlock();
        for (auto it = changes.crbegin(); it != changes.crend(); ++it) {
            edit.setPosition(it->begin);
            edit.setPosition(it->end, QTextCursor::KeepAnchor);
            size_t startByte = 0;
            auto insertUntil = [&](size_t endByte, const QTextCharFormat &format) {
                if (endByte > startByte)
                    edit.insertText(QString::fromUtf8(it->text.data() + startByte, endByte - startByte), format);
                startByte = endByte;
            };
            for (const auto &span : it->sourceFontSpans) {
                insertUntil(span.start, it->format);
                insertUntil(span.start + span.length, it->originalFormat);
            }
            insertUntil(it->text.size(), it->format);
            if (it->text.empty()) edit.removeSelectedText();
        }
        edit.endEditBlock();
        editor.setTextCursor(cursor);
        document = doc;
        revision = doc->revision();
        endPosition = cursor.position();
        return true;
    }

    template<class Editor>
    bool restore(Editor &editor) {
        auto cursor = editor.textCursor();
        if (editor.isReadOnly() || !document || document != cursor.document() || cursor.hasSelection() ||
            document->revision() != revision || cursor.position() != endPosition || !document->isUndoAvailable())
            return false;
        document->undo(&cursor);
        editor.setTextCursor(cursor);
        return true;
    }
};
}
