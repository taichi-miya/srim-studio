import QtQuick
import Theme
import components
import "Rich.js" as Rich

// 確認問題 1 問（設計 TM00_CS02 §5）。数値（単位は欄の右）・選ぶ（1 つ）・選ぶ（複数）。
// 〔答える〕で固まる（もう選べない）。選んだものが正解なら緑の塗りと ✓「正解」、まちがいなら赤の塗りと ✕「まちがい」、
// 正しい選択肢は緑の枠と「これが正解」（複数の問で選ばなかった正解は「これも正解」）。色だけに頼らず印と文字も出す。
// 数値の欄は整数・小数・指数・全角を受ける（読めないときだけ赤い一言で、固めない）。日本語入力の変換前の文字も答えに入れる。
// まちがえた問は、解説のあと組の最後に（選択肢の順を入れ替えて）もう一度出る（backend.tour が並べる）。
Column {
    id: root
    property var q: ({})
    readonly property string qid: q.qid || ""
    readonly property var parts: q.parts || []
    readonly property bool locked: q.locked === true
    property var picks: ({})          // 小問の番号 → 選んだ元の番号（複数なら配列）
    property var drafts: ({})         // 小問の番号 → 打ちかけの文字（ヒントで描き直しても欄に残す）
    spacing: Theme.space3
    width: 480

    function rich(s) { return Rich.html(s) }
    function answers() {
        var out = [];
        for (var i = 0; i < parts.length; i++) {
            var p = parts[i];
            if (p.type === "number" || p.type === "duration") {
                var f = fields.itemAt(i);
                out.push(f ? f.textValue() : "");
            } else if (p.type === "choice") {
                out.push(picks[i] !== undefined ? picks[i] : -1);
            } else {
                out.push(picks[i] !== undefined ? picks[i] : []);
            }
        }
        return out;
    }
    readonly property bool ready: {
        var dep = picks;
        for (var i = 0; i < parts.length; i++) {
            var p = parts[i];
            if (p.type === "choice" && picks[i] === undefined) return false;
            if (p.type === "multi" && (!picks[i] || picks[i].length === 0)) return false;
        }
        return true;
    }
    function submit() {
        if (locked) return;
        Qt.inputMethod.commit();          // 日本語入力の変換前の文字（下線つきの「１」）も答えに入れる（指摘 17）
        backend.tour.answer(qid, answers());
        Qt.callLater(function () { if (nextBtn.visible) nextBtn.forceActiveFocus() });
    }
    function pick(i, k, multi) {
        if (locked) return;
        var p = Object.assign({}, picks);
        if (multi) {
            var cur = (p[i] || []).slice();
            var at = cur.indexOf(k);
            if (at >= 0) cur.splice(at, 1); else cur.push(k);
            p[i] = cur;
        } else {
            p[i] = k;
        }
        picks = p;
    }
    readonly property string attempt: qid + ":" + (q.pos || 0)        // もう一度（同じ問の 2 回目）も、欄と選択を空から
    onAttemptChanged: { picks = ({}); drafts = ({}) }
    function focusFirst() {
        var f = fields.itemAt(0);
        if (f && f.isNum) f.focusField();
    }

    // 見出し：何問目か・もう一度・題
    Row {
        spacing: Theme.space2
        UiText { objectName: "quiz.counter"; text: (root.q.pos || 0) + " / " + (root.q.count || 0); role: "caption"; medium: true; numeric: true; anchors.verticalCenter: parent.verticalCenter }
        Tag { objectName: "quiz.retryTag"; visible: root.q.retry === true; text: i18n.t1("tour.quiz.retry_tag"); anchors.verticalCenter: parent.verticalCenter }
        UiText { objectName: "quiz.title"; text: root.q.qtitle || ""; role: "bodyStrong"; anchors.verticalCenter: parent.verticalCenter }
    }
    UiText {
        objectName: "quiz." + root.qid + ".prompt"
        width: root.width
        wrapMode: Text.Wrap
        textFormat: Text.RichText
        text: root.rich(root.q.prompt || "")
    }
    Repeater {
        id: fields
        model: root.parts
        Column {
            id: part
            required property var modelData
            required property int index
            readonly property bool isNum: modelData.type === "number" || modelData.type === "duration"
            readonly property bool judged: root.locked && modelData.ok !== null && modelData.ok !== undefined
            function textValue() {     // 欄の文字。変換を確定していない文字（preedit）があれば、カーソルの位置に足して読む
                var t = input.input.text, p = input.input.preeditText, at = input.input.cursorPosition;
                return p ? t.slice(0, at) + p + t.slice(at) : t;
            }
            function focusField() { input.input.forceActiveFocus() }
            width: root.width
            spacing: 6
            UiText {
                objectName: "quiz.part.label"
                visible: (part.modelData.label || "") !== ""
                width: parent.width
                wrapMode: Text.Wrap
                textFormat: Text.RichText
                text: root.rich(part.modelData.label || "")
                role: "caption"; medium: true
            }
            Row {
                visible: part.isNum
                spacing: Theme.space2
                TextField {
                    id: input
                    objectName: "quiz." + root.qid + "." + part.modelData.id + ".field"
                    width: 200
                    readOnly: root.locked
                    placeholder: part.modelData.type === "duration" ? i18n.t1("tour.quiz.example_duration") : i18n.t1("tour.quiz.example_number")
                    selectOnFocus: false
                    value: root.locked ? (part.modelData.given || "") : (root.drafts[part.index] || "")
                    border.width: part.judged ? 2 : Theme.lineWidth
                    border.color: part.judged ? (part.modelData.ok ? Theme.success : Theme.danger) : Theme.fieldBorder
                    onAccepted: root.submit()
                    Connections {
                        target: input.input
                        function onTextChanged() { if (!root.locked) root.drafts[part.index] = input.input.text }
                    }
                }
                UiText { id: unitText; objectName: "quiz.unit"; anchors.verticalCenter: parent.verticalCenter; text: part.modelData.unit || ""; muted: true }
                Row {
                    visible: part.judged
                    spacing: 4
                    anchors.verticalCenter: parent.verticalCenter
                    Icon { id: verdictIcon; name: part.modelData.ok ? "check" : "close"; color: part.modelData.ok ? Theme.success : Theme.danger; anchors.verticalCenter: parent.verticalCenter }
                    UiText {
                        objectName: "quiz." + root.qid + "." + part.modelData.id + ".verdict"
                        // 残りの幅に収まらない長い答え（English の単位など）だけ折り返す
                        width: Math.min(implicitWidth, Math.max(80, part.width - input.width - unitText.width - verdictIcon.width - 2 * Theme.space2 - 4))
                        wrapMode: Text.Wrap
                        text: part.modelData.ok ? i18n.t1("tour.quiz.correct") : i18n.t("tour.quiz.wrong_answer_is", {answer: part.modelData.answerText})
                        role: "caption"; medium: true
                        color: part.modelData.ok ? Theme.success : Theme.danger
                    }
                }
            }
            Repeater {
                model: part.isNum ? [] : part.modelData.options
                Rectangle {
                    id: opt
                    required property var modelData
                    required property int index
                    readonly property bool multi: part.modelData.type === "multi"
                    readonly property int orig: modelData.orig
                    readonly property bool on: multi ? (root.picks[part.index] || []).indexOf(orig) >= 0 : root.picks[part.index] === orig
                    readonly property string st: modelData.state || ""
                    objectName: "quiz." + root.qid + "." + part.modelData.id + ".opt." + orig
                    width: root.width
                    height: Math.max(36, optCol.implicitHeight + 12)
                    radius: Theme.radiusS
                    color: st === "right" ? Theme.alpha(Theme.success, 0.16) : st === "wrong" ? Theme.alpha(Theme.danger, 0.13)
                         : (!root.locked && on) ? Theme.selection : (!root.locked && oh.hovered ? Theme.hover : "transparent")
                    border.width: st === "missed" || st === "right" ? 2 : (st === "wrong" ? 2 : (on && !root.locked ? 1.5 : Theme.lineWidth))
                    border.color: st === "missed" || st === "right" ? Theme.success : st === "wrong" ? Theme.danger
                                : (on ? Theme.accent : Theme.line)
                    activeFocusOnTab: !root.locked
                    Accessible.role: multi ? Accessible.CheckBox : Accessible.RadioButton
                    Accessible.name: st === "right" ? i18n.t("tour.quiz.opt_right", {text: modelData.text}) : st === "wrong" ? i18n.t("tour.quiz.opt_wrong", {text: modelData.text})
                                    : st === "missed" ? i18n.t("tour.quiz.opt_missed", {text: modelData.text}) : modelData.text
                    Accessible.checked: on
                    Keys.onSpacePressed: root.pick(part.index, orig, multi)
                    Keys.onReturnPressed: root.pick(part.index, orig, multi)
                    Rectangle {      // ○／□（固まったら ✓・✕ に）
                        x: 10; anchors.verticalCenter: parent.verticalCenter
                        visible: opt.st === ""
                        width: 14; height: 14
                        radius: opt.multi ? 3 : 7
                        color: opt.on ? (root.locked ? Theme.textMuted : Theme.accent) : "transparent"
                        border.width: 1.5
                        border.color: opt.on ? (root.locked ? Theme.textMuted : Theme.accent) : Theme.fieldBorder
                    }
                    Icon {
                        x: 9; anchors.verticalCenter: parent.verticalCenter
                        visible: opt.st !== ""
                        name: opt.st === "wrong" ? "close" : "check"
                        color: opt.st === "wrong" ? Theme.danger : Theme.success
                        stroke: 2
                    }
                    Column {
                        id: optCol
                        x: 34; anchors.verticalCenter: parent.verticalCenter
                        width: parent.width - 44
                        UiText {
                            objectName: "quiz.option"
                            width: parent.width
                            wrapMode: Text.Wrap
                            textFormat: Text.RichText
                            text: root.rich(opt.modelData.text)
                            opacity: root.locked && opt.st === "" ? 0.7 : 1
                        }
                        UiText {
                            objectName: "quiz." + root.qid + "." + part.modelData.id + ".opt." + opt.orig + ".mark"
                            visible: opt.st !== ""
                            text: opt.st === "right" ? i18n.t1("tour.quiz.correct") : opt.st === "wrong" ? i18n.t1("tour.quiz.incorrect")
                                : (opt.multi ? i18n.t1("tour.quiz.mark_missed_multi") : i18n.t1("tour.quiz.mark_missed"))
                            role: "caption"; medium: true
                            color: opt.st === "wrong" ? Theme.danger : Theme.success
                        }
                    }
                    HoverHandler { id: oh; enabled: !root.locked }
                    TapHandler { enabled: !root.locked; onTapped: root.pick(part.index, opt.orig, opt.multi) }
                    FocusRing { visible: opt.activeFocus; targetRadius: opt.radius }
                }
            }
            UiText {      // 読めない数値・選んでいない（固めない）、または選んだまちがいへの返事
                objectName: "quiz." + root.qid + "." + part.modelData.id + ".feedback"
                visible: (part.modelData.error || "") !== "" || (root.locked && (part.modelData.feedback || "") !== "")
                width: parent.width
                wrapMode: Text.Wrap
                textFormat: Text.RichText
                text: root.rich(part.modelData.error || part.modelData.feedback || "")
                role: "caption"; color: part.modelData.error ? Theme.danger : Theme.text
            }
        }
    }
    Repeater {
        model: root.locked ? [] : (root.q.hints || [])
        UiText {
            required property string modelData
            required property int index
            objectName: "quiz." + root.qid + ".hint." + index
            width: root.width
            wrapMode: Text.Wrap
            textFormat: Text.RichText
            text: root.rich(i18n.t("tour.quiz.hint_n", {n: index + 1, text: modelData}))
            role: "caption"; muted: true
        }
    }
    // 解説（答えたあといつも）・解き方（数値の問）
    Rectangle {
        visible: root.locked
        objectName: "quiz." + root.qid + ".explain"
        width: root.width
        height: visible ? exCol.implicitHeight + 2 * Theme.space3 : 0
        radius: Theme.radiusS
        color: Theme.dark ? Theme.surface : Theme.bg
        Column {
            id: exCol
            x: Theme.space3; y: Theme.space3
            width: parent.width - 2 * Theme.space3
            spacing: 4
            Row {
                spacing: 6
                Icon { name: root.q.ok ? "check" : "close"; color: root.q.ok ? Theme.success : Theme.danger; anchors.verticalCenter: parent.verticalCenter }
                UiText {
                    objectName: "quiz.result"
                    text: root.q.ok ? i18n.t1("tour.quiz.result_ok") : i18n.t1("tour.quiz.result_ng")
                    role: "caption"; medium: true; color: root.q.ok ? Theme.success : Theme.danger
                    width: exCol.width - 24; wrapMode: Text.Wrap
                }
            }
            UiText { objectName: "quiz.solution"; visible: (root.q.solution || "") !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.RichText; text: root.rich(i18n.t("tour.quiz.solution", {text: root.q.solution || ""})); role: "caption" }
            UiText { objectName: "quiz.explainText"; visible: (root.q.explain || "") !== ""; width: parent.width; wrapMode: Text.Wrap; textFormat: Text.RichText; text: root.rich(root.q.explain || ""); role: "caption"; muted: true }
        }
    }
    Row {
        spacing: Theme.space2
        layoutDirection: Qt.RightToLeft
        width: root.width
        AppButton {
            id: submitBtn
            objectName: "quiz." + root.qid + ".submit"
            visible: !root.locked
            enabled: root.ready
            kind: "primary"; compact: true
            text: i18n.t1("tour.quiz.answer")
            onClicked: root.submit()
        }
        AppButton {
            id: nextBtn
            objectName: "quiz.next"
            visible: root.locked
            kind: "primary"; compact: true
            text: root.q.last ? i18n.t1("tour.quiz.finish") : (root.q.ok ? i18n.t1("tour.quiz.next_question") : i18n.t1("tour.quiz.next_retry"))
            keys: ["Enter"]
            onClicked: backend.tour.quizNext()
            Keys.onReturnPressed: backend.tour.quizNext()
            Keys.onEnterPressed: backend.tour.quizNext()
        }
        AppButton {
            objectName: "quiz." + root.qid + ".hint"
            visible: !root.locked && (root.q.hintsLeft || 0) > 0
            kind: "quiet"; compact: true
            text: (root.q.hints || []).length === 0 ? i18n.t1("tour.quiz.hint") : i18n.t1("tour.quiz.hint_more")
            onClicked: backend.tour.hint(root.qid)
        }
    }
}
