import QtQuick
import Theme
import components

// 左：コレクション。上から 見出し → 種類の切り替え（位置固定）→ 検索 → 一覧 → 新しく作る。
// collapsed（Ctrl+B）で幅 56 の細い帯になる。帯にも種類の 4 つを同じ順で残し、開き直したときの位置を変えない。
Rectangle {
    id: pane
    property string kind: "material"        // material | beam | calc | result
    property string screen: ""
    property bool collapsed: false
    color: Theme.bg

    readonly property int kindIndex: ({ "material": 0, "beam": 1, "calc": 2, "result": 3 })[kind]
    readonly property string kindName: ["材料", "ビーム", "計算", "結果"][kindIndex]

    readonly property var materials: [
        { "t": "SiO2", "tr": "3.0", "u": "µm", "s": "Si・O", "st": "2.65 g/cm³", "sel": true },
        { "t": "Al2O3", "tr": "3.0", "u": "µm", "s": "Al・O", "st": "3.98 g/cm³" },
        { "t": "YAG", "tr": "3.0", "u": "µm", "s": "Y・Al・O", "st": "4.55 g/cm³" },
        { "t": "ムライト", "tr": "3.0", "u": "µm", "s": "Al・Si・O", "st": "3.20 g/cm³" },
        { "t": "YSZ", "tr": "3.0", "u": "µm", "s": "Zr・Y・O", "st": "5.96 g/cm³" }
    ]
    readonly property var calcs: [
        { "g": "今日" },
        { "t": "3 MeV Si → SiO2", "tr": "26", "u": "分", "s": "30,000 個　K-P quick", "st": "見積もり済み", "sel": true },
        { "t": "3 MeV Si → Al2O3", "tr": "31", "u": "分", "s": "30,000 個　K-P quick", "st": "見積もり済み", "sel": true },
        { "t": "1 MeV Au → SiO2", "tr": "26", "u": "分", "s": "10,000 個　K-P quick", "st": "見積もり済み", "sel": true },
        { "g": "今週" },
        { "t": "3 MeV Si → SiO2", "s": "100 個　K-P quick", "st": "完了 12/8" },
        { "g": "2026年9月" },
        { "t": "3 MeV Si → YSZ", "s": "30,000 個　K-P quick", "st": "完了 9/28", "hover": true },
        { "t": "3 MeV Si → YAG", "s": "30,000 個　K-P quick", "st": "完了 9/28" },
        { "t": "3 MeV Si → ムライト", "s": "30,000 個　K-P quick", "st": "完了 9/28" },
        { "t": "3 MeV Si → Al2O3", "s": "30,000 個　K-P quick", "st": "完了 9/28" },
        { "t": "3 MeV Si → SiO2", "s": "30,000 個　K-P quick", "st": "完了 9/28" }
    ]
    readonly property var results: [
        { "g": "今週" },
        { "t": "3 MeV Si → SiO2", "tr": "12/8", "s": "空孔 1,565/ion　ピーク 1.98 µm", "st": "100 個" },
        { "g": "2026年9月" },
        { "t": "3 MeV Si → YSZ", "tr": "9/28", "s": "空孔 2,010/ion　ピーク 1.29 µm" },
        { "t": "3 MeV Si → YAG", "tr": "9/28", "s": "空孔 2,066/ion　ピーク 1.44 µm" },
        { "t": "3 MeV Si → ムライト", "tr": "9/28", "s": "空孔 1,843/ion　ピーク 1.68 µm" },
        { "t": "3 MeV Si → Al2O3", "tr": "9/28", "s": "空孔 1,933/ion　ピーク 1.35 µm", "sel": pane.screen === "compare" },
        { "t": "3 MeV Si → SiO2", "tr": "9/28", "s": "空孔 1,620/ion　ピーク 1.98 µm", "sel": true }
    ]
    readonly property var rows: kind === "calc" ? calcs : kind === "result" ? results : materials
    readonly property int count: {
        var n = 0;
        for (var i = 0; i < rows.length; i++) if (rows[i].g === undefined) n++;
        return n;
    }

    // ── 閉じた状態：細い帯 ──
    Item {
        visible: pane.collapsed
        anchors.fill: parent
        AppButton { x: 14; y: 10; width: 28; kind: "quiet"; compact: true; icon: "sidebar" }            // 開く（Ctrl+B）
        AppButton { x: 14; y: 46; width: 28; kind: "quiet"; compact: true; icon: "search" }             // コマンド（Ctrl+K）
        Rectangle { x: 12; y: 86; width: parent.width - 24; height: 1; color: Theme.line }
        Column {
            y: 96
            width: parent.width
            spacing: 4
            Repeater {
                model: [["layers", "材料"], ["beam", "ビーム"], ["clock", "計算"], ["chart", "結果"]]
                Item {
                    required property int index
                    required property var modelData
                    readonly property bool current: index === pane.kindIndex
                    width: pane.width
                    height: 52
                    Rectangle {
                        x: 6; width: parent.width - 12; height: parent.height
                        radius: Theme.radiusS
                        color: parent.current ? Theme.selection : "transparent"
                    }
                    Icon { anchors.horizontalCenter: parent.horizontalCenter; y: 9; name: modelData[0]; color: parent.current ? Theme.accent : Theme.textMuted }
                    MixedText {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 29
                        text: modelData[1]
                        role: "caption"
                        medium: parent.current
                        color: parent.current ? Theme.accent : Theme.textMuted
                    }
                }
            }
        }
        AppButton { x: 14; anchors.bottom: parent.bottom; anchors.bottomMargin: 10; width: 28; kind: "quiet"; compact: true; icon: "plus" }
    }

    // ── 開いた状態 ──
    Item {
    visible: !pane.collapsed
    anchors.fill: parent

    // 見出し：左に開閉（Ctrl+B）、右にコマンド（Ctrl+K）
    Item {
        width: parent.width
        height: 48
        AppButton { x: 6; anchors.verticalCenter: parent.verticalCenter; width: 28; kind: "quiet"; compact: true; icon: "sidebar" }
        UiText { x: 40; anchors.verticalCenter: parent.verticalCenter; text: "SRIM Studio"; role: "bodyStrong" }
        AppButton {
            anchors.right: parent.right
            anchors.rightMargin: 8
            anchors.verticalCenter: parent.verticalCenter
            kind: "quiet"
            compact: true
            icon: "search"
            keys: ["Ctrl", "K"]
        }
    }

    Segmented {
        x: 12; y: 48
        width: parent.width - 24
        model: ["材料", "ビーム", "計算", "結果"]
        currentIndex: pane.kindIndex
    }

    SearchField {
        x: 12; y: 92
        width: parent.width - 24 - 40
        placeholder: pane.kindName + "を検索"
    }
    AppButton {
        x: parent.width - 12 - 32; y: 92
        width: 32
        kind: "secondary"
        icon: "sort"
    }

    Column {
        x: 8; y: 136
        width: parent.width - 16
        spacing: 2
        Repeater {
            model: pane.rows
            Loader {
                required property var modelData
                width: parent.width
                z: modelData.hover === true ? 1 : 0
                sourceComponent: modelData.g !== undefined ? groupC : rowC
                Component {
                    id: groupC
                    GroupHeader { width: parent ? parent.width : 0; text: modelData.g }
                }
                Component {
                    id: rowC
                    ListRow {
                        width: parent ? parent.width : 0
                        title: modelData.t
                        trailing: modelData.tr || ""
                        trailingUnit: modelData.u || ""
                        subtitle: modelData.s || ""
                        subtrailing: modelData.st || ""
                        selected: modelData.sel === true
                        hovered: modelData.hover === true
                        hoverAction: modelData.hover === true ? "複製して新しく作る" : ""
                        hoverKeys: modelData.hover === true ? ["Ctrl", "D"] : []
                    }
                }
            }
        }
    }

    // 新しく作る
    Item {
        y: parent.height - 48
        width: parent.width
        height: 48
        Rectangle { width: parent.width; height: 1; color: Theme.line }
        AppButton {
            x: 8
            anchors.verticalCenter: parent.verticalCenter
            kind: "quiet"
            compact: true
            icon: "plus"
            text: pane.kind === "calc" ? "計算を作る" : "新しい" + pane.kindName
            keys: ["Ctrl", "N"]
            visible: pane.kind !== "result"
        }
        MixedText {
            anchors.right: parent.right
            anchors.rightMargin: 16
            anchors.verticalCenter: parent.verticalCenter
            readonly property int selCount: pane.rows.filter(function (r) { return r.sel === true; }).length
            text: selCount > 1 ? selCount + " / " + pane.count + " 件" : pane.count + " 件"
            role: "caption"
            muted: true
        }
    }
    }
}
