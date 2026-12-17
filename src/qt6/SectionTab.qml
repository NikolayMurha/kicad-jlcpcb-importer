import QtQuick
import QtQuick.Controls

TabButton {
    id: tab
    implicitHeight: 38
    horizontalPadding: 14
    verticalPadding: 8
    hoverEnabled: true
    contentItem: Label {
        text: tab.text
        textFormat: Text.PlainText
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.weight: tab.checked ? Font.DemiBold : Font.Medium
        color: tab.checked ? tab.palette.link : tab.palette.windowText
    }
    background: Rectangle {
        radius: 7
        color: tab.checked ? Qt.alpha(tab.palette.highlight, 0.14)
             : tab.hovered ? tab.palette.midlight : tab.palette.base
        border.color: tab.checked || tab.visualFocus ? tab.palette.highlight : tab.palette.mid
        border.width: tab.visualFocus ? 2 : 1
    }
}
