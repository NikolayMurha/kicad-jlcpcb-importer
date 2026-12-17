import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

UiDialog {
    id: panel
    objectName: "cleanupDialog"
    title: "Clean library"
    modal: true
    anchors.centerIn: parent
    width: Math.min(1160, parent.width - 48)
    height: Math.min(660, parent.height - 48)
    property var scan: ({rows: [], files: 0, warnings: []})
    required property var bridge
    readonly property var locks: bridge?.options.cleanup_locks || []
    readonly property var locked: new Set(locks)
    property var wanted: ({})
    readonly property var available: scan.rows.filter(r => !locked.has(r.key) &&
        r.dependencies.every(key => !locked.has(key)))
    readonly property var selected: available.filter(r => wanted[r.key] &&
        r.dependencies.every(key => wanted[key])).map(r => r.key)
    readonly property var chosen: new Set(selected)
    readonly property int files: scan.rows.filter(r => r.isFile && chosen.has(r.key)).length
    readonly property int entries: selected.length - files

    function toggleLock(key) {
        const next = locked.has(key) ? locks.filter(k => k !== key) : locks.concat(key)
        if (bridge.save({cleanup_locks: next})) {
            wanted[key] = false
            wantedChanged()
        }
    }
    function selectAll(enabled) {
        let next = {}
        if (enabled) for (const row of available) next[row.key] = true
        wanted = next
    }
    readonly property color danger: ApplicationWindow.window.dark ? "#ff9494" : "#b42332"

    function review(data) {
        wanted = {}
        scan = data
        open()
        list.positionViewAtBeginning()
    }

    component Cell: Label {
        property bool heading: false
        font.pixelSize: heading ? 11 : 12
        font.weight: heading ? Font.DemiBold : Font.Normal
        color: heading ? palette.placeholderText : palette.text
        textFormat: Text.PlainText
        elide: Text.ElideMiddle
        maximumLineCount: 1
        Layout.minimumWidth: 0
    }

    component TableLine: RowLayout {
        id: line
        property var item: null
        readonly property bool protectedItem: !!item && panel.locked.has(item.key)
        readonly property bool retained: !!item && item.dependencies.some(key => !panel.chosen.has(key))
        spacing: 10
        anchors.fill: parent
        anchors.leftMargin: 14
        anchors.rightMargin: 20
        UiCheck {
            objectName: line.item ? "choose-" + line.item.name : "chooseAll"
            Layout.preferredWidth: 24
            enabled: line.item ? !line.protectedItem && !line.retained : panel.available.length > 0
            checked: line.item ? panel.chosen.has(line.item.key)
                               : panel.selected.length > 0 && panel.selected.length === panel.available.length
            Accessible.name: line.item ? "Select " + line.item.name : "Select all unlocked items"
            onClicked: {
                if (!line.item) panel.selectAll(checked)
                else {
                    panel.wanted[line.item.key] = checked
                    panel.wantedChanged()
                }
            }
        }
        ToolButton {
            objectName: line.item ? "lock-" + line.item.name : "lockHeader"
            Layout.preferredWidth: 28
            enabled: !!line.item
            icon.source: !line.item || line.protectedItem ? "icons/lock.svg" : "icons/unlock.svg"
            icon.width: 16; icon.height: 16
            icon.color: line.protectedItem ? palette.link : palette.placeholderText
            Accessible.name: line.protectedItem ? "Unlock for cleanup" : "Protect from cleanup"
            ToolTip.visible: hovered
            ToolTip.text: Accessible.name
            onClicked: panel.toggleLock(line.item.key)
        }
        Cell {
            Layout.preferredWidth: 114
            heading: !line.item
            text: line.item?.kind ?? "Type"
        }
        Cell {
            Layout.preferredWidth: line.width * 0.24
            heading: !line.item
            font.weight: Font.DemiBold
            text: line.item?.name ?? "Name"
        }
        Cell {
            Layout.fillWidth: true
            heading: !line.item
            color: palette.placeholderText
            text: line.item?.location ?? "Location"
        }
        Cell {
            Layout.minimumWidth: 242
            Layout.preferredWidth: 242
            heading: !line.item
            text: line.retained ? "Required by a footprint being kept." : line.item?.reason ?? "Reason"
            wrapMode: Text.WordWrap
            maximumLineCount: 2
            elide: Text.ElideNone
        }
        Cell {
            Layout.preferredWidth: 100
            heading: !line.item
            readonly property bool deleting: !!line.item && panel.chosen.has(line.item.key)
            text: heading ? "Action" : line.protectedItem ? "Locked" : !deleting ? "Keep" :
                  line.item.isFile ? "Delete file" : "Remove entry"
            color: !deleting ? palette.placeholderText : line.item.isFile ? panel.danger : palette.link
        }
    }

    contentItem: ColumnLayout {
        spacing: 12
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: !panel.selected.length ? "Select items to remove. Only footprints marked by JLCPCB Importer are listed." : [
                panel.files ? "Permanently delete " + panel.files + " unreferenced file" + (panel.files === 1 ? "." : "s.") : "",
                panel.entries ? "Remove " + panel.entries + " stale library " + (panel.entries === 1 ? "entry." : "entries.") : ""
            ].filter(Boolean).join("  ")
        }
        Label {
            visible: panel.scan.warnings.length > 0
            Layout.fillWidth: true
            color: panel.danger
            text: "Scan reported warnings. Check the log before continuing."
        }
        Rectangle {
            Layout.fillWidth: true
            Layout.fillHeight: true
            radius: 7
            color: palette.base
            border.color: palette.mid
            Item {
                id: header
                anchors { top: parent.top; left: parent.left; right: parent.right; leftMargin: 1; rightMargin: 1 }
                height: 36
                TableLine {}
                Rectangle { anchors.bottom: parent.bottom; width: parent.width; height: 1; color: palette.mid }
            }
            ListView {
                id: list
                objectName: "cleanupRows"
                anchors { top: header.bottom; bottom: parent.bottom; left: header.left; right: header.right; bottomMargin: 6 }
                clip: true
                model: panel.scan.rows
                ScrollBar.vertical: ScrollBar {}
                delegate: Rectangle {
                    required property var modelData
                    required property int index
                    width: list.width
                    height: 50
                    color: hover.hovered ? palette.alternateBase : index % 2 ? "transparent" : palette.window
                    TableLine { item: parent.modelData }
                    HoverHandler { id: hover }
                    ToolTip.visible: hover.hovered
                    ToolTip.delay: 450
                    ToolTip.text: modelData.path
                }
            }
        }
        Label {
            color: palette.placeholderText
            font.pixelSize: 12
            text: "Locks are saved immediately for this project, even if you cancel. Keeping a footprint also keeps its models."
        }
    }
    footer: UiDialogButtons {
        UiButton { objectName: "cancelCleanup"; text: "Cancel"; onClicked: panel.reject() }
        UiButton {
            objectName: "confirmCleanup"
            primary: true
            palette.highlight: "#bd3545"
            enabled: panel.selected.length > 0
            text: "Clean library (" + panel.selected.length + ")"
            onClicked: panel.accept()
        }
    }
}
