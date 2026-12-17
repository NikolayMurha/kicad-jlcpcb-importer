import QtQuick
import QtQuick.Controls

ComboBox {
    id: control
    implicitHeight: 32
    leftPadding: 10
    rightPadding: 28
    background: Rectangle {
        radius: 6
        color: control.hovered ? control.palette.midlight : control.palette.base
        border.color: control.visualFocus || control.down ? control.palette.highlight : control.palette.mid
    }
    indicator: Label {
        text: "⌄"
        font.pixelSize: 16
        color: control.palette.placeholderText
        anchors.right: parent.right
        anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        anchors.verticalCenterOffset: -3
    }
}
