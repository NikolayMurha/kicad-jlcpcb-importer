import QtQuick
import QtQuick.Controls

Button {
    id: control
    property bool primary: false
    palette.buttonText: primary ? "white" : ApplicationWindow.window?.ink ?? "#24252d"
    property bool active: checked
    property bool iconOnly: display === AbstractButton.IconOnly
    implicitHeight: 32
    implicitWidth: Math.max(32, contentItem.implicitWidth + leftPadding + rightPadding)
    leftPadding: iconOnly ? 7 : 11
    rightPadding: leftPadding
    spacing: 6
    font.weight: Font.Medium
    icon.width: 17
    icon.height: 17
    icon.color: primary ? "white" : active ? control.palette.link : control.palette.windowText
    opacity: enabled ? 1 : 0.48
    background: Rectangle {
        radius: 6
        color: control.primary ? (control.hovered ? Qt.lighter(control.palette.highlight,1.12) : control.palette.highlight)
             : control.down || control.active ? control.palette.alternateBase
             : control.hovered ? control.palette.midlight
             : control.flat ? "transparent" : control.palette.base
        border.width: control.visualFocus ? 2 : control.flat && !control.active ? 0 : 1
        border.color: control.visualFocus ? control.palette.link
                    : control.primary || control.active ? control.palette.highlight : control.palette.mid
        Behavior on color { ColorAnimation { duration: 100 } }
    }
}
