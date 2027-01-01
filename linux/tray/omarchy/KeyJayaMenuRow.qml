import QtQuick
import QtQuick.Controls.impl as Controls
import qs.Commons
import qs.Commons as Commons
import qs.Ui

Item {
  id: row
  property string title: ""
  property string status: ""
  property bool heading: false
  property bool back: false
  property bool separator: false
  property bool submenu: false
  property bool checked: false
  property bool available: true
  property string fontFamily: Style.font.family
  signal triggered()

  implicitHeight: heading ? hero.implicitHeight + Style.spacing.controlPaddingY * 2
    : separator ? Style.spacing.panelGap
    : Math.max(Style.spacing.popupRowHeight, label.implicitHeight + Style.spacing.controlPaddingY * 2)

  PanelHero {
    id: hero
    visible: row.heading
    anchors.verticalCenter: parent.verticalCenter
    width: parent.width
    title: row.title
    meta: row.status
    foreground: Commons.Color.popups.text
    fontFamily: row.fontFamily
    iconComponent: row.heading ? keyJayaLogo : null
  }

  Component {
    id: keyJayaLogo
    Controls.IconImage {
      name: "keyjayamark-symbolic"
      width: hero.iconSize
      height: hero.iconSize
      sourceSize: Qt.size(width, height)
      color: hero.foreground
    }
  }

  PanelSeparator {
    visible: row.separator
    anchors.verticalCenter: parent.verticalCenter
    foreground: Commons.Color.popups.text
  }

  CursorSurface {
    anchors.fill: parent
    visible: !row.separator && !row.heading
    foreground: Commons.Color.popups.text
    hasCursor: row.available && mouse.containsMouse
    current: row.checked
    opacity: row.available ? 1 : 0.45

    Text {
      id: label
      anchors.verticalCenter: parent.verticalCenter
      anchors.left: parent.left
      anchors.leftMargin: Style.spacing.controlPaddingX
      anchors.right: mark.visible ? mark.left : parent.right
      anchors.rightMargin: Style.spacing.controlPaddingX
      textFormat: Text.PlainText
      text: row.title
      elide: Text.ElideRight
      color: Commons.Color.popups.text
      font.family: row.fontFamily
      font.pixelSize: row.back ? Style.font.title : Style.font.body
      font.bold: row.back
    }
    Text {
      id: mark
      visible: row.checked || row.submenu || row.back
      anchors.verticalCenter: parent.verticalCenter
      anchors.right: parent.right
      anchors.rightMargin: Style.spacing.controlPaddingX
      textFormat: Text.PlainText
      text: row.back || row.submenu ? ((row.back !== Commons.I18n.rightToLeft) ? "‹" : "›") : "✓"
      color: row.checked ? Commons.Color.accent : Commons.Color.popups.text
      font.family: row.fontFamily
      font.pixelSize: Style.font.body
    }
    MouseArea {
      id: mouse
      anchors.fill: parent
      enabled: row.available
      hoverEnabled: true
      cursorShape: Qt.PointingHandCursor
      onClicked: row.triggered()
    }
  }
}
