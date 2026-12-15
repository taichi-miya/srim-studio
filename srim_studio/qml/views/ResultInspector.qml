import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 結果のインスペクター。1 件を分析しているときは AnalysisInspector、2 件以上を比べているときは強調している 1 件の情報。
Item {
    id: root
    objectName: "resultInspector"
    readonly property bool single: backend.analysis.valid
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "result"

    Loader {
        anchors.fill: parent
        source: root.single ? Qt.resolvedUrl("AnalysisInspector.qml") : ""
    }

    Loader {
        anchors.fill: parent
        active: !root.single && root.ok
        sourceComponent: compareInfo
    }
    // どれも選んでいないとき：右の欄に何が出るかを言う（空のカードにしない。指摘 1-9）
    Column {
        objectName: "result.inspectorEmpty"
        visible: !root.single && !root.ok
        x: Theme.space4; y: Theme.space4
        width: parent.width - 2 * Theme.space4
        spacing: Theme.space2
        MixedText { text: "結果"; role: "title" }
        UiText {
            width: parent.width; wrapMode: Text.Wrap
            muted: true
            text: "結果を 1 件開くと、ここに照射量 Φ・深さの範囲・ナノインデンテーションの見込み・照射の計画・参考文献が出ます。"
        }
    }
    Component {
      id: compareInfo
      Item {
        MixedText {
            id: head
            x: Theme.space4; y: Theme.space4
            width: parent.width - 2 * Theme.space4
            text: root.ok ? root.info.title : ""
            role: "title"
            maxWidth: width
        }
        UiText {
            id: sub
            x: Theme.space4
            y: head.y + head.height + 4
            text: root.ok ? "結果　" + String(root.info.created).slice(0, 16).replace("T", " ") + "　" + String(root.info.n_ions).replace(/\B(?=(\d{3})+(?!\d))/g, ",") + " 個" : ""
            muted: true
        }
        Flickable {
            anchors.fill: parent
            anchors.topMargin: sub.y + sub.height + Theme.space3
            anchors.bottomMargin: 72
            contentWidth: width
            contentHeight: infoCol.height
            clip: true
            T.ScrollBar.vertical: AppScrollBar {}
            boundsBehavior: Flickable.StopAtBounds
            ResultInfo { id: infoCol; width: parent.width }
        }
        AppButton {
            objectName: "result.duplicate"
            x: Theme.space4
            y: parent.height - height - Theme.space4
            width: parent.width - 2 * Theme.space4
            kind: "primary"; icon: "copy"; text: "複製して新しく作る"; keys: ["Ctrl", "D"]
            onClicked: backend.runCommand("sel.duplicate")
        }
      }
    }
}
