import QtQuick
import QtQuick.Controls

Dialog {
    id: dialog
    padding: 20
    footer: UiDialogButtons { visible: count > 0 }
    background: Rectangle {
        radius: 12
        color: dialog.palette.window
        border.color: dialog.palette.mid
    }
    header: Label {
        text: dialog.title
        font.pixelSize: dialog.font.pixelSize + 3
        font.weight: Font.DemiBold
        leftPadding: 20
        topPadding: 18
    }
    Overlay.modal: Rectangle { color: "#77090910" }
}
