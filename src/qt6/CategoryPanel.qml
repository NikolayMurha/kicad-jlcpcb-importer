import QtQuick
import QtQuick.Controls
import QtQuick.Layouts

Rectangle {
    id: panel
    required property var bridge
    required property var categories
    required property var categoryCounts
    required property int maximumPanelWidth
    required property int textSize
    required property int categoryLabelSize
    property int preferredPanelWidth: bridge.categoryWidth()
    function boundedWidth(value) {
        return Math.max(216, Math.min(Math.round(value), maximumPanelWidth))
    }
    property var facets: []
    property string category: ""
    property string subcategory: ""
    property var filters: ({})
    property bool browsing: true
    property string expanded: ""
    property string categoryQuery: ""
    property var collapsedMatches: []
    property bool favoritesOpen: true
    readonly property var favorites: bridge.favoriteCategories.filter(f =>
        categories[f.first] && (!f.second || categories[f.first].includes(f.second)))
    onCategoryQueryChanged: collapsedMatches = []
    onBrowsingChanged: find.text = browsing ? categoryQuery : ""
    property int indexed: -1
    readonly property string title: subcategory || category
    readonly property var labels: bridge.attributeLabels(facets.map(f => f.name).concat(Object.keys(filters)))
    function attributeLabel(name) {
        return labels[name] ?? name
    }
    readonly property var chips: Object.keys(filters).map(key => {
        let f = filters[key]
        let values = f.values.slice()
        if (f.min) values.push("≥ " + f.min)
        if (f.max) values.push("≤ " + f.max)
        return {key:key, title:attributeLabel(key) + " · " + values.join(", ")}
    })
    signal changed()
    Connections {
        target: panel.bridge
        function onRememberCategoryFiltersChanged() {
            if (panel.bridge.rememberCategoryFilters && panel.chips.length)
                panel.bridge.saveFacets(panel.category, panel.subcategory, panel.filters)
        }
    }
    color: palette.window
    clip: true
    component FavoriteButton: UiButton {
        required property string first
        required property string second
        property Item sourceRow
        readonly property bool saved: panel.favorites.some(f => f.first === first && f.second === second)
        flat: true
        hoverEnabled: true
        display: AbstractButton.IconOnly
        implicitWidth: 28
        implicitHeight: 28
        leftPadding: 6
        icon.width: 16
        icon.height: 16
        icon.source: saved ? "icons/star-filled.svg" : "icons/star.svg"
        icon.color: saved || hovered ? palette.link : palette.placeholderText
        text: saved ? "Remove from Favorites" : "Add to Favorites"
        Accessible.name: text + " · " + (second || first)
        ToolTip.visible: hovered
        ToolTip.delay: 400
        ToolTip.text: text
        onClicked: panel.toggleFavorite(first, second, !saved, sourceRow)
    }
    function toggleFavorite(first, second, save, sourceRow) {
        const keepPosition = sourceRow && !categoryQuery.trim() && !list.atYBeginning
        const shortcut = sourceRow?.modelData.shortcut
        const offset = keepPosition ? sourceRow.mapToItem(list, 0, 0).y : 0
        const scroll = list.contentY - list.originY
        if (save) favoritesOpen = true
        bridge.setCategoryFavorite(first, second, save)
        if (!keepPosition) return
        if (shortcut) {
            list.forceLayout()
            list.contentY = list.originY + Math.min(scroll, Math.max(0, list.contentHeight - list.height))
        } else {
            restoreRow(entries.findIndex(row => !row.shortcut && row.first === first &&
                                         (row.second || "") === second), offset)
        }
    }
    function toggleGroup(first, open, offset) {
        list.cancelFlick()
        if (categoryQuery.trim()) {
            collapsedMatches = open ? collapsedMatches.concat(first)
                                    : collapsedMatches.filter(name => name !== first)
        } else expanded = open ? "" : first

        // Closing a sibling above the click can change both the index and the row heights.
        restoreRow(entries.findIndex(row => row.group && row.first === first), offset)
    }
    function restoreRow(index, offset) {
        if (index < 0) return
        list.forceLayout()
        list.positionViewAtIndex(index, ListView.Center)
        const anchor = list.itemAtIndex(index)
        if (anchor) {
            const bottom = list.originY + list.contentHeight - list.height
            list.contentY = Math.max(list.originY, Math.min(anchor.y - offset, bottom))
        }
    }
    function choose(first, second, refresh = true) {
        browsing = !first
        if (!first) find.clear()
        if (!first && !category) return
        filters = first ? bridge.savedFacets(first, second) : ({})
        facets = []
        category = first
        subcategory = second
        if (refresh) changed()
    }
    function apply(key, values, low, high) {
        let next = Object.assign({}, filters)
        if (!values.length && !low && !high) delete next[key]
        else next[key] = {values, min:low, max:high}
        filters = next
        bridge.saveFacets(category, subcategory, filters)
        changed()
    }
    function clearAttributes() {
        filters = ({})
        bridge.saveFacets(category, subcategory, filters)
        changed()
    }
    function edit(facet) {
        let old = filters[facet.name] || {values:[], min:"", max:""}
        picker.name = facet.name
        picker.unit = facet.unit
        picker.chosen = old.values.slice()
        low.text = old.min
        high.text = old.max
        query.clear()
        let choices = bridge.facetValues(facet.name)
        for (let v of picker.chosen)
            if (!choices.some(o => o.label === v)) choices.unshift({label:v, count:0})
        picker.options = choices
        picker.y = Math.max(8, Math.min(panel.mapToItem(picker.parent,0,0).y, picker.parent.height - picker.height - 8))
        picker.open()
        query.forceActiveFocus()
    }
    readonly property var entries: {
        let q = find.text.trim().toLowerCase()
        let rows = []
        if (!browsing) {
            for (let f of facets)
                if (f.name.toLowerCase().includes(q) || attributeLabel(f.name).toLowerCase().includes(q)) rows.push(f)
            return rows
        }
        // Search already shows the original category with its star.
        if (!q && favorites.length) {
            rows.push({name:"Favorites", favoritesHeader:true, group:true, open:favoritesOpen})
            if (favoritesOpen) {
                for (let f of favorites)
                    rows.push({name:f.second || f.first, first:f.first, second:f.second, child:true, shortcut:true})
            }
            rows[rows.length - 1].endsFavorites = true
        }
        for (let first of Object.keys(categories).sort()) {
            let matches = first.toLowerCase().includes(q)
            let children = categories[first].filter(s => s && (matches || s.toLowerCase().includes(q)))
            if (!matches && !children.length) continue
            let open = q ? !collapsedMatches.includes(first) : expanded === first
            rows.push({name:first, first, group:children.length > 0, open})
            if (open && children.length) {
                if (matches) rows.push({name:"All " + first, first, child:true, second:""})
                for (let second of children) rows.push({name:second, first, child:true, second})
            }
        }
        return rows
    }
    MouseArea {
        id: divider
        objectName: "categoryDivider"
        anchors.right: parent.right
        width: 10
        height: parent.height
        hoverEnabled: true
        cursorShape: Qt.SplitHCursor
        preventStealing: true
        property real grabOffset
        onPressed: mouse => grabOffset = width - mouse.x
        onPositionChanged: mouse => {
            if (pressed)
                panel.preferredPanelWidth = panel.boundedWidth(x + mouse.x + grabOffset)
        }
        onReleased: panel.bridge.saveCategoryWidth(panel.preferredPanelWidth)
        onDoubleClicked: {
            panel.preferredPanelWidth = 0
            panel.bridge.saveCategoryWidth(0)
        }
        Rectangle {
            anchors.right: parent.right
            height: parent.height
            width: divider.pressed || divider.containsMouse ? 2 : 1
            color: divider.pressed || divider.containsMouse ? palette.highlight : palette.mid
        }
        Rectangle {
            anchors.centerIn: parent
            width: 3; height: 42; radius: 1.5
            color: divider.pressed || divider.containsMouse ? palette.highlight : palette.dark
        }
    }
    Rectangle { width:parent.width; height:1; color:palette.mid }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 10
        spacing: 7
        RowLayout {
            Layout.fillWidth: true
            UiButton {
                objectName: "browseCategories"
                text: panel.browsing ? (panel.width < 260 && panel.category ? "All" : "All categories") : "‹  Categories"
                font.pixelSize: panel.textSize
                leftPadding: 6
                flat: true
                onClicked: {
                    if (panel.browsing) panel.choose("", "")
                    else { panel.expanded = panel.category; panel.browsing = true }
                }
            }
            Item { Layout.fillWidth: true }
            UiButton {
                visible: !!panel.category
                flat: true
                font.pixelSize: panel.textSize - 2
                leftPadding: 6
                text: panel.browsing ? "Filters ›" : "Reset"
                enabled: panel.browsing || panel.chips.length > 0
                onClicked: {
                    if (panel.browsing) panel.browsing = false
                    else panel.clearAttributes()
                }
            }
        }
        RowLayout {
            visible: !panel.browsing
            Layout.fillWidth: true
            Layout.leftMargin: 6
            Label {
                Layout.fillWidth: true
                text: panel.title
                font.pixelSize: panel.textSize
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font.weight: Font.DemiBold
                color: palette.link
            }
            FavoriteButton {
                objectName: "favoriteCurrent"
                first: panel.category
                second: panel.subcategory
            }
        }
        UiField {
            id: find
            objectName: "categorySearch"
            font.pixelSize: panel.textSize
            implicitHeight: 36
            onTextChanged: if (panel.browsing) panel.categoryQuery = text
            Layout.fillWidth: true
            placeholderText: panel.browsing ? "Find a category" : "Find an attribute"
            rightPadding: 30
            UiButton {
                anchors.right: parent.right
                anchors.verticalCenter: parent.verticalCenter
                visible: !!find.text
                flat: true
                text: "×"
                onClicked: find.clear()
            }
        }
        ListView {
            id: list
            objectName: "categoryList"
            Layout.fillWidth: true
            Layout.fillHeight: true
            clip: true
            model: panel.entries
            spacing: 2
            ScrollBar.vertical: ScrollBar { id: categoryScroll; objectName: "categoryScroll" }
            onModelChanged: scrollLetter.active = false
            onContentYChanged: {
                if (!panel.browsing || (!movingVertically && !categoryScroll.pressed)) return
                if (categoryScroll.pressed || Math.abs(verticalVelocity) >= 850 || scrollLetter.active)
                    Qt.callLater(showLetter)
            }
            function showLetter() {
                if (!panel.browsing || !visible) return
                // Rows wrap, so use the first visible item, not an estimated row height.
                const index = indexAt(1, Math.max(originY, contentY) + spacing)
                const row = panel.entries[index]
                if (!row) return
                scrollLetter.text = row.shortcut || row.favoritesHeader ? "★" : row.first.charAt(0).toUpperCase()
                scrollLetter.active = true
                letterTimeout.restart()
            }
            Timer { id: letterTimeout; interval: 550; onTriggered: scrollLetter.active = false }
            delegate: ItemDelegate {
                id: entry
                required property var modelData
                readonly property bool marked: panel.browsing ?
                    modelData.first === panel.category && (modelData.second || "") === panel.subcategory
                    : !!panel.filters[modelData.name]
                objectName: modelData.favoritesHeader ? "favoritesHeader" :
                            (modelData.shortcut ? "shortcut-" : "facet-") + modelData.name
                enabled: panel.browsing || panel.bridge.busy !== "Search"
                width: list.width - 7
                bottomInset: modelData.endsFavorites ? 10 : 0
                bottomPadding: topPadding + bottomInset
                height: Math.max(36, nameLabel.implicitHeight + 12) + bottomInset
                Rectangle {
                    objectName: "favoritesDivider"
                    visible: !!entry.modelData.endsFavorites
                    anchors.bottom: parent.bottom
                    anchors.bottomMargin: 4
                    width: parent.width
                    height: 1
                    color: entry.palette.mid
                }
                hoverEnabled: true
                ToolTip.visible: hovered && !star.hovered && (modelData.shortcut && !!modelData.second ||
                                 !panel.browsing && panel.attributeLabel(modelData.name) !== modelData.name)
                ToolTip.delay: 600
                ToolTip.text: modelData.shortcut ? modelData.first + " › " + modelData.name : modelData.name
                leftPadding: modelData.child ? 25 : 6
                rightPadding: 6
                background: Rectangle {
                    radius: 5
                    color: entry.marked ? palette.alternateBase : entry.hovered ? palette.midlight : "transparent"
                }
                contentItem: Item {
                    Label {
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !!entry.modelData.group
                        text: entry.modelData.open ? "⌄" : "›"
                        font.pixelSize: panel.textSize + 1
                        color: palette.windowText
                    }
                    Label {
                        id: nameLabel
                        anchors.verticalCenter: parent.verticalCenter
                        x: entry.modelData.group ? 17 : 0
                        width: Math.max(0, entry.availableWidth - x - (star.visible ? star.width + 3 :
                                        countLabel.visible ? countLabel.implicitWidth + 6 : 0))
                        text: {
                            const row = entry.modelData
                            if (row.favoritesHeader) return "Favorites (" + panel.favorites.length + ")"
                            if (row.first === undefined) return panel.attributeLabel(row.name)
                            const count = panel.categoryCounts[row.first]?.[row.second || ""]
                            return count === undefined ? row.name
                                : row.name + " (" + count.toLocaleString(Qt.locale("en_US"), "f", 0) + ")"
                        }
                        textFormat: Text.PlainText
                        font.pixelSize: panel.browsing && !entry.modelData.favoritesHeader
                                        ? panel.categoryLabelSize : panel.textSize
                        font.weight: entry.marked || entry.modelData.favoritesHeader ? Font.DemiBold :
                                     entry.modelData.group ? Font.Medium : Font.Normal
                        color: entry.marked || entry.modelData.favoritesHeader ? palette.link : palette.text
                        wrapMode: Text.Wrap
                    }
                    FavoriteButton {
                        id: star
                        sourceRow: entry
                        objectName: "star-" + entry.objectName
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        first: entry.modelData.first || ""
                        second: entry.modelData.second || ""
                        visible: panel.browsing && !!first && (!entry.modelData.child || !!second || !!entry.modelData.shortcut)
                        opacity: saved || hovered || visualFocus || entry.hovered ? 1 : 0.75
                    }
                    Label {
                        id: countLabel
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        visible: !panel.browsing
                        text: entry.marked ? "✓" : String(entry.modelData.size ?? "")
                        color: entry.marked ? palette.link : palette.placeholderText
                        font.pixelSize: panel.textSize - 2
                    }
                }
                onClicked: {
                    if (!panel.browsing) panel.edit(modelData)
                    else if (modelData.favoritesHeader) panel.favoritesOpen = !panel.favoritesOpen
                    else if (modelData.group)
                        panel.toggleGroup(modelData.first, modelData.open, entry.mapToItem(list, 0, 0).y)
                    else panel.choose(modelData.first, modelData.second || "")
                }
            }
            Label {
                visible: !list.count
                font.pixelSize: panel.textSize - 2
                width: list.width
                topPadding: 12
                horizontalAlignment: Text.AlignHCenter
                color: palette.placeholderText
                text: panel.indexed >= 0 ? "Indexing attributes…" : panel.bridge.busy === "Search" ? "Searching…" : "No matches"
            }
        }
    }

    Label {
        id: scrollLetter
        objectName: "categoryScrollLetter"
        parent: list
        property bool active: false
        z: 2
        anchors.right: parent.right
        anchors.rightMargin: categoryScroll.width + 6
        y: Math.max(0, Math.min(list.height - height, categoryScroll.y +
            (categoryScroll.visualPosition + categoryScroll.visualSize / 2) * categoryScroll.height - height / 2))
        width: 38
        height: 38
        horizontalAlignment: Text.AlignHCenter
        verticalAlignment: Text.AlignVCenter
        font.pixelSize: 21
        font.weight: Font.DemiBold
        color: palette.highlightedText
        background: Rectangle { radius: 10; color: palette.highlight }
        visible: panel.browsing && opacity > 0
        opacity: active ? 1 : 0
        Behavior on opacity { NumberAnimation { duration: 120 } }
    }

    Popup {
        id: picker
        objectName: "attributePopup"
        parent: Overlay.overlay
        x: Math.min(panel.width + 6, parent.width - width - 8)
        width: 354 + Math.max(0, panel.textSize - 16) * 18
        height: Math.min(490, parent.height - 16)
        padding: 15
        focus: true
        modal: true
        property string name
        property string unit
        property var chosen: []
        property var options: []
        readonly property var shown: {
            let q = query.text.trim().toLowerCase()
            return options.filter(v => v.label.toLowerCase().includes(q))
        }
        readonly property string error: panel.bridge.rangeError(low.text, high.text, unit)
        background: Rectangle { radius: 10; color: palette.base; border.color: palette.mid }
        contentItem: ColumnLayout {
            spacing: 9
            RowLayout {
                Label {
                    text: panel.attributeLabel(picker.name)
                    font.pixelSize: panel.textSize
                    font.weight: Font.DemiBold
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                }
                UiButton { flat:true; text:"Clear"; onClicked: { picker.chosen = []; low.clear(); high.clear() } }
            }
            RowLayout {
                visible: !!picker.unit
                UiField { id:low; objectName:"rangeMin"; Layout.fillWidth:true; placeholderText:"Min (" + picker.unit + ")" }
                Label { text:"–" }
                UiField { id:high; objectName:"rangeMax"; Layout.fillWidth:true; placeholderText:"Max (" + picker.unit + ")" }
            }
            Label { visible: !!picker.error; text:picker.error; color:palette.link; font.pixelSize: panel.textSize - 2 }
            UiField { id:query; objectName:"valueSearch"; Layout.fillWidth:true; placeholderText:"Find a value" }
            ListView {
                id: values
                objectName: "attributeValues"
                onModelChanged: positionViewAtBeginning()
                Layout.fillWidth: true
                Layout.fillHeight: true
                clip: true
                model: picker.shown
                ScrollBar.vertical: ScrollBar {}
                delegate: RowLayout {
                    required property var modelData
                    width: values.width - 10
                    height: Math.max(32, option.implicitHeight)
                    UiCheck {
                        id: option
                        objectName: "value-" + modelData.label
                        Layout.fillWidth: true
                        Layout.minimumWidth: 0
                        text: modelData.label
                        checked: picker.chosen.includes(modelData.label)
                        contentItem: Label {
                            leftPadding: option.indicator.width + option.spacing
                            text: option.text
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            verticalAlignment: Text.AlignVCenter
                        }
                        onClicked: picker.chosen = checked ? picker.chosen.concat(text) : picker.chosen.filter(x=>x!==text)
                    }
                    Label {
                        text: modelData.count.toLocaleString(Qt.locale("en_US"),"f",0)
                        color: palette.placeholderText
                        font.pixelSize: panel.textSize - 2
                    }
                }
            }
            RowLayout {
                Label { text:picker.chosen.length + " selected"; Layout.fillWidth:true; color:palette.placeholderText }
                UiButton { text:"Cancel"; onClicked:picker.close() }
                UiButton {
                    objectName: "applyFacet"
                    text: "Apply"; primary:true; enabled: !picker.error
                    onClicked: {
                        picker.close()
                        panel.apply(picker.name, picker.chosen, low.text.trim(), high.text.trim())
                    }
                }
            }
        }
    }
}
