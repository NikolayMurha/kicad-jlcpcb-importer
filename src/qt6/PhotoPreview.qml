import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Pane {
    id: preview
    objectName: "photoPreview"
    property string code: ""
    property var photos: []
    property alias photoIndex: gallery.photoIndex
    readonly property bool multiple: photos.length > 1
    property Item anchorItem: null
    property bool overAnchor: false
    visible: false
    z: 30
    padding: 10
    width: 370
    height: 350 + 2 * padding + (multiple ? 66 : 0) + 26

    function enter(item, part, urls, index = -1) {
        if (!urls?.length) return
        dismiss.stop()
        overAnchor = true
        if (anchorItem === item && code === part && (index < 0 || photoIndex === index)) return
        anchorItem = item
        code = part
        photoIndex = Math.max(0, index)
        photos = urls
        if (visible) showPhoto()
        else delay.restart()
    }

    function showPhoto() {
        if (!anchorItem) return
        const point = anchorItem.mapToItem(parent, anchorItem.width, anchorItem.height / 2)
        const left = point.x - anchorItem.width - width - 8
        x = point.x + width + 16 <= parent.width ? point.x + 8 : Math.max(8, left)
        y = Math.max(8, Math.min(point.y - height / 2, parent.height - height - 8))
        visible = true
    }

    function leave(item) {
        if (item !== anchorItem) return
        overAnchor = false
        delay.stop()
        if (!visible) reset()
        else if (!overCard.hovered) dismiss.restart()
    }

    function reset() {
        delay.stop()
        dismiss.stop()
        visible = false
        overAnchor = false
        anchorItem = null
        photos = []
        code = ""
    }

    Timer { id: delay; interval: 180; onTriggered: preview.showPhoto() }
    Timer { id: dismiss; interval: 220; onTriggered: preview.reset() }
    Shortcut { sequence: "Escape"; enabled: preview.visible; onActivated: preview.reset() }
    HoverHandler {
        id: overCard
        onHoveredChanged: {
            if (hovered) dismiss.stop()
            else if (preview.visible && !preview.overAnchor) dismiss.restart()
        }
    }

    background: Rectangle {
        radius: 10
        border.color: preview.palette.mid
        color: preview.palette.base
        Rectangle {
            anchors.fill: parent
            anchors.margins: -3
            radius: 13
            color: "transparent"
            border.width: 3
            border.color: "#10000000"
        }
    }

    contentItem: ColumnLayout {
        spacing: 8
        Rectangle {
            Layout.fillWidth: true
            Layout.preferredHeight: 350
            radius: 5
            color: "white"
            Image {
                id: photo
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                asynchronous: true
                source: preview.visible ? preview.photos[preview.photoIndex] || "" : ""
            }
            Image {
                id: fallback
                anchors.fill: parent
                fillMode: Image.PreserveAspectFit
                source: photo.status === Image.Error && preview.photoIndex === 0
                        ? preview.anchorItem?.source || "" : ""
            }
            BusyIndicator { anchors.centerIn: parent; running: photo.status === Image.Loading }
            Label {
                anchors.centerIn: parent
                text: "Image unavailable"
                color: "#656775"
                visible: photo.status === Image.Error && fallback.status !== Image.Ready
            }
        }
        PhotoStrip {
            id: gallery
            photos: preview.visible ? preview.photos : []
        }
        RowLayout {
            Layout.fillWidth: true
            Layout.preferredHeight: 18
            Label { text: preview.code; font.weight: Font.Medium }
            Item { Layout.fillWidth: true }
            Label {
                visible: preview.multiple
                color: palette.placeholderText
                text: (preview.photoIndex + 1) + " / " + preview.photos.length
            }
        }
    }
}
