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
    property bool showLocks: false
    readonly property var protectedRows: bridge?.cleanupLocks || []
    readonly property var candidates: {
        const groups = new Map()
        for (const row of scan.rows) {
            if (locked.has(row.key) || locked.has(row.libraryKey)) continue
            if (!groups.has(row.libraryKey)) groups.set(row.libraryKey, [])
            groups.get(row.libraryKey).push(row)
        }
        const result = []
        groups.forEach(group => { for (const row of group) result.push(row) })
        return result
    }
    readonly property var keys: new Set(candidates.map(r => r.key))
    readonly property var available: candidates.filter(r => r.dependencies.every(key => keys.has(key)))
    readonly property var selected: available.filter(r => wanted[r.key] &&
        r.dependencies.every(key => wanted[key])).map(r => r.key)
    readonly property var chosen: new Set(selected)
    readonly property int files: scan.rows.filter(r => r.isFile && chosen.has(r.key)).length
    readonly property int entries: selected.length - files

    function toggleLock(key) {
        const unlockLibrary = locked.has(key) && key.startsWith("library:")
        const next = locked.has(key) ? locks.filter(k => k !== key) : locks.concat(key)
        if (bridge.save({cleanup_locks: next})) {
            const remaining = Object.assign({}, wanted)
            for (const row of scan.rows) {
                if (row.key === key || row.libraryKey === key) delete remaining[row.key]
            }
            wanted = remaining
            if (unlockLibrary) {
                close()
                bridge.action("Scan", {})
            } else if (!protectedRows.length) showLocks = false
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
        showLocks = !candidates.length && protectedRows.length > 0
        open()
        list.positionViewAtBeginning()
    }

    component Cell: Label {
        property bool heading: false
        font.pixelSize: panel.font.pixelSize - (heading ? 2 : 1)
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
        anchors.leftMargin: panel.showLocks ? 14 : 34
        anchors.rightMargin: 20
        UiCheck {
            objectName: line.item ? "choose-" + line.item.name : "chooseAll"
            Layout.preferredWidth: 24
            visible: !panel.showLocks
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
        Cell {
            Layout.preferredWidth: 114
            heading: !line.item
            text: line.item?.kind ?? "Type"
        }
        ToolButton {
            objectName: line.item ? "lock-" + line.item.name : "lockHeader"
            Layout.preferredWidth: 28
            visible: !!line.item
            icon.source: !line.item || line.protectedItem ? "icons/lock.svg" : "icons/unlock.svg"
            icon.width: 16; icon.height: 16
            icon.color: line.protectedItem ? palette.link : palette.placeholderText
            Accessible.name: line.protectedItem ? "Unlock for cleanup" : "Protect from cleanup"
            ToolTip.visible: hovered
            ToolTip.text: Accessible.name
            onClicked: panel.toggleLock(line.item.key)
        }
        Cell {
            Layout.preferredWidth: line.width * 0.24 + (line.item ? 0 : 38)
            leftPadding: line.item ? 0 : 38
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
        RowLayout {
            spacing: 8
            UiButton {
                objectName: "cleanupCandidates"
                text: "Candidates (" + panel.candidates.length + ")"
                active: !panel.showLocks
                onClicked: panel.showLocks = false
            }
            UiButton {
                objectName: "cleanupLocked"
                text: "Locked (" + panel.protectedRows.length + ")"
                icon.source: "icons/lock.svg"
                active: panel.showLocks
                onClicked: panel.showLocks = true
            }
        }
        Label {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            text: panel.showLocks ? "Unlock an item to allow cleanup. Unlocking a library rescans the project and resets the selection."
                : !panel.selected.length ? "Review unused files, including older imports and manually added parts. Lock a library to exclude it from cleanup." : [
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
                model: panel.showLocks ? panel.protectedRows : panel.candidates
                Label {
                    anchors.centerIn: parent
                    visible: list.count === 0
                    color: palette.placeholderText
                    text: panel.showLocks ? "No locked items" : "No remaining candidates"
                }
                ScrollBar.vertical: ScrollBar {}
                delegate: Column {
                    id: row
                    required property var modelData
                    required property int index
                    width: list.width
                    Rectangle {
                        visible: !panel.showLocks && (row.index === 0 ||
                            panel.candidates[row.index - 1]?.libraryKey !== row.modelData.libraryKey)
                        width: parent.width
                        height: 40
                        color: palette.alternateBase
                        RowLayout {
                            anchors { fill: parent; leftMargin: 16; rightMargin: 16 }
                            spacing: 6
                            Cell {
                                objectName: "libraryHeading"
                                text: "Library: " + (row.modelData.library || "")
                                font.pixelSize: panel.font.pixelSize
                                font.weight: Font.DemiBold
                                Layout.maximumWidth: list.width - 80
                            }
                            ToolButton {
                                objectName: "lockLibrary-" + row.modelData.library
                                Layout.preferredWidth: 28
                                Layout.preferredHeight: 28
                                icon.source: "icons/unlock.svg"
                                icon.width: 16; icon.height: 16
                                icon.color: palette.link
                                Accessible.name: "Exclude " + row.modelData.library + " from cleanup"
                                ToolTip.visible: hovered
                                ToolTip.text: Accessible.name
                                onClicked: panel.toggleLock(row.modelData.libraryKey)
                            }
                            Item { Layout.fillWidth: true }
                        }
                    }
                    Rectangle {
                        width: parent.width
                        height: 50
                        color: hover.hovered ? palette.alternateBase : row.index % 2 ? "transparent" : palette.window
                        TableLine { item: row.modelData }
                        HoverHandler { id: hover }
                        ToolTip.visible: hover.hovered
                        ToolTip.delay: 450
                        ToolTip.text: row.modelData.path
                    }
                }
            }
        }
        Label {
            color: palette.placeholderText
            font.pixelSize: panel.font.pixelSize - 1
            text: "Locks are saved immediately for this project, even if you cancel. Keeping a footprint also keeps its models."
        }
    }
    footer: UiDialogButtons {
        UiButton { objectName: "cancelCleanup"; text: "Cancel"; onClicked: panel.reject() }
        UiButton {
            objectName: "confirmCleanup"
            primary: true
            palette.highlight: "#bd3545"
            enabled: !panel.showLocks && panel.selected.length > 0
            text: "Clean library (" + panel.selected.length + ")"
            onClicked: panel.accept()
        }
    }
}
