import QtQuick
import QtQuick.Controls

ListView {
    id:fields
    required property var values
    required property var bridge
    clip:true
    model:Object.keys(values)
    readonly property var labels: bridge.attributeLabels(model)
    ScrollBar.vertical:ScrollBar {}
    delegate:Row {
        required property string modelData
        width:fields.width-10;spacing:10;bottomPadding:12
        property var raw:fields.values[modelData]
        Label {
            id: fieldName
            width: Math.min(130, parent.width * 0.43)
            wrapMode: Text.Wrap
            text: fields.labels[modelData] ?? modelData
            color: palette.placeholderText
            font.pixelSize: (ApplicationWindow.window?.font.pixelSize ?? 14) - 1
            textFormat: Text.PlainText
        }
        Label {
            width:parent.width-fieldName.width-parent.spacing;wrapMode:Text.Wrap;textFormat:Text.PlainText
            text:typeof parent.raw==="object"?JSON.stringify(parent.raw):String(parent.raw)
            MouseArea {
                anchors.fill:parent;acceptedButtons:Qt.RightButton|Qt.LeftButton
                onClicked: {menu.key=modelData;menu.value=parent.text;menu.popup()}
            }
        }
    }
    Menu {
        id:menu;property string key;property string value
        MenuItem {text:"Copy value";onTriggered:fields.bridge.copy(menu.value)}
        MenuItem {text:"Copy property";onTriggered:fields.bridge.copy(menu.key)}
        MenuItem {text:"Copy both";onTriggered:fields.bridge.copy(menu.key+": "+menu.value)}
    }
}
