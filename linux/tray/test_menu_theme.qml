import QtQuick
import Quickshell
import Quickshell.Io
import qs.Commons as Commons
import qs.Ui

ShellRoot {
  id: shell

  PluginBarApi {
    id: barApi
    pluginId: "omarchy.tray"
    moduleName: "omarchy.tray"
    fontFamily: Commons.Style.font.family
    barSize: 32
    barForeground: Commons.Color.bar.text
  }
  PanelWindow {
    anchors { top: true; left: true; right: true }
    implicitHeight: barApi.barSize
    color: Commons.Color.bar.background
    Loader {
      id: drawer
      anchors.centerIn: parent
      source: Quickshell.env("KEYJAYA_DRAWER")
      onLoaded: { item.bar = barApi; item.expanded = true; item.height = barApi.barSize }
    }
  }

  function find(nodes, matches) {
    for (const node of nodes) {
      if (matches(node)) return node
      const child = find(node.children || [], matches)
      if (child) return child
    }
    return null
  }
  function popup() {
    return drawer.item?.data.find(node => node.keyJaya === true && node.open === true)
  }
  function row(name) {
    return find(popup()?.contentItem || [], node => node.visible && node.title === name && typeof node.triggered === "function")
  }
  IpcHandler {
    target: "test"
    function open(): bool {
      if (!drawer.item) return false
      const icon = shell.find([drawer.item], node => node.modelData?.id === "keyjaya-tray" && typeof node.displayMenu === "function")
      if (!icon || !icon.modelData.menu) return false
      if (typeof icon.triggerPress === "function") icon.triggerPress(Qt.LeftButton)
      else icon.displayMenu(Qt.point(0, 0))
      return true
    }
    function activate(name: string): bool {
      const entry = shell.row(name)
      if (!entry || drawer.item.menuLevelSettling) return false
      entry.triggered()
      return true
    }
    function status(): string { return shell.row("KeyJaya")?.status || "" }
    function headerLogo(): string {
      const heading = shell.row("KeyJaya")
      if (!heading) return ""
      const icon = shell.find(heading.children, node => node.visible && node.name === "keyjayamark-symbolic")
      const label = shell.find(heading.children, node => node.visible && node.text === "KeyJaya")
      if (!icon || icon.status !== Image.Ready || !label || icon.width !== Commons.Style.font.display) return ""
      const bounds = icon.mapToItem(heading, Qt.rect(0, 0, icon.width, icon.height))
      const title = label.mapToItem(heading, 0, 0)
      if (bounds.x < 0 || bounds.y < 0 || bounds.x + bounds.width > title.x || bounds.y + bounds.height > heading.height) return ""
      return String(icon.color)
    }
    function selected(): string {
      return shell.find(shell.popup()?.contentItem || [], node => node.visible && node.checked && node.title)?.title || ""
    }
    function theme(background: string, text: string, accent: string, border: string, width: int): void {
      // The shell's applyTheme IPC applies these same two payloads to the running shell.
      Commons.Color.loadColors('accent = "' + accent + '"')
      Commons.Color.loadShell('[popups]\nbackground = "' + background + '"\ntext = "' + text
        + '"\nborder = "' + border + '"\nborder-width = ' + width
        + '\n[controls]\nselected-color = "accent"\nselected-fill-alpha = 1\n[font]\nbody = ' + (width + 12)
        + '\n[spacing]\npopup-padding = ' + (width + 8))
    }
    function appearance(): string {
      const entry = shell.row("Auto")
      if (!entry || !entry.checked) return ""
      const label = shell.find(entry.children, node => node.visible && node.text === "Auto")
      const mark = shell.find(entry.children, node => node.visible && node.text === "✓")
      const selected = shell.find(entry.children, node => node.visible && node.current === true)
      let card = entry.parent
      while (card && card.contentTopInset === undefined) card = card.parent
      if (!label || !mark || !selected || !card) return ""
      return JSON.stringify([String(card.color), String(label.color), String(mark.color),
        String(Commons.Border.color(card.borderSpec)), Commons.Border.top(card.borderSpec),
        String(selected.currentFill), label.font.pixelSize, card.padding])
    }
  }
}
