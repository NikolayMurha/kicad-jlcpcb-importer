import QtQuick
import QtQuick.Controls

CheckBox {
    id: control
    spacing: 7
    padding: 4
    indicator: Rectangle {
        implicitWidth: 15
        implicitHeight: 15
        radius: 4
        x: control.text ? control.leftPadding : (control.width - width) / 2
        anchors.verticalCenter: parent.verticalCenter
        color: control.checked ? control.palette.highlight : control.palette.base
        border.color: control.visualFocus || control.hovered ? control.palette.link
                    : control.checked ? control.palette.highlight : control.palette.dark
        Text {
            anchors.centerIn: parent
            text: "✓"
            color: "white"
            font.pixelSize: 12
            font.bold: true
            visible: control.checked
        }
    }
}
