import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

RowLayout {
    id: gallery
    required property var photos
    property int photoIndex: 0
    property int tile: 58
    property string prefix: ""
    visible: photos.length > 1
    spacing: 4

    function step(offset) {
        if (!photos.length) return
        photoIndex = (photoIndex + offset + photos.length) % photos.length
        strip.positionViewAtIndex(photoIndex, ListView.Contain)
    }

    Layout.fillWidth: true
    Layout.preferredHeight: gallery.tile
    UiButton {
        objectName: gallery.prefix + "previousPhoto"
        text: "‹"; font.pixelSize: 23; flat: true
        Accessible.name: "Previous photo"
        onClicked: gallery.step(-1)
    }
    Item { Layout.fillWidth: true }
    ListView {
        id: strip
        objectName: gallery.prefix + "photoStrip"
        Layout.preferredHeight: gallery.tile
        Layout.preferredWidth: Math.max(0, Math.min(gallery.width - 80, count * (gallery.tile + spacing) - spacing))
        orientation: ListView.Horizontal
        spacing: 6
        clip: true
        model: gallery.visible ? gallery.photos : []
        delegate: Rectangle {
            required property string modelData
            required property int index
            width: gallery.tile; height: gallery.tile; radius: 6
            color: "white"
            border.width: gallery.photoIndex === index ? 2 : 1
            border.color: gallery.photoIndex === index ? strip.palette.highlight : strip.palette.mid
            Image {
                anchors.fill: parent
                anchors.margins: 4
                asynchronous: true
                fillMode: Image.PreserveAspectFit
                source: parent.modelData
            }
            MouseArea {
                anchors.fill: parent
                hoverEnabled: true
                cursorShape: Qt.PointingHandCursor
                onEntered: gallery.photoIndex = index
                onClicked: gallery.photoIndex = index
            }
        }
    }
    Item { Layout.fillWidth: true }
    UiButton {
        objectName: gallery.prefix + "nextPhoto"
        text: "›"; font.pixelSize: 23; flat: true
        Accessible.name: "Next photo"
        onClicked: gallery.step(1)
    }
}
