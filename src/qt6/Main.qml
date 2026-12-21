import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files

ApplicationWindow {
    id: win
    required property var backend
    width: 1390; height: 830; minimumWidth: 990; minimumHeight: 640
    visible: true
    title: "JLCPCB Importer  ·  " + backend.project
    property string appearance: backend.options.qt6_theme || "system"
    readonly property bool dark: appearance === "dark" ||
        (appearance === "system" && Qt.styleHints.colorScheme === Qt.ColorScheme.Dark)
    readonly property color secondary: dark ? "#a5a6b1" : "#656775"
    readonly property color positive: dark ? "#59d3a1" : "#167850"
    readonly property color rule: dark ? "#2a2b31" : "#ebebef"
    readonly property int textLevel: settings.visible ? settings.textSizeLevel : backend.textSizeLevel
    readonly property int bodySize: 14 + 2 * textLevel
    readonly property int categoryLabelSize: 12 + 2 * textLevel
    readonly property int extra: Math.max(0, bodySize - 14)
    font.pixelSize: bodySize
    color: palette.window
    readonly property color surface: dark ? "#191a1f" : "#f8f8fa"
    readonly property color paper: dark ? "#141519" : "#ffffff"
    readonly property color ink: dark ? "#e7e7ed" : "#24252d"
    palette.window: surface
    palette.base: paper
    palette.windowText: ink
    palette.text: ink
    palette.buttonText: ink
    palette.button: surface
    palette.highlight: dark ? "#6963dc" : "#5b55d7"
    palette.highlightedText: "white"
    palette.link: dark ? "#adaaff" : "#544dc9"
    palette.alternateBase: dark ? "#292940" : "#eeedff"
    palette.mid: dark ? "#383940" : "#dcdde4"
    palette.midlight: dark ? "#26272e" : "#f2f2f6"
    palette.dark: dark ? "#61636e" : "#b5b7c4"
    palette.placeholderText: secondary
    palette.toolTipBase: paper
    palette.toolTipText: ink
    Shortcut {
        sequence: "Ctrl+K"
        context: Qt.WindowShortcut
        onActivated: { keyword.forceActiveFocus(); keyword.selectAll() }
    }
    property var prefs: backend.options.partselector || ({})
    readonly property var recentSearches: backend.searchHistory
    property string bomQuery: ""
    property var general: backend.options.general
    property var projectParts: ({})
    property var importStates: ({})
    property var catalog: ({label:"Reading catalog…", categories:{}})
    property var rows: []
    property var selection: []
    property var current: rows[results.currentIndex] || null
    property var quotes: ({})
    readonly property var currentDetails: {
        if (!current) return {}
        let q = quotes[current.code]
        if (!q) return current.details
        let fields = Object.assign({}, current.details, {Stock:q.stock, Price:q.tiers})
        delete fields["Last known"]
        return fields
    }
    property var live: ({})
    property var images: ({})
    property string pdf: live.pdf || (current ? current.pdf : "")
    property string status: "Ready"
    property string placementStage: ""
    property int placementSeconds: 0
    Timer {
        running: backend.busy === "Place"
        interval: 1000
        repeat: true
        onTriggered: win.placementSeconds++
        onRunningChanged: if (!running) win.placementSeconds = 0
    }
    property string sortKey: "LCSC Part"
    property bool descending: false
    property bool idle: backend.busy === ""
    property bool advanced: prefs.advanced_visible || false
    property bool panelOpen: true
    property bool inspectorOpen: !panelOpen || width >= 1220
    property bool showLog: false
    readonly property int rowHeight: 82 + extra * 4
    readonly property int photoSize: rowHeight - 6
    readonly property int photoColumnWidth: photoSize + 12
    readonly property bool placeMode: backend.schematicMode && !backend.placementUnavailable
    readonly property int identityWidth: photoColumnWidth + (placeMode ? 246 : 206) + extra * 14
    // The visual column order is independent of the catalog's field order.
    readonly property var parameterColumns: categoryPanel.facets
        .filter(f => !["Manufacturer","Package"].includes(f.name))
        .slice(0, 4).map(f => ({field: -1, key: f.name, label:categoryPanel.attributeLabel(f.name), width:130}))
    readonly property var makerColumn: ({field:6, label:"Manufacturer", key:"Manufacturer", width:134})
    readonly property var columns: [
        ...(categoryPanel.category ? [] : [makerColumn]),
        {field:5, label:"Availability", key:"Stock", width:112},
        {field:8, label:"Pricing", key:"Price", width:categoryPanel.category ? 84 : 151},
        {field:2, label:"Package", key:"Package", width:84},
        ...parameterColumns.slice(0, 2),
        ...(categoryPanel.category ? [makerColumn] : []),
        ...parameterColumns.slice(2),
        {field:3, label:"Joints", key:"Solder Joint", width:65},
        {field:4, label:"Type", key:"Library Type", width:80},
        {field:7, label:"Description", key:"Description", width:140}
    ]
    readonly property int totalWidth: columns.reduce((sum, col) => sum + baseWidth(col), 40 + identityWidth)
    function baseWidth(col) {
        return Math.round(col.width * (1 + extra / 14))
    }
    function columnWidth(col) {
        return baseWidth(col) + (col.field === 7 ? Math.max(0, results.width - totalWidth) : 0)
    }
    property var requested: []
    property string confirmation: ""
    property bool initialized: false
    PhotoPreview {
        id: preview
        onPhotoIndexChanged: {
            if (visible && anchorItem === inspectorPhoto)
                inspectorStrip.photoIndex = photoIndex
        }
    }
    onWidthChanged: preview.reset()
    onHeightChanged: preview.reset()
    onActiveChanged: if (!active) preview.reset()
    onCurrentChanged: {
        live = ({})
        if (current) backend.refreshQuote(current.code, true)
    }
    signal closeAccepted()
    onClosing: function(event) {
        if (!idle) {
            event.accepted = false
            notify("Wait for " + backend.busy + " to finish")
        } else {
            closeAccepted()
            backend.shutdown()
        }
    }
    function notify(text) {
        status = text
        logArea.append(text)
    }
    function ask(action, text) {
        confirmation = action
        promptLabel.text = text
        confirm.open()
    }
    function schedule() { if (initialized) debounce.restart() }
    function recallSearch(query) {
        historyPopup.close()
        keyword.text = query
        keyword.forceActiveFocus()
        keyword.cursorPosition = query.length
        search()
    }
    function search() {
        debounce.stop()
        backend.search({keyword:keyword.text, part_no:partNo.text, manufacturer:brand.text,
            package:pkg.text, solder_joints:joints.text, category:categoryPanel.category,
            subcategory:categoryPanel.subcategory, facets:categoryPanel.filters, stock:stock.checked,
            basic:basic.checked, extended:extended.checked,
            sort:sortKey, direction:descending ? "DESC" : "ASC"})
    }
    function saveFilters() {
        if (idle) backend.save({partselector:Object.assign({}, prefs, {basic:basic.checked,
            extended:extended.checked, stock:stock.checked, advanced_visible:advanced})})
    }
    function loadIds(ids) {
        debounce.stop()
        brand.clear(); pkg.clear(); joints.clear(); partNo.clear()
        categoryPanel.choose("", "", false)
        stock.checked = false; basic.checked = false; extended.checked = false
        keyword.text = ids.join(",")
        bomQuery = keyword.text
        requested = ids
        search()
    }
    function select(index, modifiers) {
        let code = rows[index].code
        if ((modifiers & Qt.ShiftModifier) && results.currentIndex >= 0) {
            selection = rows.slice(Math.min(results.currentIndex,index), Math.max(results.currentIndex,index)+1).map(r=>r.code)
        } else if (modifiers & (Qt.ControlModifier | Qt.MetaModifier)) {
            selection = selection.includes(code) ? selection.filter(c=>c!==code) : selection.concat(code)
        }
        // Browsing a row changes the inspector without changing the import list.
        if (results.currentIndex === index) backend.refreshQuote(code, true)
        results.currentIndex = index
    }
    function lcscUrl(code) {
        return "https://www.lcsc.com/product-detail/" + code + ".html"
    }
    function openDetails() {
        if (!current) return
        detailDialog.open()
        if (backend.online && idle) backend.action("Details", {code:current.code})
    }
    Component.onCompleted: backend.action("Catalog", {})
    Timer { id: debounce; interval: 450; onTriggered: win.search() }
    Connections {
        target: backend
        function onMessage(msg) { logArea.append(msg) }
        function onPartState(code, status, error) {
            win.importStates[code] = {status, error}
            win.importStatesChanged()
        }
        function onIndexing(count) { categoryPanel.indexed = count }
        function onProgress(value) { progress.value = backend.busy === "Place" ? 0 : value }
        function onPlacementStage(text) {
            win.placementStage = text
            logArea.append(text)
        }
        function onBusyChanged() { win.placementStage = "" }
        function onCacheCleared() {
            preview.reset()
            images = {}
        }
        function onQuoteReady(code, update) {
            if (rows.some(r => r.code === code)) {
                quotes[code] = update
                quotesChanged()
            }
        }
        function onPicture(code, url, photos) {
            if (url && (url.startsWith("image://parts/") || (backend.online && /^https?:/.test(url)))) {
                images = Object.assign({}, images, {[code]:{url, photos}})
            }
        }
        function onResult(name, data) {
            switch (name) {
            case "Catalog": case "Download":
                if (name === "Catalog") projectParts = data.imported || {}
                catalog = data; initialized = true
                if (name === "Download") { notify("Catalog installed"); win.search() }
                else if (data.missing && backend.online) downloadDialog.open()
                break
            case "Search":
                if (data.keyword !== bomQuery && data.keyword === keyword.text.trim())
                    backend.rememberSearch(data.keyword)
                preview.reset()
                quotes = ({})
                categoryPanel.facets = data.facets || []
                rows = data.rows
                selection = requested.length ? rows.map(r=>r.code) : selection.filter(code=>rows.some(row=>row.code===code))
                let missing = requested.length - selection.length
                requested = []
                results.currentIndex = rows.length ? 0 : -1
                results.positionViewAtBeginning()
                let total = data.total === undefined ? rows.length : data.total.toLocaleString(Qt.locale("en_US"),"f",0)
                status = (data.limited ? "First " + rows.length + (data.total ? " of " + total : "") : total) + " results  ·  " + data.elapsed + " ms"
                if (missing>0) notify(status + "  ·  " + missing + " IDs missing from catalog")
                break
            case "BOM": loadIds(data); break
            case "Place":
                notify(data)
                win.showMinimized()
                break
            case "Details": live = data; break
            case "Libraries": libraries.sources = data; libraries.start(); break
            case "Browse": libraries.items = data; break
            case "Re-import":
                if (data.length) {
                    reimport.ids = data
                    ask("Re-import", "Overwrite existing symbols and footprints for " + data.length + " parts?\n\n" + data.join(", "))
                } else notify("No LCSC IDs found")
                break
            case "Scan":
                if (data.rows.length || backend.cleanupLocks.length) cleanup.review(data)
                else notify("Nothing to clean. See log for scan details.")
                break
            case "Confirm rename": ask("Rename", "Rename existing library files?\n\n"+data.join("\n")); break
            case "Error":
                requested = []
                initialized = true
                if (catalog.label === "Reading catalog…") catalog = {label:"Catalog unavailable", categories:{}}
                notify(data); break
            default: notify(data)
            }
        }
    }
    component RowImport: ToolButton {
        id: actionButton
        required property string code
        objectName: "rowImport-" + code
        readonly property var job: win.importStates[code]
        readonly property string status: job ? job.status : win.projectParts[code] ? "imported" : "ready"
        readonly property color tint: status === "imported" ? win.positive :
                                      status === "failed" ? (win.dark ? "#ff8989" : "#b42332") : palette.link
        width: (win.placeMode ? 130 : 90) + win.extra * 7
        height: 21 + win.extra
        padding: 0
        enabled: win.idle && (backend.online || (win.placeMode && status === "imported"))
        hoverEnabled: true
        opacity: enabled || status !== "ready" ? 1 : 0.5
        text: status === "importing" ? "◌ Importing…" :
              win.placeMode ? (status === "imported" ? "↗ Place" : "+ Import & Place") :
              status === "imported" ? (hovered && enabled ? "↻ Reimport" : "✓ Imported") :
              status === "failed" ? (hovered && enabled ? "↻ Retry" : "⚠ Failed") : "+ Import"
        contentItem: Item {
            Row {
                objectName: "importContent"
                anchors.centerIn: parent
                height: parent.height
                spacing: actionButton.spacing
                Label {
                    text: actionButton.text.charAt(0)
                    color: actionButton.tint
                    width: 15
                    height: parent.height
                    font.pixelSize: win.bodySize + 1
                    horizontalAlignment: Text.AlignHCenter
                    verticalAlignment: Text.AlignVCenter
                }
                Label {
                    text: actionButton.text.slice(2)
                    color: win.ink
                    height: parent.height
                    font.pixelSize: win.bodySize - 2
                    verticalAlignment: Text.AlignVCenter
                }
            }
        }
        ToolTip.visible: hovered && (status === "failed" || backend.schematicMode)
        ToolTip.text: job?.error || backend.placementUnavailable ||
                      "Place near the selection or the sheet center. Press M in KiCad to move the symbol."
        onClicked: {
            if (win.placeMode) backend.action("Place", {code, importMissing: status !== "imported"})
            else backend.action("Import", {ids: [code]})
        }
    }

    component SortHeader: ToolButton {
        required property string field
        required property string caption
        height: 35
        leftPadding: 8
        rightPadding: 0
        text: caption + (sortKey === field ? (descending ? " ↓" : " ↑") : "")
        contentItem: Label {
            text: parent.text
            elide: Text.ElideRight
            font.pixelSize: win.bodySize - 1
            font.weight: Font.Medium
            verticalAlignment: Text.AlignVCenter
            color: parent.hovered ? palette.text : secondary
        }
        onClicked: {
            descending = sortKey === field ? !descending : field === "Stock"
            sortKey = field
            win.search()
        }
    }

    component PartCell: Label {
        required property int rowIndex
        property string copyValue: text
        property string linkUrl: ""
        font.underline: !!linkUrl && cellMouse.containsMouse
        textFormat: Text.PlainText
        elide: Text.ElideRight
        ToolTip.visible: cellMouse.containsMouse && (truncated || !!linkUrl)
        ToolTip.text: linkUrl || copyValue
        ToolTip.delay: 450
        MouseArea {
            id: cellMouse
            cursorShape: parent.linkUrl ? Qt.PointingHandCursor : Qt.ArrowCursor
            anchors.fill: parent
            hoverEnabled: true
            acceptedButtons: Qt.LeftButton | Qt.RightButton
            onClicked: function(event) {
                results.forceActiveFocus()
                if (event.button === Qt.RightButton) {
                    cellMenu.value = parent.copyValue
                    cellMenu.popup()
                } else if (parent.linkUrl && !event.modifiers) {
                    backend.openUrl(parent.linkUrl)
                } else win.select(parent.rowIndex, event.modifiers)
            }
            onDoubleClicked: if (!parent.linkUrl) win.openDetails()
        }
    }
    component CopyCell: Row {
        id: line
        required property string value
        required property string field
        required property int rowIndex
        property color foreground: palette.text
        spacing: 3
        height: 20 + win.extra * 1.5
        PartCell {
            objectName: "value-" + line.field
            linkUrl: line.field === "LCSC" && backend.online && line.value ? win.lcscUrl(line.value) : ""
            rowIndex: line.rowIndex
            width: Math.min(implicitWidth, line.width - copyButton.width - line.spacing)
            height: line.height
            verticalAlignment: Text.AlignVCenter
            text: line.value || "—"
            font.weight: Font.DemiBold
            color: linkUrl ? palette.link : line.foreground
        }
        CopyButton { id: copyButton; field: line.field; value: line.value }
    }
    component CopyButton: ToolButton {
        required property string field
        required property string value
        onValueChanged: feedback.stop()
        objectName: "copy-" + field
        visible: !!value
        width: 22; height: 20; padding: 2
        text: "Copy " + field
        display: AbstractButton.IconOnly
        icon.source: feedback.running ? "../../icons/mdi-check.png" : "icons/copy.svg"
        icon.width: 14; icon.height: 14
        icon.color: feedback.running ? win.positive : hovered ? palette.link : win.secondary
        ToolTip.visible: hovered
        ToolTip.text: feedback.running ? "Copied" : text
        HoverHandler { cursorShape: Qt.PointingHandCursor }
        onClicked: {
            backend.copy(value)
            feedback.restart()
        }
        Timer { id: feedback; interval: 1200 }
    }
    component ActionButton: UiButton {
        property string caption
        property string glyph
        flat: true
        text: caption
        display: win.general.hide_button_labels || win.width < 1130 + win.extra * 54 ? AbstractButton.IconOnly : AbstractButton.TextBesideIcon
        icon.source: "icons/" + glyph + ".svg"
        icon.width: 20; icon.height: 20
        icon.color: hovered || active ? palette.link : win.ink
        ToolTip.visible: hovered
        ToolTip.text: caption
    }
    component Filter: UiField {
        Layout.fillWidth: true
        selectByMouse: true
        onTextEdited: win.schedule()
        onAccepted: win.search()
    }
    component Toggle: UiCheck {
        onClicked: { win.saveFilters(); win.schedule() }
    }
    ColumnLayout {
        anchors.fill: parent; spacing: 0
        RowLayout {
            Layout.fillWidth: true
            Layout.leftMargin: 18; Layout.rightMargin: 12
            Layout.preferredHeight: 52
            spacing: 6
            Image { source: "../../qt-plugin/chip_48.png"; Layout.preferredWidth: 25; Layout.preferredHeight: 25 }
            Label { text: "JLCPCB Importer"; font.pixelSize: win.bodySize + 2; font.weight: Font.DemiBold }
            Rectangle {
                Layout.leftMargin: 8; Layout.rightMargin: 8
                implicitWidth: 1; implicitHeight: 30; color: palette.mid
            }
            ColumnLayout {
                Layout.fillWidth: true
                Layout.minimumWidth: 0
                spacing: 2
                Label {
                    objectName: "libraryDestination"
                    Layout.fillWidth: true
                    text: "Library: " + backend.libraryName
                    textFormat: Text.PlainText
                    font.weight: Font.DemiBold
                    elide: Text.ElideMiddle
                }
                Label {
                    readonly property string scope: ({project: "Project", shared: "Shared", system: "System"})[general.library_scope] || general.library_scope
                    Layout.fillWidth: true
                    text: "Scope: " + scope + "   ·   Format: " + (general.lib_format === "kicad" ? "KiCad" : "EasyEDA Pro")
                    color: win.secondary
                    font.pixelSize: win.bodySize - 2
                    elide: Text.ElideRight
                }
                ToolTip {
                    objectName: "libraryPathTip"
                    visible: scopeHover.hovered
                    text: backend.libraryPath
                    delay: 250
                    timeout: -1
                }
                HoverHandler { id: scopeHover }
            }
            Label { visible: !backend.online; text: "Offline"; color: secondary; rightPadding: 8 }
            ActionButton { caption:"Update database"; glyph:"database-download"; enabled:idle && backend.online
                onClicked: downloadDialog.open() }
            ActionButton { caption:"Tools"; glyph:"tools"; enabled:idle; onClicked:tools.open()
                Menu {
                    id: tools; y: parent.height
                    MenuItem { text:"Load BOM…"; onTriggered:bom.open() }
                    MenuItem { text:"Re-import all…"; enabled:backend.online; onTriggered:reimport.open() }
                    MenuItem { text:"Library manager…"; onTriggered:libraries.launch(-1) }
                    MenuItem { text:"Clean library…"; onTriggered:backend.action("Scan",{}) }
                }
            }
            ActionButton { caption:"Settings"; glyph:"settings"; enabled:idle; onClicked:settings.edit() }
            ActionButton { objectName:"logButton"; active:showLog; caption:"Log"; glyph:"terminal"; onClicked:showLog = !showLog }
            ActionButton { caption:"Help"; glyph:"help"; onClicked: help.open() }
            Rectangle { Layout.preferredWidth: 1; Layout.preferredHeight: 18; color: palette.mid }
            UiButton {
                objectName: "inspectorButton"
                flat: true
                active: win.inspectorOpen
                visible: !!current
                text: "Component panel"
                icon.source: "icons/sidebar.svg"
                display: AbstractButton.IconOnly
                ToolTip.visible: hovered
                ToolTip.text: win.inspectorOpen ? "Hide component panel" : "Show component panel"
                onClicked: win.inspectorOpen = !win.inspectorOpen
            }
            UiButton {
                objectName: "appearanceButton"
                readonly property var modes: [
                    {key: "light", label: "Light", icon: "sun"},
                    {key: "dark", label: "Dark", icon: "moon"},
                    {key: "system", label: "Auto", icon: "appearance"}
                ]
                readonly property int modeIndex: modes.findIndex(mode => mode.key === win.appearance)
                readonly property var currentMode: modes[modeIndex] || modes[2]
                readonly property var nextMode: modes[(modeIndex + 1) % modes.length]
                flat: true
                enabled: idle
                icon.source: "icons/" + currentMode.icon + ".svg"
                display: AbstractButton.IconOnly
                text: "Theme · " + currentMode.label
                ToolTip.visible: hovered
                ToolTip.text: text + "  →  " + nextMode.label
                Accessible.name: text + ". Switch to " + nextMode.label
                onClicked: backend.save({qt6_theme: nextMode.key})
            }
        }
        Rectangle { Layout.fillWidth:true; implicitHeight: 1; color: palette.mid }
        RowLayout {
            Layout.margins: 14
            spacing: 8
            UiButton {
                objectName: "toggleCategories"
                text: "Categories"
                icon.source: "icons/categories.svg"
                active: win.panelOpen
                onClicked: win.panelOpen = !win.panelOpen
            }
            Filter {
                id: keyword; objectName:"keyword"; focus:true
                placeholderText: "Search components by keyword, part number or LCSC ID"
                leftPadding: 35; rightPadding: 84; implicitHeight: 36
                Keys.onDownPressed: if (historyButton.enabled) historyPopup.open()
                UiButton {
                    flat: true; display: AbstractButton.IconOnly
                    icon.source: "../../icons/mdi-magnify.png"
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.left: parent.left; anchors.leftMargin: 2
                    text: "Search"; onClicked: win.search()
                }
                Label {
                    anchors.verticalCenter: parent.verticalCenter
                    anchors.right: historyButton.left; anchors.rightMargin: 8
                    font.pixelSize: win.bodySize - 1; color: secondary
                    visible: !keyword.length
                    text: Qt.platform.os === "osx" ? "⌘ K" : "Ctrl K"
                }
                UiButton { anchors.right:historyButton.left; anchors.verticalCenter:parent.verticalCenter
                    flat:true; text:"×"; visible:keyword.length>0; onClicked:{keyword.clear();win.search()} }
                UiButton {
                    id: historyButton
                    objectName: "historyButton"
                    anchors.right: parent.right; anchors.rightMargin: 2
                    anchors.verticalCenter: parent.verticalCenter
                    flat: true
                    icon.source: "../../icons/mdi-chevron-down.png"
                    display: AbstractButton.IconOnly
                    text: "Recent searches"
                    enabled: win.recentSearches.length > 0
                    ToolTip.visible: hovered && !historyPopup.visible
                    ToolTip.text: text
                    onClicked: historyPopup.visible ? historyPopup.close() : historyPopup.open()
                    Popup {
                        id: historyPopup
                        objectName: "historyPopup"
                        x: -historyButton.x
                        y: keyword.height - historyButton.y + 4
                        width: keyword.width
                        padding: 6
                        focus: true
                        closePolicy: Popup.CloseOnEscape | Popup.CloseOnPressOutsideParent
                        onOpened: { historyList.currentIndex = 0; historyList.forceActiveFocus() }
                        background: Rectangle { radius: 7; color: palette.base; border.color: palette.mid }
                        contentItem: ColumnLayout {
                            spacing: 4
                            RowLayout {
                                Label { text: "Recent searches"; color: win.secondary; leftPadding: 10; Layout.fillWidth: true }
                                UiButton {
                                    objectName: "clearHistory"
                                    flat: true; text: "Clear history"; enabled: win.idle
                                    onClicked: { historyPopup.close(); backend.clearHistory() }
                                }
                            }
                            ListView {
                                id: historyList
                                Layout.fillWidth: true
                                Layout.preferredHeight: count * 32
                                model: win.recentSearches
                                clip: true
                                Keys.onReturnPressed: if (currentItem) win.recallSearch(currentItem.modelData)
                                Keys.onEnterPressed: if (currentItem) win.recallSearch(currentItem.modelData)
                                delegate: ItemDelegate {
                                    required property string modelData
                                    required property int index
                                    width: historyList.width; height: 32
                                    hoverEnabled: true
                                    onHoveredChanged: if (hovered) historyList.currentIndex = index
                                    background: Rectangle {
                                        radius: 4
                                        color: parent.ListView.isCurrentItem ? palette.alternateBase : "transparent"
                                    }
                                    contentItem: Label {
                                        text: parent.modelData; textFormat: Text.PlainText
                                        elide: Text.ElideRight; verticalAlignment: Text.AlignVCenter
                                    }
                                    onClicked: win.recallSearch(modelData)
                                }
                            }
                        }
                    }
                }
            }
            Repeater {
                model:["Ω","µ"]
                UiButton { required property string modelData; text:modelData; Layout.preferredWidth:36
                    onClicked:{ keyword.insert(keyword.cursorPosition,text);keyword.forceActiveFocus();win.schedule() } }
            }
            UiButton { text:"Search"; onClicked:win.search() }
            UiButton { text:"Filters"; icon.source:"icons/filters.svg"; active:advanced; onClicked:{ advanced=!advanced;saveFilters() } }
            ActionButton { caption:"Load BOM"; glyph:"bom"; enabled:idle; onClicked:bom.open() }
        }
        RowLayout {
            visible:advanced; Layout.leftMargin:14; Layout.rightMargin:14; Layout.bottomMargin:10
            Filter { id:partNo; placeholderText:"MFR part number" }
            Filter { id:brand; placeholderText:"Manufacturer" }
            Filter { id:pkg; placeholderText:"Package" }
            Filter { id:joints; placeholderText:"Solder joints" }
        }
        RowLayout {
            visible:advanced; Layout.leftMargin:14; Layout.rightMargin:14; Layout.bottomMargin:10
            Toggle { id:basic; text:"Basic"; checked:prefs.basic ?? true }
            Toggle { id:extended; text:"Extended"; checked:prefs.extended ?? true }
            Toggle { id:stock; text:"In stock"; checked:prefs.stock || false }
        }
        RowLayout {
            visible: !!categoryPanel.category
            Layout.fillWidth: true
            Layout.leftMargin: 14; Layout.rightMargin: 14; Layout.bottomMargin: 9
            spacing: 6
            UiButton {
                objectName: "clearCategory"
                active: true
                text: categoryPanel.title + "   ×"
                Layout.maximumWidth: win.width * 0.30
                onClicked: categoryPanel.choose("", "")
                ToolTip.visible: hovered
                ToolTip.text: "Clear category and attributes"
            }
            ListView {
                id: chips
                Layout.fillWidth: true
                Layout.preferredHeight: 34
                orientation: ListView.Horizontal
                spacing: 6
                clip: true
                model: categoryPanel.chips
                ScrollBar.horizontal: ScrollBar {}
                delegate: UiButton {
                    required property var modelData
                    objectName: "remove-" + modelData.key
                    text: modelData.title + "   ×"
                    width: Math.min(240, implicitWidth)
                    ToolTip.visible: hovered
                    ToolTip.text: modelData.title
                    onClicked: categoryPanel.apply(modelData.key, [], "", "")
                }
            }
            UiButton {
                visible: categoryPanel.chips.length > 0
                text: "Clear filters"
                flat: true
                onClicked: categoryPanel.clearAttributes()
            }
        }
        SplitView {
            id: workspace
            readonly property int minimumTableHeight: 220
            readonly property int dividerHeight: 9
            orientation: Qt.Vertical
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.minimumHeight: 0
            handle: Rectangle {
                objectName: "logDivider"
                implicitHeight: workspace.dividerHeight
                color: SplitHandle.pressed || SplitHandle.hovered ? palette.midlight : palette.window
                Rectangle {
                    anchors.centerIn: parent
                    width: 42; height: 3; radius: 1.5
                    color: parent.SplitHandle.pressed || parent.SplitHandle.hovered ? palette.highlight : palette.dark
                }
            }
            RowLayout {
                SplitView.fillHeight: true
                SplitView.minimumHeight: workspace.minimumTableHeight
                spacing: 0
                CategoryPanel {
                    id: categoryPanel
                    objectName: "categoryPanel"
                    textSize: win.bodySize + 2
                    categoryLabelSize: win.categoryLabelSize
                    visible: win.panelOpen
                    maximumPanelWidth: Math.min(Math.floor(win.width * 0.5),
                        win.width - (inspector.visible ? inspector.width + 1 : 0) - 440)
                    Layout.preferredWidth: boundedWidth(preferredPanelWidth || (win.width < 1150 ? 224 : 260) + win.extra * 12)
                    Layout.fillHeight: true
                    bridge: win.backend
                    categories: win.catalog.categories
                    categoryCounts: win.catalog.categoryCounts || ({})
                    onChanged: {
                        if (win.initialized) win.search()
                    }
                    onCategoryChanged: { win.rows = []; results.contentX = 0 }
                    onSubcategoryChanged: { win.rows = []; results.contentX = 0 }
                }
                Rectangle {
                    Layout.fillHeight:true; Layout.fillWidth:true; color:palette.base; clip:true
                    Rectangle {
                        id:header; width:parent.width; height:35; color:palette.window
                        Rectangle { anchors.top:parent.top; width:parent.width; height:1; color:palette.mid }
                        Rectangle { anchors.bottom:parent.bottom; width:parent.width; height:1; color:palette.mid }
                        Row {
                            x:-results.contentX
                            UiCheck { width:40; height:35; checked:rows.length>0 && selection.length===rows.length
                                onClicked: selection=checked ? rows.map(r=>r.code) : [] }
                            Item {
                                objectName: "photoHeader"
                                width: photoColumnWidth; height: 35
                                Label {
                                    anchors.fill: parent
                                    visible: !batchImport.visible
                                    objectName: "photoCaption"
                                    text: selection.length ? selection.length + " selected" : "Photo"
                                    fontSizeMode: Text.HorizontalFit
                                    minimumPixelSize: 9
                                    leftPadding: 8
                                    verticalAlignment: Text.AlignVCenter
                                    color: secondary
                                    font.pixelSize: win.bodySize - 1; font.weight: Font.Medium
                                }
                                UiButton {
                                    id: batchImport
                                    objectName: "importButton"
                                    primary: true
                                    anchors.centerIn: parent
                                    width: parent.width - 2
                                    height: 25
                                    leftPadding: 2
                                    font.pixelSize: win.bodySize - 2
                                    visible: backend.online && selection.length > 0
                                    enabled: visible && win.idle
                                    text: "Import (" + selection.length + ")"
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Import selected parts"
                                    onClicked: backend.action("Import", {ids: selection})
                                }
                            }
                            Row {
                                width: identityWidth - photoColumnWidth
                                height: 35
                                SortHeader {
                                    objectName: "mpnHeader"
                                    field: "MFR.Part"; caption: "MPN"
                                    width: contentItem.implicitWidth + 13
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Sort by manufacturer part number (first line)"
                                }
                                Label {
                                    text: "/"; height: parent.height
                                    verticalAlignment: Text.AlignVCenter
                                    color: secondary
                                }
                                SortHeader {
                                    objectName: "lcscHeader"
                                    field: "LCSC Part"; caption: "LCSC ID"
                                    leftPadding: 5
                                    width: contentItem.implicitWidth + 10
                                    ToolTip.visible: hovered
                                    ToolTip.text: "Sort by LCSC code (second line)"
                                }
                            }
                            Repeater {
                                model: win.columns
                                SortHeader {
                                    required property var modelData
                                    width: win.columnWidth(modelData)
                                    enabled: modelData.field !== -1
                                    clip: true
                                    field: modelData.key
                                    objectName: "sort-" + field
                                    caption: modelData.label
                                    ToolTip.visible: hovered && contentItem.truncated
                                    ToolTip.text: caption
                                }
                            }
                        }
                    }
                    ListView {
                        id:results; objectName:"results"
                        onContentXChanged: preview.reset()
                        onContentYChanged: preview.reset()
                        anchors { top:header.bottom; bottom:parent.bottom;left:parent.left;right:parent.right }
                        clip:true; model:rows; contentWidth:Math.max(width,totalWidth)
                        boundsBehavior:Flickable.StopAtBounds; flickableDirection:Flickable.AutoFlickDirection
                        ScrollBar.vertical:ScrollBar {}
                        ScrollBar.horizontal:ScrollBar {}
                        Keys.onDownPressed: if (currentIndex+1<count) win.select(currentIndex+1,0)
                        Keys.onUpPressed: if (currentIndex>0) win.select(currentIndex-1,0)
                        Keys.onSpacePressed: if(currentIndex>=0) win.select(currentIndex,Qt.ControlModifier)
                        Keys.onReturnPressed:win.openDetails()
                        delegate: Rectangle {
                            id:row
                            required property var modelData
                            required property int index
                            width:results.contentWidth; height:win.rowHeight
                            readonly property bool chosen: selection.includes(modelData.code)
                            color: chosen ? palette.alternateBase : hover.hovered || ListView.isCurrentItem ? palette.midlight : palette.base
                            HoverHandler { id: hover }
                            Rectangle { anchors.bottom:parent.bottom; width:parent.width; height:1; color:win.rule }
                            Rectangle { width:2; height:parent.height; color:palette.highlight; visible:row.ListView.isCurrentItem }
                            property bool waitingForPhoto: false
                            readonly property var offer: win.quotes[modelData.code]
                            readonly property bool inView: y + height > results.contentY && y < results.contentY + results.height
                            Timer {
                                interval: 220
                                running: row.inView && !results.moving && !row.ListView.isCurrentItem
                                onTriggered: backend.refreshQuote(row.modelData.code, false)
                            }
                            Component.onCompleted: waitingForPhoto = !thumbnail.entry && backend.thumbnail(modelData.code)
                            Connections {
                                target: backend
                                enabled: row.waitingForPhoto
                                function onPicture(code) {
                                    if (code === row.modelData.code) row.waitingForPhoto = false
                                }
                            }
                            Row {
                                anchors.verticalCenter:parent.verticalCenter
                                UiCheck {
                                    width: 40; height: 40
                                    checked: row.chosen
                                    onClicked: win.select(row.index, Qt.ControlModifier)
                                }
                                Item {
                                    width: identityWidth
                                    height: row.height
                                    MouseArea {
                                        anchors.fill: parent
                                        onClicked: function(event) {
                                            results.forceActiveFocus()
                                            win.select(row.index, event.modifiers)
                                        }
                                        onDoubleClicked: win.openDetails()
                                    }
                                    Rectangle {
                                        objectName: "placeholder-" + row.modelData.code
                                        anchors.fill: thumbnail
                                        visible: !thumbnail.loading && thumbnail.status !== Image.Ready
                                        radius: 6
                                        color: Qt.alpha(win.secondary, 0.08)
                                        border.color: Qt.alpha(win.secondary, 0.16)
                                        Image {
                                            anchors.centerIn: parent
                                            source: "icons/photo.svg"
                                            sourceSize: Qt.size(26, 26)
                                            opacity: 0.8
                                        }
                                    }
                                    BusyIndicator {
                                        objectName: "photoLoader-" + row.modelData.code
                                        anchors.centerIn: thumbnail
                                        width: 24; height: 24
                                        running: thumbnail.loading
                                        visible: running
                                        palette.dark: win.palette.link
                                    }
                                    Image {
                                        id: thumbnail
                                        objectName: "thumbnail-" + row.modelData.code
                                        readonly property var entry: images[row.modelData.code]
                                        readonly property bool loading: row.waitingForPhoto || status === Image.Loading
                                        visible: status === Image.Ready
                                        x: 8; y: 3
                                        width: photoSize; height: photoSize
                                        source: entry?.url || ""
                                        fillMode: Image.PreserveAspectFit
                                        asynchronous: true
                                        function updatePreview() {
                                            if (pointer.hovered && status === Image.Ready)
                                                preview.enter(thumbnail, row.modelData.code, entry.photos)
                                            else
                                                preview.leave(thumbnail)
                                        }
                                        onStatusChanged: updatePreview()
                                        HoverHandler {
                                            id: pointer
                                            onHoveredChanged: thumbnail.updatePreview()
                                        }
                                    }
                                    Column {
                                        x: photoColumnWidth + 8
                                        y: 10
                                        width: parent.width - x - 6
                                        spacing: 1
                                        CopyCell {
                                            objectName: "mpnValue"
                                            field: "MPN"
                                            rowIndex: row.index
                                            width: parent.width
                                            value: row.modelData.cells[1]
                                            foreground: palette.link
                                        }
                                        CopyCell {
                                            field: "LCSC"
                                            rowIndex: row.index
                                            width: parent.width
                                            value: row.modelData.code
                                        }
                                        Row {
                                            spacing: 8
                                            ToolButton {
                                                visible: !!row.modelData.pdf
                                                enabled: backend.online
                                                height: 21 + win.extra; width: 50 + win.extra * 2; padding: 0
                                                text: "PDF"
                                                font.pixelSize: win.bodySize - 2
                                                icon.source: "icons/pdf.svg"
                                                icon.width: 15; icon.height: 15
                                                icon.color: "transparent"
                                                ToolTip.visible: hovered
                                                ToolTip.text: "Open datasheet"
                                                onClicked: backend.openUrl(row.modelData.pdf)
                                            }
                                            RowImport { code: row.modelData.code }
                                            Label {
                                                visible: /^(yes|true|compliant|rohs compliant|1)$/i.test(
                                                     String(row.modelData.details.RoHS ?? "").trim())
                                                height: 21 + win.extra
                                                verticalAlignment: Text.AlignVCenter
                                                font.pixelSize: win.bodySize - 2
                                                color: positive
                                                text: "RoHS"
                                            }
                                        }
                                    }
                                }
                                Repeater {
                                    model: win.columns
                                    PartCell {
                                        required property var modelData
                                        readonly property int field: modelData.field
                                        readonly property string value: field === -1 ? String(row.modelData.params?.[modelData.key] ?? "—")
                                            : row.offer && field === 5 ? row.offer.stock
                                            : row.offer && field === 8 ? row.offer.price : row.modelData.cells[field]
                                        readonly property bool knownStock: field === 5 && /^\d+$/.test(value)
                                        readonly property string lastKnown: row.offer ? "" : row.modelData.details["Last known"] || ""
                                        rowIndex: row.index
                                        width: win.columnWidth(modelData)
                                        height: row.height
                                        topPadding: 10; leftPadding: 8; rightPadding: 6
                                        wrapMode: Text.Wrap
                                        maximumLineCount: 3
                                        copyValue: value
                                        text: knownStock ? Number(value).toLocaleString(Qt.locale("en_US"), "f", 0)
                                                         : value || "—"
                                        color: (lastKnown && (field === 5 || field === 8)) ? secondary
                                             : field === 6 ? palette.link : field === 7 ? secondary : palette.text
                                        font.weight: field === 5 ? Font.DemiBold : Font.Normal
                                        font.pixelSize: win.bodySize - (field === 8 ? 1 : 0)
                                        Label {
                                            objectName: parent.knownStock ? "stockStatus-" + row.modelData.code : ""
                                            visible: parent.knownStock
                                            x: 8; y: 31 + win.extra * 1.5
                                            font.pixelSize: win.bodySize - 1
                                            font.weight: Font.Normal
                                            color: !parent.lastKnown && Number(parent.value) > 0 ? positive : secondary
                                            text: parent.lastKnown ? "Last known\n" + parent.lastKnown
                                                  : Number(parent.value) > 0 ? "In stock" : "Out of stock"
                                        }
                                    }
                                }
                            }
                        }
                        Menu { id:cellMenu;objectName:"cellMenu";property string value;MenuItem {text:"Copy cell";onTriggered:backend.copy(cellMenu.value)} }
                    }
                    Column {
                        visible: !rows.length; anchors.centerIn:parent; spacing:12
                        Image { source:"../../qt-plugin/chip_48.png"; width:44; height:44; anchors.horizontalCenter:parent.horizontalCenter }
                        Label { anchors.horizontalCenter:parent.horizontalCenter; text: categoryPanel.indexed >= 0 ? "Indexing attributes…" : backend.busy === "Search" ? "Searching…" :
                            keyword.length || categoryPanel.category ? "No matching parts" : "Find a component";font.pixelSize: win.bodySize + 6;font.weight:Font.DemiBold }
                        Label { anchors.horizontalCenter:parent.horizontalCenter; text: categoryPanel.indexed >= 0 ? categoryPanel.indexed.toLocaleString(Qt.locale("en_US"),"f",0) + " parts · cached for next time" :
                            keyword.length || categoryPanel.category ? "Adjust your search or filters" : "Choose a category or enter a part number.";color:secondary }
                        UiButton { visible:!keyword.length && !categoryPanel.category;anchors.horizontalCenter:parent.horizontalCenter;text:"Try C1002";onClicked:{keyword.text="C1002";win.search()} }
                    }
                }
                Rectangle { visible:!!current && inspectorOpen; Layout.fillHeight:true; implicitWidth:1; color:palette.mid }
                Rectangle {
                    id: inspector
                    visible: !!current && inspectorOpen
                    Layout.preferredWidth:win.width<1150?268:302
                    Layout.fillHeight:true; color:palette.window
                    Rectangle { width:parent.width; height:1; color:palette.mid }
                    ColumnLayout {
                        anchors.fill:parent; anchors.margins:16; spacing:10
                        Label { text:"COMPONENT"; color:secondary; font.letterSpacing:1; font.pixelSize: win.bodySize - 2; font.weight:Font.DemiBold }
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            Label {
                                Layout.minimumWidth: 0
                                elide: Text.ElideRight
                                text: current ? current.cells[1] || current.code : ""
                                font.pixelSize: win.bodySize + 5; font.weight: Font.DemiBold
                            }
                            CopyButton {
                                objectName: "inspectorCopyMPN"
                                field: "MPN"; value: current?.cells[1] || ""
                            }
                            Item { Layout.fillWidth: true }
                        }
                        RowLayout {
                            spacing: 3
                            Label { text:current?current.code:""; color:palette.link; font.weight:Font.Medium }
                            CopyButton {
                                objectName: "inspectorCopyLCSC"
                                field: "LCSC"; value: current?.code || ""
                            }
                            Label { text:current?current.cells[6]:""; color:secondary; Layout.fillWidth:true; elide:Text.ElideRight }
                        }
                        ColumnLayout {
                            id: inspectorGallery
                            readonly property string code: current?.code || ""
                            readonly property var entry: win.images[code]
                            readonly property var urls: entry?.photos?.length ? entry.photos : entry?.url ? [entry.url] : []
                            visible: urls.length > 0 && parent.height >= 340
                            Layout.fillWidth: true
                            spacing: 6
                            onCodeChanged: {
                                inspectorStrip.photoIndex = 0
                                if (preview.anchorItem === inspectorPhoto) preview.reset()
                            }
                            Image {
                                id: inspectorPhoto
                                objectName: "inspectorPhoto"
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                Layout.preferredHeight: Math.min(160, Math.max(86, inspectorGallery.parent.height - 310))
                                fillMode: Image.PreserveAspectFit
                                asynchronous: true
                                source: !visible ? "" : inspectorStrip.photoIndex === 0
                                        ? inspectorGallery.entry?.url || inspectorGallery.urls[0] || ""
                                        : inspectorGallery.urls[inspectorStrip.photoIndex] || ""
                                function updatePreview() {
                                    if (visible && photoHover.hovered && status === Image.Ready)
                                        preview.enter(inspectorPhoto, inspectorGallery.code, inspectorGallery.urls, inspectorStrip.photoIndex)
                                    else
                                        preview.leave(inspectorPhoto)
                                }
                                onStatusChanged: if (photoHover.hovered) updatePreview()
                                onVisibleChanged: if (!visible && preview.anchorItem === inspectorPhoto) preview.reset()
                                HoverHandler {
                                    id: photoHover
                                    onHoveredChanged: inspectorPhoto.updatePreview()
                                }
                            }
                            PhotoStrip {
                                id: inspectorStrip
                                prefix: "inspector-"
                                tile: 44
                                photos: inspectorGallery.urls
                            }
                        }
                        Label {
                            objectName: "inspectorPrice"
                            text: current ? (win.quotes[current.code]?.price || current.cells[8]) : ""
                            font.weight: Font.DemiBold
                            color: positive
                        }
                        Rectangle { Layout.fillWidth:true; implicitHeight:1; color:palette.mid }
                        Fields { Layout.fillHeight:true;Layout.fillWidth:true; values:win.currentDetails; bridge:backend }
                        RowLayout {
                            enabled:!!current
                            UiButton {
                                objectName: "pdfButton"
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: "PDF"
                                icon.source: "icons/pdf.svg"
                                icon.color: "transparent"
                                enabled: backend.online && !!pdf
                                onClicked: backend.openUrl(pdf)
                            }
                            UiButton {
                                objectName: "lcscButton"
                                Layout.fillWidth: true
                                Layout.preferredWidth: 1
                                text: "LCSC"
                                icon.source: "icons/lcsc.svg"
                                icon.color: "transparent"
                                icon.width: 20; icon.height: 20
                                enabled: backend.online
                                onClicked: backend.openUrl(win.lcscUrl(current.code))
                            }
                        }
                    }
                }
            }
            Item {
                objectName: "logPanel"
                visible: win.showLog
                SplitView.preferredHeight: 124
                SplitView.minimumHeight: 68
                SplitView.maximumHeight: workspace.height - workspace.minimumTableHeight - workspace.dividerHeight
                RowLayout {
                    anchors.fill: parent
                    anchors.margins: 8
                    ScrollView {
                        Layout.fillWidth: true
                        Layout.fillHeight: true
                        Layout.minimumHeight: 0
                        clip: true
                        TextArea {
                            id: logArea
                            objectName: "logText"
                            readOnly: true
                            selectByMouse: true
                            textFormat: TextEdit.PlainText
                            wrapMode: TextEdit.Wrap
                            font.family: "monospace"
                        }
                    }
                    Column {
                        Layout.alignment: Qt.AlignTop
                        spacing: 2
                        ActionButton {
                            objectName: "closeLog"
                            caption: "Close log"; glyph: "close"
                            display: AbstractButton.IconOnly
                            height: 25
                            onClicked: win.showLog = false
                        }
                        ActionButton {
                            objectName: "clearLog"
                            caption: "Clear log"; glyph: "trash"
                            display: AbstractButton.IconOnly
                            height: 25
                            enabled: logArea.length > 0
                            onClicked: logArea.clear()
                        }
                    }
                }
            }
        }
        ProgressBar {
            id: progress
            objectName: "jobProgress"
            Layout.fillWidth: true
            Layout.minimumHeight: 4
            Layout.maximumHeight: 4
            Layout.preferredHeight: 4
            padding: 0
            from: 0; to: 100
            indeterminate: !win.idle && value === 0
            background: Rectangle { color: palette.mid }
            contentItem: Item {
                clip: true
                visible: !win.idle
                Rectangle {
                    id: fill
                    height: parent.height
                    width: parent.width * (progress.indeterminate ? 0.2 : progress.position)
                    color: progress.palette.highlight
                    NumberAnimation on x {
                        running: progress.indeterminate
                        from: -fill.width
                        to: progress.availableWidth
                        duration: 1400
                        loops: Animation.Infinite
                        onRunningChanged: if (!running) fill.x = 0
                    }
                }
            }
        }
        RowLayout {
            objectName: "statusBar"
            Layout.leftMargin:12; Layout.rightMargin:12; Layout.preferredHeight:26; spacing:6
            Rectangle { implicitWidth:6; implicitHeight:6; radius:3; color:catalog.missing || catalog.label==="Catalog unavailable" || !initialized ? palette.dark : positive }
            Label { text:catalog.label; color:secondary; font.pixelSize: win.bodySize - 2 }
            Label {
                Layout.fillWidth: true
                font.pixelSize: win.bodySize - 2
                elide: Text.ElideRight
                maximumLineCount: 1
                textFormat: Text.PlainText
                text: idle ? status.replace(/\s*\n\s*/g, " · ") :
                      placementStage ? placementStage + (placementSeconds ? " · " + placementSeconds + " s" : "") :
                      backend.busy + "…" + (progress.value > 0 ? " " + Math.round(progress.value) + "%" : "")
                leftPadding: 12
                ToolTip.visible: statusHover.hovered && truncated
                ToolTip.text: text
                HoverHandler { id: statusHover }
            }
        }
    }
    Files.FileDialog {
        id:bom;title:"Load bill of materials";nameFilters:["BOM files (*.csv *.xlsx *.tsv *.txt)","All files (*)"]
        onAccepted:backend.action("BOM",{path:backend.localPath(selectedFile)})
    }
    Files.FileDialog {
        id:savePdf;title:"Save datasheet";fileMode:Files.FileDialog.SaveFile;defaultSuffix:"pdf"
        onAccepted:backend.action("Save PDF",{url:pdf,path:backend.localPath(selectedFile)})
    }
    UiDialog {
        id:detailDialog;modal:true;anchors.centerIn:parent;width:670;height:Math.min(win.height-60,720)
        title:current?current.code+"  ·  "+current.cells[1]:"";standardButtons:Dialog.Close
        contentItem:ColumnLayout {
            Image { visible:!!source.toString(); asynchronous:true; source:current ? images[current.code]?.url || live.image || "" : "";Layout.fillWidth:true;Layout.preferredHeight:160;fillMode:Image.PreserveAspectFit }
            Fields {Layout.fillHeight:true;Layout.fillWidth:true;values:Object.assign({},win.currentDetails,live.data||{});bridge:backend}
            RowLayout {
                UiButton {text:"Open datasheet";enabled:!!pdf && backend.online;onClicked:backend.openUrl(pdf)}
                UiButton {text:"Save PDF…";enabled:!!pdf && backend.online && idle;onClicked:savePdf.open()}
                UiButton {text:"Open LCSC";enabled:backend.online;onClicked:backend.openUrl(win.lcscUrl(current.code))}
            }
        }
    }
    CleanupDialog {
        id: cleanup
        bridge: backend
        onAccepted: backend.action("Clean", {selected: cleanup.selected})
    }
    UiDialog {
        id: downloadDialog
        objectName: "downloadDialog"
        anchors.centerIn: parent
        modal: true
        width: 420
        title: catalog.missing ? "Download parts database" : "Update parts database"
        contentItem: Label {
            wrapMode: Text.WordWrap
            text: (catalog.missing ? "The local parts database is missing." :
                  "The download will replace your local parts database.") +
                  " You may need several GB of free disk space."
        }
        footer: UiDialogButtons {
            UiButton { objectName: "cancelDownload"; text: "Cancel"; onClicked: downloadDialog.reject() }
            UiButton {
                objectName: "confirmDownload"
                text: "Download"
                primary: true
                enabled: win.idle && backend.online
                onClicked: downloadDialog.accept()
            }
        }
        onAccepted: backend.action("Download", {})
    }
    UiDialog {
        id:confirm;modal:true;anchors.centerIn:parent; title:confirmation; width:540;height:310
        standardButtons:Dialog.Yes|Dialog.No
        contentItem:ScrollView { TextArea { id:promptLabel;readOnly:true;wrapMode:TextEdit.Wrap;textFormat:TextEdit.PlainText } }
        onAccepted:confirmation==="Re-import"?backend.action("Import",{ids:reimport.ids}):backend.action(confirmation,{})
    }
    UiDialog {
        id:reimport;property var ids:[];modal:true;anchors.centerIn:parent;title:"Collect previously imported parts"
        standardButtons:Dialog.Ok|Dialog.Cancel
        contentItem:UiCheck {id:schematic;text:"Include LCSC fields from project schematics"}
        onAccepted:backend.action("Re-import",{schematic:schematic.checked})
    }
    HelpDialog { id: help; objectName: "helpDialog"; bridge: backend }
    Preferences {
        id: settings
        objectName: "settings"
        bridge: backend
        categoryLabelSize: win.categoryLabelSize
        onPick: function(mode) { libraries.launch(mode) }
    }
    Libraries { id:libraries;objectName:"libraries"; bridge:backend; onPicked:function(refs){settings.insertRefs(refs)} }
}
