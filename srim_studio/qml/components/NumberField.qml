import QtQuick
import Theme

// その場で編集できる数値の欄。値は右揃え・等幅数字、単位は欄の中の右に弱い色で。
// mixed＝複数選択で値が違う（「混在」と書く）。editing＝いま入力中の見本表示（本物の入力中でも同じ見た目）。
// Enter・フォーカスが外れたとき、値が変わっていれば edited を出す。Esc で元に戻す。値は使う側が更新する。
Rectangle {
    id: root
    property string value: ""
    property string unit: ""
    property bool mixed: false
    property string mixedText: i18n.t1("shell.mixed")
    property bool editing: false
    property string hint: ""                 // 欄の直下に出す一言（エラーや注意）
    property bool hintDanger: false
    property real step: 0                    // 0 以外なら ↑/↓ で ±step（Shift で 10 倍）
    property bool readOnly: false
    signal edited(string text)
    signal engaged()                         // 押した・フォーカスが入った（インスペクターをこの欄に合わせる）
    readonly property string shownText: input.activeFocus ? input.text : valueText.text
    readonly property bool inputFocused: input.activeFocus   // 入力中（欄の外から「この欄にフォーカスがあるか」を見る用）
    property string _base: ""

    implicitWidth: 120
    implicitHeight: Theme.fieldHeight
    radius: Theme.radiusS
    color: Theme.dark ? Theme.surfaceRaised : Theme.surface
    border.width: Theme.lineWidth
    border.color: Theme.fieldBorder
    onActiveFocusChanged: if (activeFocus && !input.activeFocus) input.forceActiveFocus()

    function _start() { _base = mixed ? "" : value; input.text = _base; input.selectAll() }
    function _commit() {
        if (input.text !== _base) { var t = input.text; _base = t; edited(normalize(t)) }
    }
    // 打った数を半角の数の書き方にそろえて渡す（指摘 1-12）：全角（１．５、１ｅ１６）→ 半角、「1.0×10^16」「1.0 × 10¹⁶」→「1.0e16」、
    // 「10^16」→「1e16」、前後の空白を除く。整数・小数はそのまま。数として読めない文字は、全角を半角にしただけで渡す
    // （使う側が日本語で理由を出す）。「,」はそのまま（小数点として読む欄がある）
    function normalize(t) {
        var s = "", i, c;
        for (i = 0; i < t.length; i++) {
            c = t.charCodeAt(i);
            if (c >= 0xFF01 && c <= 0xFF5E) s += String.fromCharCode(c - 0xFEE0);     // 全角の英数字・記号
            else if (c === 0x3000) s += " ";
            else if (c === 0x2212 || c === 0x2013) s += "-";                            // −（数学の負号）・–
            else s += t.charAt(i);
        }
        var sup = "⁰¹²³⁴⁵⁶⁷⁸⁹", out = "", run = "";
        for (i = 0; i < s.length; i++) {                                               // 上付きの指数 → ^指数
            var ch = s.charAt(i), k = sup.indexOf(ch);
            if (k >= 0 || ch === "⁻" || ch === "⁺") { run += k >= 0 ? String(k) : (ch === "⁻" ? "-" : "+"); continue }
            if (run !== "") { out += "^" + run; run = "" }
            out += ch;
        }
        if (run !== "") out += "^" + run;
        var plain = out.trim();
        var u = plain.replace(/\s+/g, "").replace(/[×✕xX*]/g, "x"), m, r = "";
        if (/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(u)) r = u.replace("E", "e");
        else if ((m = /^([+-]?(?:\d+\.?\d*|\.\d+))x10\^?([+-]?\d+)$/.exec(u))) r = m[1] + "e" + m[2];
        else if ((m = /^([+-]?)10\^([+-]?\d+)$/.exec(u))) r = m[1] + "1e" + m[2];
        else return plain;
        // 指数の形で書いた整数（3×10^1、1e3）は数字だけにする：parseInt で読む欄（並列数・スロットの数）が 3・1 と読まないように
        var v = Number(r);
        return r.indexOf("e") >= 0 && Number.isInteger(v) && Math.abs(v) < 1e15 ? String(v) : r;
    }
    function _nudge(dir, big) {
        if (step === 0 || readOnly) return
        var v = parseFloat(value)
        if (isNaN(v)) return
        var s = Number((v + dir * step * (big ? 10 : 1)).toPrecision(12)).toString()
        if (input.activeFocus) { input.text = s; _base = s }   // 入力中の表示と比較の基準も新しい値に
        edited(s)
    }

    UiText {
        id: unitText
        visible: root.unit.length > 0
        anchors.right: parent.right
        anchors.rightMargin: 8
        anchors.baseline: valueText.baseline
        text: root.unit
        role: "caption"
        muted: true
    }
    UiText {
        id: valueText
        visible: !input.activeFocus
        anchors.right: root.unit.length ? unitText.left : parent.right
        anchors.rightMargin: root.unit.length ? 4 : 8
        anchors.verticalCenter: parent.verticalCenter
        text: root.mixed ? root.mixedText : root.value
        numeric: !root.mixed
        muted: root.mixed
    }
    TextInput {
        id: input
        activeFocusOnTab: true
        opacity: activeFocus ? 1 : 0   // 見えなくても Tab では止まれるように
        anchors.right: root.unit.length ? unitText.left : parent.right
        anchors.rightMargin: root.unit.length ? 4 : 8
        anchors.left: parent.left
        anchors.leftMargin: 8
        anchors.verticalCenter: parent.verticalCenter
        horizontalAlignment: TextInput.AlignRight
        readOnly: root.readOnly
        clip: true
        selectByMouse: true
        color: Theme.text
        selectionColor: Theme.selection
        selectedTextColor: Theme.text
        font.family: Theme.fontNum
        font.pixelSize: Theme.body
        font.weight: Theme.weightRegular
        font.features: Theme.numFeatures
        onActiveFocusChanged: {
            if (activeFocus) { root._start(); root.engaged() }
            else root._commit()
        }
        onAccepted: { root._commit(); root.focus = false; input.focus = false }
        Keys.onEscapePressed: { input.text = root._base; input.focus = false; root.focus = false }
        Keys.onUpPressed: (e) => root._nudge(1, e.modifiers & Qt.ShiftModifier)
        Keys.onDownPressed: (e) => root._nudge(-1, e.modifiers & Qt.ShiftModifier)
    }
    Rectangle {   // 入力中の見本表示のカーソル（本物の入力中は TextInput のカーソル）
        visible: root.editing && !input.activeFocus
        width: 1
        height: 16
        color: Theme.text
        anchors.left: valueText.right
        anchors.leftMargin: 1
        anchors.verticalCenter: parent.verticalCenter
    }
    FocusRing { visible: root.editing || input.activeFocus; targetRadius: root.radius }

    MouseArea {
        anchors.fill: parent
        cursorShape: Qt.IBeamCursor
        acceptedButtons: Qt.LeftButton
        onPressed: (m) => { if (input.activeFocus) { m.accepted = false; root.engaged() } else input.forceActiveFocus() }   // 最初の押下は全選択のまま入力へ
    }

    UiText {
        visible: root.hint.length > 0
        anchors.top: parent.bottom
        anchors.topMargin: 4
        anchors.left: parent.left
        text: root.hint
        role: "caption"
        color: root.hintDanger ? Theme.danger : Theme.textMuted
    }
}
