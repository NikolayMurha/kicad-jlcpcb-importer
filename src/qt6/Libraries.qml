import QtQuick
import QtQuick.Controls
import QtQuick.Layouts
import QtQuick.Dialogs as Files

UiDialog {
    id:panel
    required property var bridge
    property int picker:-1
    property var sources:[[],[]]
    property var items:[]
    property var selected:[]
    property string custom:""
    property bool ready:!bridge?.busy
    signal picked(var refs)
    anchors.centerIn:parent;modal:true;width:870;height:Math.min(parent.height-40,690)
    title:picker===-1?"Library manager":"Select KiCad references"
    function launch(kind) {
        picker=kind
        mode.currentIndex=Math.max(kind,0)
        items=[];selected=[];filter.clear();custom=""
        bridge.action("Libraries",{picker:picker!==-1})
        open()
    }
    function start() {
        source.currentIndex=source.count>1?1:0
        browse("")
    }
    function browse(path) {
        selected=[];items=[];custom=path
        bridge.action("Browse",{mode:mode.currentIndex,index:source.currentIndex,path:path})
    }
    function toggle(item) {
        selected=selected.includes(item)?selected.filter(x=>x!==item):selected.concat(item)
    }
    contentItem:ColumnLayout {
        RowLayout {
            UiCombo {
                id: mode
                model: ["Symbols", "Footprints"]
                implicitContentWidthPolicy: ComboBox.WidestText
                Layout.minimumWidth: Math.max(128, implicitWidth)
                enabled: panel.ready && panel.picker === -1
                onActivated: panel.start()
            }
            UiCombo {id:source;Layout.fillWidth:true;Layout.minimumWidth:0;model:["All libraries"].concat(panel.sources[mode.currentIndex]||[])
                displayText:panel.custom||currentText;enabled:panel.ready;onActivated:panel.browse("")}
            UiButton {text:"Browse…";visible:panel.picker===-1;enabled:panel.ready;onClicked:mode.currentIndex?folder.open():file.open()}
        }
        UiField {id:filter;Layout.fillWidth:true;placeholderText:"Filter by name, library or description"}
        RowLayout {
            Label {text:"      Name";Layout.preferredWidth:255;font.bold:true}
            Label {text:"Library";Layout.preferredWidth:140;font.bold:true}
            Label {text:"Description";Layout.fillWidth:true;font.bold:true}
            Label {text:"Footprint   3D    ";font.bold:true}
        }
        ListView {
            id:list;Layout.fillWidth:true;Layout.fillHeight:true;clip:true
            model:filter.text?panel.items.filter(r=>(r.name+" "+r.alias+" "+r.description).toLowerCase().includes(filter.text.toLowerCase())):panel.items
            ScrollBar.vertical:ScrollBar {}
            delegate:ItemDelegate {
                id:entry
                required property var modelData
                width:list.width-12
                highlighted:panel.selected.includes(modelData)
                onClicked:panel.toggle(modelData)
                contentItem:RowLayout {
                    Label {text:(entry.highlighted?"✓  ":"    ")+modelData.name;Layout.preferredWidth:250;elide:Text.ElideRight}
                    Label {text:modelData.alias;Layout.preferredWidth:140;elide:Text.ElideRight}
                    Label {text:modelData.description;Layout.fillWidth:true;elide:Text.ElideRight}
                    Label {text:modelData.fp;Layout.preferredWidth:55}
                    Label {text:modelData.model3d;Layout.preferredWidth:35}
                }
            }
        }
        RowLayout {
            Label {Layout.fillWidth:true;text:panel.ready?list.count+" items  ·  "+panel.selected.length+" selected":panel.bridge?.busy+"…"}
            UiButton {text:"Close";onClicked:panel.close()}
            UiButton {text:panel.picker===-1?"Import selected":"Insert";enabled:panel.ready && panel.selected.length>0;primary:true
                onClicked:{
                    if(panel.picker===-1) panel.bridge.action("Copy",{mode:mode.currentIndex,items:panel.selected})
                    else panel.picked(panel.selected.map(r=>r.alias+":"+r.name))
                    panel.close()
                }
            }
        }
    }
    Files.FileDialog {id:file;nameFilters:["Symbol libraries (*.kicad_sym *.elibz)"];onAccepted:panel.browse(panel.bridge.localPath(selectedFile))}
    Files.FolderDialog {id:folder;title:"Choose a .pretty folder";onAccepted:panel.browse(panel.bridge.localPath(selectedFolder))}
}
