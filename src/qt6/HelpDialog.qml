import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

UiDialog {
    id: help
    required property var bridge
    readonly property string repository: "https://github.com/NikolayMurha/kicad-jlcpcb-importer"
    anchors.centerIn: parent
    width: 600
    height: 500
    modal: true
    title: "JLCPCB Importer Qt 6"
    standardButtons: Dialog.Close
    onAboutToShow: tabs.currentIndex = 0

    component Heading: Label {
        font.pixelSize: help.font.pixelSize + 1
        font.weight: Font.DemiBold
    }
    component Paragraph: Label {
        Layout.fillWidth: true
        wrapMode: Text.WordWrap
        lineHeight: 1.2
    }
    component LinkButton: UiButton {
        required property string url
        enabled: help.bridge.online
        ToolTip.visible: hovered
        ToolTip.text: url
        onClicked: help.bridge.openUrl(url)
    }

    contentItem: ColumnLayout {
        spacing: 18
        TabBar {
            id: tabs
            objectName: "helpTabs"
            Layout.fillWidth: true
            spacing: 8
            padding: 0
            background: null
            SectionTab { text: "About" }
            SectionTab { text: "Quick start" }
            SectionTab { text: "Version history" }
            SectionTab { text: "License" }
        }
        StackLayout {
            currentIndex: tabs.currentIndex
            Layout.fillHeight: true
            ColumnLayout {
                spacing: 12
                RowLayout {
                    spacing: 14
                    Image { source: "../../qt-plugin/chip_48.png"; sourceSize: Qt.size(44, 44) }
                    ColumnLayout {
                        Heading { text: "JLCPCB Importer Qt 6" }
                        Label { objectName: "helpVersion"; text: "Version " + help.bridge.qtVersion }
                    }
                }
                Paragraph { text: "Search the JLCPCB catalog and import symbols, footprints and 3D models into KiCad." }
                Rectangle { Layout.fillWidth: true; height: 1; color: help.palette.mid }
                RowLayout {
                    spacing: 10
                    Column {
                        Rectangle { width: 30; height: 10; color: "#0057b7" }
                        Rectangle { width: 30; height: 10; color: "#ffdd00" }
                        Accessible.name: "Ukrainian flag"
                    }
                    Heading { text: "Stand with Ukraine" }
                }
                Paragraph {
                    text: "We condemn Russia’s invasion of Ukraine. You can support Ukraine through UNITED24."
                }
                RowLayout {
                    spacing: 10
                    LinkButton {
                        objectName: "helpDonation"
                        text: "Donate via UNITED24 ↗"
                        url: "https://u24.gov.ua/donate/"
                    }
                    LinkButton {
                        objectName: "helpRepository"
                        text: "GitHub repository ↗"
                        url: help.repository + "/tree/qt6"
                    }
                }
                UiButton {
                    text: "Territorial Use License 1.0  ›"
                    flat: true
                    onClicked: tabs.currentIndex = 3
                }
                Item { Layout.fillHeight: true }
            }
            ColumnLayout {
                spacing: 8
                Heading { text: "Search" }
                Paragraph { text: "Enter a description, manufacturer part number or LCSC IDs such as C1002, C1003. Use Ω and µ for component values. Filters apply to all results." }
                Heading { text: "Select and inspect" }
                Paragraph { text: "Click a row to inspect it without changing the import list. Use checkboxes or Ctrl / Cmd to toggle rows and Shift for a range. Double-click for details." }
                Heading { text: "Import" }
                Paragraph { text: "Click Import in a row for one part or Import (N) in the table header for a batch. Choose the destination library in Settings. Open Tools for BOM import, re-import, library management and cleanup." }
                Item { Layout.fillHeight: true }
            }
            ListView {
                clip: true
                spacing: 20
                ScrollBar.vertical: ScrollBar {}
                model: [
                    {
                        version: "2026.12.22-beta.5",
                        title: "Import & Place for KiCad 11",
                        notes: [
                            "One package for KiCad 10 and 11. KiCad 10 keeps manual symbol placement.",
                            "In KiCad 11, select objects to place a symbol nearby. With no selection, placement starts near the sheet center.",
                            "The new symbol is selected. Press M to move it."
                        ]
                    },
                    {
                        version: "2026.12.21-beta.4",
                        title: "Shared library fixes",
                        notes: [
                            "Find imported symbols in multiline KiCad library tables.",
                            "Read LCSC IDs even when a description contains unmatched parentheses.",
                            "Include the symbol metadata editor in the Qt download."
                        ]
                    },
                    {
                        version: "2026.12.20-beta.3",
                        title: "Parametric search and favorites",
                        notes: [
                            "Browse the category tree, pin favorites and filter by values or numeric ranges.",
                            "Filters are remembered per project and category. Change this or the text size in Settings → Plugin.",
                            "Refresh stock and prices for selected and visible parts with a 24-hour cache.",
                            "Inspect rows without losing checked parts and reopen the importer after closing it.",
                            "Launch from the KiCad 10.0.9 Schematic Editor and use Add Symbol after import."
                        ]
                    },
                    {
                        version: "2026.12.18-beta.2",
                        title: "Help and licensing",
                        notes: [
                            "Browse quick start instructions and release notes offline.",
                            "Find the project repository and UNITED24 in About.",
                            "Read the Territorial Use License 1.0 in Help."
                        ]
                    },
                    {
                        version: "2026.12.17-beta.1",
                        title: "First public Qt 6 beta",
                        notes: [
                            "Install alongside Classic with a separate plugin ID.",
                            "Choose a light, dark or automatic theme.",
                            "Browse photo galleries and keep recent searches and images locally.",
                            "Import one part or a selection and track progress per part.",
                            "Review cleanup by library and lock individual files or entire libraries."
                        ]
                    }
                ]
                delegate: ColumnLayout {
                    required property var modelData
                    id: release
                    width: ListView.view.width - 14
                    spacing: 9
                    Heading { text: release.modelData.version + "   ·   " + release.modelData.title }
                    Repeater {
                        model: release.modelData.notes
                        Paragraph {
                            required property string modelData
                            text: "•  " + modelData
                        }
                    }
                    LinkButton {
                        text: "Release on GitHub ↗"
                        url: help.repository + "/releases/tag/qt6-" + release.modelData.version
                    }
                }
            }
            ScrollView {
                id: licenseView
                clip: true
                contentWidth: availableWidth
                ScrollBar.horizontal.policy: ScrollBar.AlwaysOff
                TextArea {
                    objectName: "helpLicense"
                    readOnly: true
                    selectByMouse: true
                    textFormat: TextEdit.PlainText
                    wrapMode: TextEdit.Wrap
                    text: help.bridge.licenseText
                    background: null
                    rightPadding: 18
                }
            }
        }
    }
}
