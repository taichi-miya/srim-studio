import QtQuick
import QtQuick.Templates as T
import Theme
import components

// 計算のインスペクター。基本（材料・ビーム・イオン数・モード・分割）、見積もり、出力ファイル、詳細。
// 実行中・実行済みは欄を表示だけにして理由を出す。複数選択は、共通の値は編集でき、違う値は「混在」。
Item {
    id: root
    readonly property int cw: width - 2 * Theme.space4      // 節の中身の幅（右の欄の幅はつまみで変わる）
    objectName: "calcInspector"
    readonly property var info: backend.inspector
    readonly property bool ok: info !== null && info !== undefined && info.kind === "calc" && info.rows !== undefined && info.rows.length > 0
    readonly property var rows: ok ? info.rows : []
    readonly property bool single: rows.length === 1
    readonly property bool editable: ok && info.editable
    readonly property var ids: ok ? info.ids : []
    property var est: ({ "perCalc": [], "totalMinutes": -1, "finishAtText": "—", "missing": [], "trialText": "", "secPerIon": [] })
    property string ionsHint: ""
    readonly property bool kpOrFull: rows.every(function (r) { return r.calc === 1 || r.calc === 2 })
    readonly property var currentCalc: !ok || isMixed(info.calc) ? null : (single ? info.calc : info.calc.value)
    // TRIM の見出しの「1=No;2=Full;3=Sputt;4-5=Ions;6-7=Neutrons」。4〜7 は TRIM.DAT が要るので、いまは選べない
    readonly property var modeOptions: [
        { "codes": [1], "label": "K-P quick（損傷を簡易計算・速い）", "reason": "",
          "desc": "Kinchin-Pease の式で空孔数を見積もる。dpa の比較や照射量の設計に。いちばん速い" },
        { "codes": [2], "label": "Full cascade（反跳原子まで全部追う・遅い）", "reason": "",
          "desc": "反跳原子の衝突を最後までたどる。空孔・置換の詳しい分布が要るとき。数倍〜数十倍遅い" },
        { "codes": [3], "label": "表面スパッタリング（単原子層ごとの衝突）", "reason": "",
          "desc": "表面の原子層ごとに衝突を記録する。スパッタ収率（スパッタされた原子の出力）を見るとき" },
        { "codes": [4, 5], "label": "TRIM.DAT の入射条件を使う", "reason": "TRIM.DAT の作成には未対応です",
          "desc": "イオンごとの位置・向き・エネルギーをファイルで与える（4＝K-P、5＝Full）" },
        { "codes": [6, 7], "label": "中性子などによる反跳原子から始める", "reason": "反跳原子の入力ファイル（TRIM.DAT）の作成には未対応です",
          "desc": "標的の中で生まれた反跳原子から計算を始める（6＝K-P、7＝Full）" }
    ]

    function isMixed(x) { return x !== null && typeof x === "object" && x.mixed === true }
    function val(x) { return isMixed(x) ? null : (x !== null && typeof x === "object" && x.value !== undefined ? x.value : x) }
    function diskAt(i) {
        if (!ok) return 0;
        var d = single ? info.disk : (info.disk.mixed ? null : info.disk.value);
        return d ? d[i] : 0;
    }
    function diskOnCount() {
        var n = 0;
        for (var i = 0; i < 6; i++) if (diskAt(i) > 0) n++;
        return n;
    }
    function reloadEst() {
        var inf = backend.inspector;
        if (inf && inf.kind === "calc" && inf.rows && inf.rows.length > 0) {
            var rs = inf.rows.filter(function (r) { return r.state === "draft" || r.state === "failed" || r.state === "cancelled" });
            est = backend.run.estimateFor((rs.length > 0 ? rs : inf.rows).map(function (r) { return r.id }), backend.workers);
        }
    }
    function secText() {
        var s = est.secPerIon;
        if (!s || s.length === 0) return "—";
        var f = function (x) { return x.toFixed(x < 0.1 ? 3 : 2) };
        return (s[0] === s[1] ? f(s[0]) : f(s[0]) + "〜" + f(s[1])) + " 秒（1 本あたり）";
    }
    function setDisk(i, on) {
        var d = [];
        for (var k = 0; k < 6; k++) d.push(k === i ? (on ? 1 : 0) : (diskAt(k) > 0 ? diskAt(k) : 0));
        backend.edit("calc", ids, "disk", d);
    }
    Component.onCompleted: reloadEst()
    Connections {
        target: backend
        function onInspectorChanged() { root.reloadEst(); root.ionsHint = "" }
        function onWorkersChanged() { root.reloadEst() }
        function onObjectCreated(kind, id) { if (kind === "calc") Qt.callLater(function () { ionsField.forceActiveFocus() }) }
    }

    MixedText {
        id: head
        x: Theme.space4; y: Theme.space4
        width: parent.width - 2 * Theme.space4
        text: !root.ok ? "" : root.single ? root.rows[0].title : root.rows.length + " 件の計算"
        role: "title"
        maxWidth: width
    }
    Column {
        id: sub
        x: Theme.space4
        y: head.y + head.height + 4
        width: parent.width - 2 * Theme.space4
        spacing: 2
        UiText {
            visible: root.single
            text: root.single ? root.rows[0].stateLabel : ""
            muted: true
        }
        UiText {   // 複製した計算：元にした計算。押すとそこへ移る（結果から作った計算は移れないので文字だけ）
            id: origin
            objectName: "calc.origin"
            readonly property bool linked: root.ok && root.info.origin.id !== ""
            visible: root.single && root.ok && root.info.origin.label !== ""
            text: root.ok ? "元にした計算：" + root.info.origin.label : ""
            color: linked ? Theme.accent : Theme.textMuted
            MouseArea {
                anchors.fill: parent
                enabled: origin.linked
                cursorShape: Qt.PointingHandCursor
                onClicked: backend.select("calc", root.info.origin.id, "single")
            }
        }
        UiText {
            objectName: "calc.lockReason"
            visible: root.ok && !root.editable
            width: parent.width
            wrapMode: Text.Wrap
            text: root.ok ? info.lockReason : ""
            color: Theme.textMuted
        }
    }

    Flickable {
        anchors.fill: parent
        anchors.topMargin: sub.y + sub.height + Theme.space3
        contentWidth: width
        contentHeight: col.height
        clip: true
        T.ScrollBar.vertical: AppScrollBar {}
        boundsBehavior: Flickable.StopAtBounds
        Column {
            id: col
            width: parent.width
            visible: root.ok
            Section {
                title: "基本"
                PropRow {
                    label: "材料"
                    MixedText {
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.ok ? "" : root.isMixed(root.info.material) ? "混在" : root.val(root.info.material)
                        muted: root.ok && root.isMixed(root.info.material)
                        maxWidth: width
                    }
                }
                PropRow {
                    label: "ビーム"
                    MixedText {
                        y: parent.parent.textY
                        width: parent.width
                        text: !root.ok ? "" : root.isMixed(root.info.beam) ? "混在" : root.val(root.info.beam)
                        muted: root.ok && root.isMixed(root.info.beam)
                        maxWidth: width
                        formulas: false
                    }
                }
                PropRow {
                    id: ionsRow
                    label: "イオン数"
                    minHeight: 36
                    NumberField {
                        id: ionsField
                        objectName: "calc.ions"
                        y: ionsRow.fieldY
                        width: 136
                        readOnly: !root.editable
                        mixed: root.ok && root.isMixed(root.info.n_ions)
                        value: root.ok && !root.isMixed(root.info.n_ions) ? String(root.val(root.info.n_ions)) : ""
                        step: 1000
                        hint: root.ionsHint; hintDanger: true
                        onEdited: (t) => root.ionsHint = backend.edit("calc", root.ids, "n_ions", t)
                    }
                }
                UiText {
                    x: 96
                    visible: root.ok && !root.single && root.editable && root.ionsHint === ""
                    text: root.ok ? "入れると " + root.rows.length + " 件ともこの値になります" : ""
                    role: "caption"; muted: true
                }
                Item { width: 1; height: 4 }
                // 計算モード（TRIM.IN の 4 行目の番号。番号はそのまま、画面では名前と一言で選ぶ）
                Column {
                    id: modeCol
                    objectName: "calc.modeList"
                    width: parent.width - parent.leftPadding - parent.rightPadding
                    spacing: 2
                    MixedText { text: "モード"; muted: true }
                    Repeater {
                        model: root.modeOptions
                        Rectangle {
                            id: mo
                            required property var modelData
                            readonly property bool on: root.currentCalc !== null && modelData.codes.indexOf(root.currentCalc) >= 0
                            readonly property bool usable: modelData.reason === "" && root.editable
                            objectName: "calc.mode." + modelData.codes[0]
                            width: modeCol.width
                            height: mcol.implicitHeight + 2 * Theme.space2
                            radius: Theme.radiusS
                            color: mo.on ? Theme.selection : (mh.hovered && mo.usable ? Theme.hover : "transparent")
                            border.width: mo.on ? 2 : 0
                            border.color: Theme.accent
                            opacity: mo.modelData.reason === "" ? 1 : 0.6
                            HoverHandler { id: mh }
                            MouseArea {
                                anchors.fill: parent
                                enabled: mo.usable
                                cursorShape: Qt.PointingHandCursor
                                onClicked: { backend.edit("calc", root.ids, "calc", mo.modelData.codes[0]); if (backend.tour) backend.tour.report("calc_mode", mo.modelData.codes[0]) }
                            }
                            Column {
                                id: mcol
                                x: Theme.space2; y: Theme.space2
                                width: parent.width - 2 * Theme.space2
                                spacing: 2
                                MixedText { text: mo.modelData.label; medium: mo.on; color: mo.on ? Theme.accent : Theme.text; formulas: false; maxWidth: parent.width }
                                UiText { width: parent.width; wrapMode: Text.Wrap; text: mo.modelData.desc; role: "caption"; muted: true }
                                // Full cascade を選んだときだけ：dpa の目的なら K-P（出典つき。指導教員のコメント 2026-12-15）
                                UiText {
                                    objectName: "calc.mode." + mo.modelData.codes[0] + ".caution"
                                    visible: mo.on && mo.modelData.codes[0] === 2
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: "注意：" + backend.fcModeCaution
                                    role: "caption"
                                }
                                UiText {
                                    objectName: "calc.mode." + mo.modelData.codes[0] + ".reason"
                                    visible: mo.modelData.reason !== ""
                                    width: parent.width; wrapMode: Text.Wrap
                                    text: mo.modelData.reason + (mo.on ? "（この計算は番号 " + root.currentCalc + " です）" : "")
                                    role: "caption"; color: Theme.danger
                                }
                            }
                        }
                    }
                    MixedText {
                        objectName: "calc.modeReadme"
                        text: "詳しくは README「計算モード」"
                        role: "caption"
                        color: Theme.accent
                        formulas: false
                        MouseArea { anchors.fill: parent; cursorShape: Qt.PointingHandCursor; onClicked: Qt.openUrlExternally(Qt.resolvedUrl("../../../README.md")) }
                    }
                    Item { width: 1; height: Theme.space2 }
                }
                PropRow {
                    id: splitRow
                    label: "分割"
                    minHeight: root.kpOrFull ? 36 : 58
                    Column {
                        y: Math.round((36 - 18) / 2)
                        width: parent.width
                        spacing: 6
                        Row {
                            spacing: 10
                            Toggle {
                                objectName: "calc.split"
                                enabled: root.editable && root.kpOrFull
                                checked: root.ok && root.kpOrFull && !root.isMixed(root.info.split) && root.val(root.info.split) === true
                                onToggled: (c) => backend.edit("calc", root.ids, "split", c)
                            }
                            MixedText {
                                anchors.verticalCenter: parent.verticalCenter
                                text: root.ok && root.isMixed(root.info.split) ? "混在" : (root.ok && root.val(root.info.split) === true ? "分割実行" : "分けない")
                                formulas: false
                                muted: true
                            }
                        }
                        UiText {
                            objectName: "calc.splitReason"
                            visible: !root.kpOrFull
                            width: parent.width
                            wrapMode: Text.Wrap
                            text: "K-P quick と Full cascade のときだけ分割できます"
                            role: "caption"; muted: true
                        }
                    }
                }
            }

            Section {
                title: "見積もり"
                PropRow {
                    id: r1
                    label: "見積もり"
                    MixedText { y: r1.textY; width: parent.width; text: root.est.trialText !== "" ? root.est.trialText : "—"; formulas: false; maxWidth: width }
                }
                PropRow {
                    id: r2
                    label: "1 イオン"
                    MixedText { y: r2.textY; width: parent.width; text: root.secText(); formulas: false; maxWidth: width }
                }
                PropRow {
                    id: r3
                    label: "所要"
                    Row {
                        y: r3.textY
                        spacing: 8
                        Duration { visible: root.est.totalMinutes >= 0; minutes: Math.max(0, root.est.totalMinutes); strong: true }
                        MixedText { visible: root.est.totalMinutes < 0; text: "—"; muted: true }
                        MixedText {
                            visible: backend.run.concurrency > 0
                            text: "並列数 " + backend.run.concurrency
                            muted: true
                            formulas: false
                        }
                    }
                }
            }

            Section {
                id: diskSection
                objectName: "calc.diskSection"
                title: "出力ファイル"
                note: root.diskOnCount() + " / 6 種"
                expanded: false
                Repeater {
                    model: ["イオンの止まる位置（RANGE）", "後方散乱したイオン", "透過したイオン", "スパッタされた原子",
                            "衝突の全記録（COLLISIONS）", "イオンの座標の記録（EXYZ）"]
                    PropRow {
                        id: dr
                        required property int index
                        required property string modelData
                        label: ""
                        minHeight: 32
                        Row {
                            y: Math.round((dr.minHeight - 18) / 2)
                            x: -88
                            spacing: 10
                            Toggle {
                                objectName: "calc.disk." + dr.index
                                enabled: root.editable
                                checked: root.ok && root.diskAt(dr.index) > 0
                                onToggled: (c) => root.setDisk(dr.index, c)
                            }
                            MixedText { anchors.verticalCenter: parent.verticalCenter; text: dr.modelData; formulas: false }
                        }
                    }
                }
                UiText {
                    objectName: "calc.disk.warning"
                    visible: root.diskAt(4) > 0 || root.diskAt(5) > 0
                    width: root.cw
                    wrapMode: Text.Wrap
                    text: "COLLISIONS・EXYZ をオンにするとファイルが非常に大きくなります（イオン数が多いと数 GB になります）"
                    role: "caption"
                    color: Theme.danger
                }
            }

            Section {
                objectName: "calc.detailSection"
                title: "詳細"
                note: "シード・出力先"
                expanded: false
                PropRow {
                    id: d1
                    label: "シード"
                    MixedText { y: d1.textY; width: parent.width; text: "自動（1〜99999、重ならないように割り当て）"; formulas: false; maxWidth: width; muted: true }
                }
                PropRow {
                    id: d2
                    label: "出力先"
                    MixedText {
                        y: d2.textY
                        width: parent.width
                        text: backend.settings.out_dir.value
                        formulas: false
                        maxWidth: width
                    }
                }
                UiText {
                    x: 96
                    text: "出力先は設定で変えられます"
                    role: "caption"; muted: true
                }
            }
        }
    }
}
