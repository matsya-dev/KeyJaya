#include "triggereditor.h"
#include <LayerShellQt/Window>
#include <QApplication>
#include <QCheckBox>
#include <QCursor>
#include <QDialogButtonBox>
#include <QDir>
#include <QEvent>
#include <QFileInfo>
#include <QFormLayout>
#include <QHeaderView>
#include <QJsonDocument>
#include <QJsonObject>
#include <QLabel>
#include <QLineEdit>
#include <QLockFile>
#include <QPushButton>
#include <QSaveFile>
#include <QScreen>
#include <QSignalBlocker>
#include <QTreeWidget>
#include <QVBoxLayout>

namespace keyjaya {
TriggerEditor::TriggerEditor(QString path, QWidget *parent)
    : QDialog(parent), path_(std::move(path)), personal_(path_.toStdString()) {
    setWindowTitle(tr("Short triggers"));
    resize(500, 400);
    auto *layout = new QVBoxLayout(this);
    auto *heading = new QLabel(tr("Short triggers"), this);
    auto headingFont = heading->font();
    headingFont.setBold(true);
    heading->setFont(headingFont);
    layout->addWidget(heading);
    search_ = new QLineEdit(this);
    search_->setObjectName("searchTriggers");
    search_->setPlaceholderText(tr("Search triggers and expansions"));
    search_->setClearButtonEnabled(true);
    layout->addWidget(search_);
    list_ = new QTreeWidget(this);
    list_->setRootIsDecorated(false);
    list_->setHeaderLabels({tr("Trigger"), tr("Expansion")});
    list_->header()->setSectionResizeMode(0, QHeaderView::ResizeToContents);
    layout->addWidget(list_);
    showDeleted_ = new QCheckBox(tr("Show deleted built-ins"), this);
    layout->addWidget(showDeleted_);
    auto *form = new QFormLayout;
    key_ = new QLineEdit(this);
    text_ = new QLineEdit(this);
    key_->setObjectName("triggerKey");
    text_->setObjectName("expansion");
    form->addRow(tr("&Trigger"), key_);
    form->addRow(tr("&Expansion"), text_);
    layout->addLayout(form);
    message_ = new QLabel(this);
    message_->setTextFormat(Qt::PlainText);
    message_->setWordWrap(true);
    layout->addWidget(message_);
    auto *buttons = new QDialogButtonBox(QDialogButtonBox::Close, this);
    auto *add = buttons->addButton(tr("New"), QDialogButtonBox::ActionRole);
    add->setObjectName("newTrigger");
    remove_ = buttons->addButton(tr("Delete"), QDialogButtonBox::ActionRole);
    restore_ = buttons->addButton(tr("Restore built-in"), QDialogButtonBox::ActionRole);
    restore_->setObjectName("restoreTrigger");
    save_ = buttons->addButton(tr("Save"), QDialogButtonBox::ActionRole);
    save_->setObjectName("saveTrigger");
    remove_->setObjectName("removeTrigger");
    save_->setDefault(true);
    layout->addWidget(buttons);
    connect(search_, &QLineEdit::textChanged, this, &TriggerEditor::filterRows);
    connect(showDeleted_, &QCheckBox::toggled, this, [this]{ populate(); });
    connect(list_, &QTreeWidget::currentItemChanged, this, &TriggerEditor::selectRow);
    connect(add, &QPushButton::clicked, this, [this]{
        search_->clear();
        list_->setCurrentItem(nullptr);
        selectRow();
        key_->setFocus();
    });
    connect(key_, &QLineEdit::textChanged, this, &TriggerEditor::validate);
    connect(text_, &QLineEdit::textChanged, this, &TriggerEditor::validate);
    connect(save_, &QPushButton::clicked, this, [this]{ commit(Change::Save); });
    connect(remove_, &QPushButton::clicked, this, [this]{ commit(Change::Delete); });
    connect(restore_, &QPushButton::clicked, this, [this]{ commit(Change::Restore); });
    connect(buttons, &QDialogButtonBox::rejected, this, &QDialog::reject);
    populate();
    search_->setFocus();
}

void TriggerEditor::anchorToBar(const QRect &icon) {
    anchored_ = true;
    setWindowFlags(Qt::Tool | Qt::FramelessWindowHint);
    auto *screen = QGuiApplication::screenAt(icon.isValid() ? icon.center() : QCursor::pos());
    if (!screen) screen = QGuiApplication::primaryScreen();
    const auto area = screen->availableGeometry();
    resize(size().boundedTo(area.size()));
    const int left = icon.isValid() ? qBound(0, icon.center().x() - area.left() - width()/2,
                                             qMax(0, area.width() - width())) : qMax(0, area.width() - width());
    if (QGuiApplication::platformName().startsWith("wayland")) {
        // The tray host owns the bar surface. A zero exclusive zone follows its
        // reserved edge without reserving space or creating a tiled window.
        winId();
        using Layer = LayerShellQt::Window;
        auto *layer = Layer::get(windowHandle());
        layer->setScope("keyjaya-short-triggers");
        layer->setLayer(Layer::LayerOverlay);
        layer->setExclusiveZone(0);
        if (icon.isValid()) {
            layer->setScreen(screen);
            layer->setAnchors({Layer::AnchorTop, Layer::AnchorLeft});
            layer->setMargins({left, 0, 0, 0});
        } else {
            layer->setWantsToBeOnActiveScreen(true);
            layer->setAnchors({Layer::AnchorTop, Layer::AnchorRight});
        }
        layer->setKeyboardInteractivity(Layer::KeyboardInteractivityOnDemand);
        layer->setCloseOnDismissed(true);
    } else {
        setScreen(screen);
        move(area.left() + left, icon.isValid() ? qMax(area.top(), icon.bottom()+1) : area.top());
    }
}

bool TriggerEditor::event(QEvent *e) {
    if (anchored_ && isVisible() && e->type() == QEvent::WindowDeactivate) reject();
    return QDialog::event(e);
}

void TriggerEditor::populate(const QString &select) {
    personal_.refresh();
    auto rows = personal_.available();
    bool hasDeleted = false;
    for (const auto &[key, value] : personal_.entries()) {
        if (!value.empty() || !bundledTriggers().contains(key)) continue;
        hasDeleted = true;
        if (showDeleted_->isChecked()) rows[key] = bundledTriggers().at(key);
    }
    showDeleted_->setVisible(hasDeleted);
    {
        QSignalBlocker block(list_);
        list_->clear();
        for (const auto &[key, value] : rows) {
            auto *row = new QTreeWidgetItem(list_, {QString::fromStdString(key), QString::fromStdString(value)});
            auto own = personal_.entries().find(key);
            if (own != personal_.entries().end() && own->second.empty()) {
                auto font = row->font(0);
                font.setStrikeOut(true);
                row->setFont(0, font);
                row->setFont(1, font);
            }
            if (row->text(0) == select) list_->setCurrentItem(row);
        }
    }
    filterRows();
    selectRow();
}

void TriggerEditor::filterRows() {
    const auto needle = search_->text().trimmed();
    for (int i = 0; i < list_->topLevelItemCount(); ++i) {
        auto *row = list_->topLevelItem(i);
        row->setHidden(!row->text(0).contains(needle, Qt::CaseInsensitive) &&
                       !row->text(1).contains(needle, Qt::CaseInsensitive));
    }
    if (list_->currentItem() && list_->currentItem()->isHidden()) list_->setCurrentItem(nullptr);
}

void TriggerEditor::selectRow() {
    auto *row = list_->currentItem();
    selected_ = row ? row->text(0) : QString();
    key_->setText(selected_);
    text_->setText(row ? row->text(1) : QString());
    validate();
}

void TriggerEditor::validate() {
    const auto key = key_->text().toStdString();
    const auto value = text_->text().normalized(QString::NormalizationForm_C).toStdString();
    const auto builtin = bundledTriggers().find(key);
    const auto own = personal_.entries().find(key);
    const bool same = !selected_.isEmpty() && selected_ == key_->text();
    const bool deleted = own != personal_.entries().end() && own->second.empty();
    const bool healthy = personal_.error().empty();
    QString hint;
    bool valid = false;
    if (!healthy) hint = QString::fromStdString(personal_.error());
    else if (!key.empty() && !validTriggerName(key)) hint = tr("Use 1–96 letters or digits (A–Z, a–z, 0–9).");
    else if (!same && own != personal_.entries().end() && !deleted)
        hint = tr("Select the existing trigger to edit it.");
    else if (!key.empty()) {
        valid = validExpansion(value);
        if (builtin != bundledTriggers().end()) hint = tr("Built-in expansion: %1").arg(QString::fromStdString(builtin->second));
        if (!valid && !value.empty()) hint = tr("Enter one line of text, up to 1,024 UTF-8 bytes.");
    }
    showMessage(hint);
    save_->setText(!same && builtin != bundledTriggers().end() ? tr("Override") : tr("Save"));
    save_->setEnabled(valid);
    remove_->setEnabled(healthy && same && !deleted);
    restore_->setVisible(same && builtin != bundledTriggers().end() && own != personal_.entries().end());
    restore_->setEnabled(healthy);
}

void TriggerEditor::showMessage(const QString &text) {
    message_->setText(text);
    message_->setVisible(!text.isEmpty());
}

void TriggerEditor::commit(Change change) {
    const auto dir = QFileInfo(path_).absolutePath();
    QLockFile lock(path_ + ".lock");
    if (!QDir().mkpath(dir) || !lock.tryLock(300)) {
        showMessage(tr("Could not lock the short-trigger file. Try again."));
        return;
    }
    PersonalTriggers latest(path_.toStdString());
    latest.refresh();
    if (!latest.error().empty()) {
        showMessage(QString::fromStdString(latest.error()));
        return;
    }
    auto rows = latest.entries();
    auto changed = [&](const std::string &name) {
        const auto before = personal_.entries().find(name), now = latest.entries().find(name);
        if (before == personal_.entries().end()) return now != latest.entries().end();
        return now == latest.entries().end() || before->second != now->second;
    };
    const auto old = selected_.toStdString(), key = key_->text().toStdString();
    if (changed(old) || changed(key)) {
        populate();
        showMessage(tr("This trigger changed. Select it again to edit the current version."));
        return;
    }
    if (change == Change::Restore) rows.erase(old);
    else {
        if (!old.empty() && (change == Change::Delete || old != key)) {
            if (bundledTriggers().contains(old)) rows[old] = {};
            else rows.erase(old);
        }
        if (change == Change::Save) {
            auto value = text_->text().normalized(QString::NormalizationForm_C).toStdString();
            if (bundledTriggers().contains(key) && value == bundledTriggers().at(key)) rows.erase(key);
            else rows[key] = std::move(value);
        }
    }
    QJsonObject obj;
    for (const auto &[name, value] : rows)
        obj.insert(QString::fromStdString(name), value.empty() ? QJsonValue(QJsonValue::Null) : QJsonValue(QString::fromStdString(value)));
    auto bytes = QJsonDocument(obj).toJson(QJsonDocument::Compact);
    if (size_t(bytes.size()) > maxTriggerFile) {
        showMessage(tr("The personal trigger list is full."));
        return;
    }
    QSaveFile file(path_);
    if (!file.open(QIODevice::WriteOnly) || !file.setPermissions(QFileDevice::ReadOwner|QFileDevice::WriteOwner) ||
        file.write(bytes) != bytes.size() || !file.commit()) {
        showMessage(file.errorString());
        return;
    }
    populate(change == Change::Delete ? QString() : QString::fromStdString(key));
}
}
