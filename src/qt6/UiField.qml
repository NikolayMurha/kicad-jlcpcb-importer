import QtQuick
import QtQuick.Controls

TextField {
    id: field
    implicitHeight: 32
    leftPadding: 10
    rightPadding: 10
    selectByMouse: true
    background: Rectangle {
        radius: 6
        color: field.palette.base
        border.color: field.activeFocus ? field.palette.highlight : field.palette.mid
        Behavior on border.color { ColorAnimation { duration: 110 } }
    }
}
