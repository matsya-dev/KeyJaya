import QtQuick
import Quickshell

ShellRoot {
    PanelWindow {
        id: panel
        anchors { top: true; left: true }
        implicitWidth: 200
        implicitHeight: 40
        color: Quickshell.env("KEYJAYA_PANEL_COLOR")

        Loader {
            id: drawer
            x: 12
            y: 4
            source: "file:///usr/share/omarchy/shell/plugins/bar/widgets/Tray.qml"
            onLoaded: { item.expanded = true; item.height = 32 }
        }
        function findMark(node) {
            if (!node) return null
            if (node.modelData?.id === "keyjaya-tray" && typeof node.displayMenu === "function")
                return node.children[0]
            for (const child of node.children) {
                const mark = findMark(child)
                if (mark) return mark
            }
            return null
        }
        Timer {
            running: true
            repeat: true
            interval: 150
            onTriggered: {
                if (!drawer.item || drawer.item.revealProgress < 0.999) return
                const mark = panel.findMark(drawer.item)
                if (!mark || mark.children[0].status !== Image.Ready) return
                const pos = mark.mapToItem(panel.contentItem, 0, 0)
                console.log("KEYJAYA_ICON", JSON.stringify([String(mark.icon), pos.x, pos.y, mark.width, mark.height]))
            }
        }
    }
}
