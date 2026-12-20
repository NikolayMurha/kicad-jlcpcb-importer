import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files

UiDialog {
    id:panel
    required property var bridge
    required property int categoryLabelSize
    readonly property bool showMatching: bridge?.matchingAvailable ?? false
    readonly property var cache: visible ? bridge.cacheInfo : ({})
    property var draft: ({})
    property string originalGeneral
    property int textSizeLevel: 0
    readonly property var sizes: ["Small", "Default", "Large", "Extra large"]
    property var kinds: ["default","resistor","capacitor","inductor","ferrite_bead","diode","led","bjt","fet","ic"]
    property string mapKey: type.currentIndex===0?"kicad_symbol_map":"kicad_footprint_map"
    property string kind: kindBox.currentText
    signal pick(int mode)
    anchors.centerIn:parent; modal:true; width:showMatching ? 740 : 680
    height:Math.min(parent.height-40, showMatching ? 680 : 500)
    title:"Importer settings"
    function edit() {
        textSizeLevel = bridge.textSizeLevel
        rememberFilters.checked = bridge.rememberCategoryFilters
        cacheLimit.value = bridge.cacheInfo.limit || 500
        draft=JSON.parse(JSON.stringify(bridge.options.general))
        path.text=draft.lib_path; prefix.text=draft.lib_prefix
        scope.currentIndex=scope.model.indexOf(draft.library_scope)
        format.currentIndex=draft.lib_format==="kicad"?0:1
        originalGeneral = JSON.stringify(generalOptions())
        tabs.currentIndex=0;open()
    }
    function entries() { return (draft[mapKey]||{})[kind] || [] }
    function setEntries(list) {
        let copy=Object.assign({},draft)
        copy[mapKey][kind]=list
        draft=copy
    }
    function insertRefs(refs) {
        let list=entries().slice()
        for(let ref of refs) if(ref && !list.includes(ref)) list.push(ref)
        setEntries(list)
    }
    function move(index,step) {
        let list=entries().slice()
        list.splice(index+step,0,list.splice(index,1)[0])
        setEntries(list)
    }
    function generalOptions() {
        return Object.assign({},draft,{lib_path:path.text.trim(),lib_prefix:prefix.text.trim(),
            library_scope:scope.currentText,lib_format:format.currentIndex===0?"kicad":"easyeda_pro"})
    }
    function save() {
        const data = generalOptions()
        if (JSON.stringify(data) !== originalGeneral && !bridge.save({general:data})) return
        if (!bridge.setCacheLimit(cacheLimit.value)) return
        if (textSizeLevel !== bridge.textSizeLevel && !bridge.saveTextSize(textSizeLevel)) return
        if (rememberFilters.checked !== bridge.rememberCategoryFilters &&
            !bridge.setRememberCategoryFilters(rememberFilters.checked)) return
        close()
    }
    footer:UiDialogButtons {
        UiButton {text:"Cancel";onClicked:panel.close()}
        UiButton {text:"Save";primary:true;onClicked:panel.save()}
    }
    contentItem:ColumnLayout {
        spacing: 18
        TabBar {
            id: tabs
            objectName: "settingsTabs"
            Layout.fillWidth: true
            spacing: 8
            padding: 0
            background: null
            SectionTab { text: "Project" }
            SectionTab { text: "Plugin"; objectName: "pluginTab" }
            Repeater {
                model: panel.showMatching ? ["Symbol & footprint maps", "Matching & index"] : []
                SectionTab { required property string modelData; text: modelData }
            }
        }
        StackLayout {
            currentIndex:tabs.currentIndex;Layout.fillHeight:true
            ColumnLayout {
                spacing:7
                Label {text:panel.bridge?.project || "";elide:Text.ElideMiddle;Layout.fillWidth:true}
                GridLayout {
                    columns:2;columnSpacing:20;rowSpacing:8
                    Label {text:"Storage"}
                    UiCombo {id:scope;model:["project","shared","system"];Layout.fillWidth:true
                        onActivated:path.text=currentIndex===1?"${KIPRJMOD}/../library":"${KIPRJMOD}/libraries"}
                    Label {text:"Library format"}
                    UiCombo {id:format;model:["KiCad","EasyEDA Pro"];Layout.fillWidth:true}
                    Label {text:"Name / prefix"}
                    UiField {id:prefix;Layout.fillWidth:true;placeholderText:"Automatic"}
                    Label {text:"Library folder"}
                    RowLayout {
                        enabled:scope.currentIndex!==2
                        UiField {id:path;Layout.fillWidth:true}
                        UiButton {text:"Browse…";onClicked:folder.open()}
                    }
                }
                Label { Layout.fillWidth:true;wrapMode:Text.Wrap;color:palette.placeholderText
                    text:scope.currentIndex===1?"Shared mode links project library tables to the shared folder. Changes may affect other projects.":scope.currentIndex===0?"Project libraries use a single subfolder in the project directory.":"Uses the system library folders." }
                Repeater {
                    model:[["group_by_category","Group by category"],["kicad_builtin_first","Prefer built-in libraries"],["hide_button_labels","Hide toolbar labels"],["debug_log","Debug logging"]].filter(option => panel.showMatching || option[0] !== "kicad_builtin_first")
                    UiCheck { required property var modelData;text:modelData[1];checked:!!panel.draft[modelData[0]];onClicked:panel.draft[modelData[0]]=checked }
                }
                Item {Layout.fillHeight:true}
            }
            ColumnLayout {
                spacing: 12
                Label { text: "These settings apply to all projects."; color: palette.placeholderText }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    Label { text: "Text size"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                    UiButton {
                        objectName: "smallerText"
                        Layout.preferredWidth: 48
                        text: "A−"
                        Accessible.name: "Smaller text"
                        enabled: panel.textSizeLevel > -1
                        onClicked: panel.textSizeLevel--
                    }
                    Label {
                        text: panel.sizes[panel.textSizeLevel + 1]
                        horizontalAlignment: Text.AlignHCenter
                        Layout.preferredWidth: 110
                    }
                    UiButton {
                        objectName: "largerText"
                        Layout.preferredWidth: 48
                        text: "A+"
                        Accessible.name: "Larger text"
                        enabled: panel.textSizeLevel < 2
                        onClicked: panel.textSizeLevel++
                    }
                    UiButton {
                        objectName: "resetText"
                        Layout.preferredWidth: 80
                        text: "Reset"
                        enabled: panel.textSizeLevel !== 0
                        onClicked: panel.textSizeLevel = 0
                    }
                }
                Rectangle {
                    Layout.fillWidth: true
                    implicitHeight: 76
                    radius: 7
                    color: palette.base
                    border.color: palette.mid
                    Column {
                        anchors.verticalCenter: parent.verticalCenter
                        x: 14
                        spacing: 4
                        Label { text: "Category preview"; color: palette.placeholderText; font.pixelSize: panel.font.pixelSize - 1 }
                        Label { text: "LED Indication - Discrete"; font.pixelSize: panel.categoryLabelSize }
                    }
                }
                UiCheck {
                    id: rememberFilters
                    objectName: "rememberCategoryFilters"
                    text: "Remember category filters"
                }
                Rectangle { Layout.fillWidth: true; implicitHeight: 1; color: palette.mid }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    ColumnLayout {
                        Layout.fillWidth: true
                        Layout.preferredWidth: 1
                        spacing: 2
                        Label { text: "Image cache"; font.weight: Font.DemiBold; Layout.fillWidth: true }
                        Label {
                            Layout.fillWidth: true
                            elide: Text.ElideRight
                            color: palette.placeholderText
                            font.pixelSize: panel.font.pixelSize - 1
                            text: {
                                const info = panel.cache
                                if (!info.limit) return "Unavailable"
                                const usage = info.size > 0 && info.size < 1000000
                                    ? Math.ceil(info.size / 1000) + " KB" : (info.size / 1000000).toFixed(1) + " MB"
                                return usage + " used  ·  " + info.count + (info.count === 1 ? " image" : " images")
                            }
                        }
                    }
                    Label { text: "Limit" }
                    SpinBox {
                        id: cacheLimit
                        objectName: "cacheLimit"
                        from: 1; to: 10000; editable: true
                        enabled: !!panel.cache.limit
                        Layout.preferredWidth: 112
                    }
                    Label { text: "MB" }
                    UiButton {
                        objectName: "clearPhotoCache"
                        text: "Clear cache"
                        enabled: !!panel.cache.count
                        onClicked: panel.bridge.clearPhotoCache()
                    }
                }
                Item {Layout.fillHeight:true}
            }
            ColumnLayout {
                RowLayout {
                    UiCombo {id:type;model:["Symbols","Footprints"];Layout.fillWidth:true}
                    UiCombo {id:kindBox;model:panel.kinds;Layout.fillWidth:true}
                    UiButton {text:"Insert from libraries…";onClicked:panel.pick(type.currentIndex)}
                }
                RowLayout {
                    UiField {id:ref;placeholderText:"Library:Name";Layout.fillWidth:true}
                    UiButton {text:"Add";enabled:ref.text.includes(":");onClicked:{panel.insertRefs([ref.text.trim()]);ref.clear()}}
                }
                ListView {
                    Layout.fillHeight:true;Layout.fillWidth:true;model:panel.entries();clip:true
                    delegate:RowLayout {
                        required property int index
                        required property string modelData
                        width:ListView.view.width
                        UiField {text:modelData;Layout.fillWidth:true
                            onEditingFinished:if(text!==modelData){let list=panel.entries().slice();list[index]=text.trim();panel.setEntries(list)} }
                        UiButton {text:"↑";enabled:index>0;onClicked:panel.move(index,-1)}
                        UiButton {text:"↓";enabled:index+1<panel.entries().length;onClicked:panel.move(index,1)}
                        UiButton {text:"Remove";onClicked:{let list=panel.entries().slice();list.splice(index,1);panel.setEntries(list)}}
                    }
                }
            }
            ListView {
                clip:true;ScrollBar.vertical:ScrollBar {}
                model:Object.keys(panel.draft).filter(k=>k.startsWith("kicad_") && k!=="kicad_builtin_first" && k!=="kicad_symbol_matching_enabled" && typeof panel.draft[k]!=="object")
                delegate:RowLayout {
                    required property string modelData
                    width:ListView.view.width-14;height:39
                    Label {Layout.fillWidth:true;text:modelData.replace("kicad_","").replace(/_/g," ")}
                    UiCheck {visible:typeof panel.draft[modelData]==="boolean";checked:!!panel.draft[modelData];onClicked:panel.draft[modelData]=checked}
                    SpinBox {visible:typeof panel.draft[modelData]==="number";from:0;to:99999999;editable:true;value:Number(panel.draft[modelData])||0;onValueModified:panel.draft[modelData]=value}
                    UiField {visible:typeof panel.draft[modelData]==="string";text:String(panel.draft[modelData]);onTextEdited:panel.draft[modelData]=text}
                }
            }
        }
    }
    Files.FolderDialog { id:folder;onAccepted:{
        let dir=panel.bridge.localPath(selectedFolder)
        path.text=scope.currentIndex===0?"${KIPRJMOD}/"+dir.split(/[\\/]/).pop():dir
    } }
}
