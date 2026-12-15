import QtQuick
import Theme
import components

// 準備 1 材料：棚から「被覆 SiO₂」（8YSZ 0.6 µm の上に SiO₂ 2.4 µm）を選び、層 1 を見ている。
Item {
    id: view
    readonly property int pad: Theme.space5

    SetupFrame {
        id: frame
        anchors.fill: parent
        step: 0
        stage: 1
        caption: "被覆 SiO2　2 層　3.0 µm"
        details: ["被覆 SiO2", "", "", ""]
        ExplorerStrip {
            anchors.fill: parent
            title: "材料"
            count: 9
            viewMode: "icons"
            selected: 0
            newLabel: "新しい材料"
            more: "ほか 3 件（YAG・SiC・ムライト）"
            items: [
                { "name": "被覆 SiO2", "detail": "2 層　3.0 µm", "kind": "material", "layers": [{ "thick": 0.6, "density": 5.97 }, { "thick": 2.4, "density": 2.65 }] },
                { "name": "SiO2", "detail": "2.65 g/cm³", "kind": "material", "layers": [{ "thick": 1, "density": 2.65 }] },
                { "name": "Al2O3", "detail": "3.98 g/cm³", "kind": "material", "layers": [{ "thick": 1, "density": 3.98 }] },
                { "name": "8YSZ", "detail": "5.97 g/cm³", "kind": "material", "layers": [{ "thick": 1, "density": 5.97 }] },
                { "name": "F82H", "detail": "7.87 g/cm³", "kind": "material", "nf": true, "layers": [{ "thick": 1, "density": 7.87 }] },
                { "name": "W", "detail": "19.3 g/cm³", "kind": "material", "layers": [{ "thick": 1, "density": 19.3 }] }
            ]
        }
    }

    // 見出し
    MixedText { id: title; x: view.pad; y: frame.contentY; text: "被覆 SiO2"; role: "heading" }
    Tag { anchors.left: title.right; anchors.leftMargin: 12; anchors.verticalCenter: title.verticalCenter; text: "2 層" }
    Row {
        anchors.right: parent.right; anchors.rightMargin: view.pad
        anchors.verticalCenter: title.verticalCenter
        spacing: 8
        AppButton { kind: "secondary"; icon: "copy"; text: "複製" }
        AppButton { kind: "primary"; text: "次へ：ビーム"; keys: ["Ctrl", "Enter"] }
    }

    // 層の表
    Column {
        id: table
        x: view.pad; y: frame.contentY + 52
        width: view.width - 2 * view.pad
        readonly property var cols: [ { "t": "", "w": 36 }, { "t": "層", "w": 150 }, { "t": "厚さ", "w": 96, "num": true }, { "t": "密度", "w": 116, "num": true },
                                      { "t": "原子数密度", "w": 170, "num": true }, { "t": "絵での見え方", "w": 180 } ]
        Rectangle {
            width: parent.width; height: 28; radius: Theme.radiusS; color: Theme.surfaceRaised
            Row {
                x: 8; anchors.verticalCenter: parent.verticalCenter
                Repeater {
                    model: table.cols
                    Item {
                        required property var modelData
                        width: modelData.w; height: 18
                        UiText { text: modelData.t; role: "caption"; muted: true; anchors.right: modelData.num ? parent.right : undefined; anchors.rightMargin: 16 }
                    }
                }
            }
        }
        Repeater {
            model: [
                { "i": "1", "n": "8YSZ", "t": "0.6", "d": "5.97", "m": "8.8", "e": "22", "look": "濃い灰色＋斜線", "sel": true, "layers": [{ "thick": 1, "density": 5.97 }] },
                { "i": "2", "n": "SiO2", "t": "2.4", "d": "2.65", "m": "7.97", "e": "22", "look": "灰色", "layers": [{ "thick": 1, "density": 2.65 }] }
            ]
            Rectangle {
                required property var modelData
                width: table.width; height: 44
                radius: Theme.radiusS
                color: modelData.sel ? Theme.selection : "transparent"
                Rectangle { visible: !parent.modelData.sel; y: parent.height - 1; width: parent.width; height: 1; color: Theme.line }
                Row {
                    x: 8; anchors.verticalCenter: parent.verticalCenter
                    Item { width: 36; height: 20; UiText { anchors.verticalCenter: parent.verticalCenter; text: modelData.i; numeric: true; muted: true } }
                    Item { width: 150; height: 20; MixedText { anchors.verticalCenter: parent.verticalCenter; text: modelData.n; medium: true } }
                    Item { width: 96; height: 20; Quantity { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; value: modelData.t; unit: "µm" } }
                    Item { width: 116; height: 20; Quantity { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; value: modelData.d; unit: "g/cm³" } }
                    Item { width: 170; height: 20; SciNumber { anchors.right: parent.right; anchors.rightMargin: 16; anchors.verticalCenter: parent.verticalCenter; mantissa: modelData.m; exponent: modelData.e } }
                    Item {
                        width: 180; height: 20
                        Item { width: 20; height: 20; anchors.verticalCenter: parent.verticalCenter
                            Thumb { scale: 0.5; transformOrigin: Item.TopLeft; kind: "material"; layers: modelData.layers } }
                        UiText { x: 28; anchors.verticalCenter: parent.verticalCenter; text: modelData.look; role: "caption"; muted: true }
                    }
                }
            }
        }
        Item { width: 1; height: 8 }
        Row {
            spacing: 24
            AppButton { kind: "quiet"; icon: "plus"; text: "層を足す" }
            AppButton { kind: "quiet"; icon: "layers"; text: "棚の材料を層として入れる" }
        }
    }

    // 灰色の決まり（絵の凡例）
    Rectangle { x: view.pad; y: frame.contentY + 252; width: view.width - 2 * view.pad; height: 1; color: Theme.line }
    UiText { x: view.pad; y: frame.contentY + 268; text: "絵の層の塗り"; role: "bodyStrong" }
    UiText { x: view.pad; y: frame.contentY + 294; text: "色は使わず、密度が高いほど濃い灰色。5 g/cm³ を超える層だけ斜線を重ねる（重い層どうしでも見分けられる）。"; role: "caption"; muted: true }
    Row {
        x: view.pad; y: frame.contentY + 324
        spacing: 20
        Repeater {
            model: [ { "d": 1.0, "t": "1" }, { "d": 2.65, "t": "2.65" }, { "d": 3.98, "t": "3.98" }, { "d": 4.9, "t": "4.9" }, { "d": 5.97, "t": "5.97" }, { "d": 7.87, "t": "7.87" }, { "d": 19.3, "t": "19.3" } ]
            Column {
                required property var modelData
                spacing: 4
                Thumb { kind: "material"; layers: [{ "thick": 1, "density": parent.modelData.d }] }
                Quantity { anchors.horizontalCenter: parent.horizontalCenter; value: parent.modelData.t; unit: ""; role: "caption"; muted: true }
            }
        }
        UiText { text: "g/cm³"; role: "caption"; muted: true; y: 46 }
    }
}
