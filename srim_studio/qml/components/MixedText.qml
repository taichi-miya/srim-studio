import QtQuick
import Theme

// 日本語・数字・化学式がまざった 1 行（例「3 MeV Si → Al2O3」「30,000 個」「Konobeyev 2017 Table 4」）。
// - 数字のかたまりは数字用の書体（等幅数字）、それ以外は本文の書体。基線をそろえて並べる。
// - 英字か ")" のすぐ後の数字は化学式の下付き（Al₂O₃）。underscores: true のときだけ「_」のあとも下付き（E_d、N_A）。書体に下付き数字が無くても、同じ書体のまま小さく下げて描く。
// - 1 つの Text の中で書体をまたがないので、日本語が数字用の書体に落ちて別の書体で描かれることがない。
Item {
    id: root
    property string text: ""
    property string role: "body"
    property bool muted: false
    property bool medium: false
    property bool numeric: false          // 全部を数字用の書体で（式など）
    property bool underscores: false      // true なら「_」のあとを下付きにする。固定の見出し・記号（E_d、h_max）だけが付ける。名前・題・フォルダ名などのデータは文字どおり
    property bool formulas: true          // false なら下付きにしない（「F82H」のような化学式でない名前）
    property real maxWidth: 0             // 0 以外ならこの幅に収まるよう右を「…」で省く
    property color color: muted ? Theme.textMuted : Theme.text

    readonly property var _size: ({ "caption": Theme.caption, "body": Theme.body, "bodyStrong": Theme.bodyStrong,
                                    "title": Theme.title, "heading": Theme.heading, "display": Theme.display })
    readonly property int size: _size[role]
    readonly property int subSize: Math.max(10, Math.round(size * 0.72))   // 12 px の行でも読める下限
    readonly property int weight: (role === "bodyStrong" || role === "title" || role === "heading")
                                  ? Theme.weightStrong : (medium ? Theme.weightMedium : Theme.weightRegular)
    readonly property int numWeight: weight >= Theme.weightStrong ? Theme.weightMedium : weight

    readonly property var symbols: ("H He Li Be B C N O F Ne Na Mg Al Si P S Cl Ar K Ca Sc Ti V Cr Mn Fe Co Ni Cu Zn Ga Ge As Se Br Kr "
        + "Rb Sr Y Zr Nb Mo Tc Ru Rh Pd Ag Cd In Sn Sb Te I Xe Cs Ba La Ce Pr Nd Pm Sm Eu Gd Tb Dy Ho Er Tm Yb Lu Hf Ta W Re Os Ir Pt "
        + "Au Hg Tl Pb Bi Po At Rn Fr Ra Ac Th Pa U Np Pu Am Cm Bk Cf Es Fm Md No Lr").split(" ")
    // 「Al2O3」「Ca(OH)2」のように、全部が実在の元素記号と数字でできた語か（「cm3」「F82H」の誤判定を避けるため語単位で見る）
    function isFormulaWord(w) {
        var re = /[A-Z][a-z]?|\d+(?:\.\d+)?|[()]/y;
        var i = 0, sawEl = false, m;
        if (w.length === 0) return false;
        while (i < w.length) {
            re.lastIndex = i;
            m = re.exec(w);
            if (m === null) return false;
            if (/^[A-Z]/.test(m[0])) {
                if (symbols.indexOf(m[0]) < 0) return false;
                sawEl = true;
            }
            i = re.lastIndex;
        }
        return sawEl;
    }
    readonly property string shown: maxWidth > 0 ? fmT.elidedText(text, Qt.ElideRight, maxWidth) : text

    function inFormulaWord(s, at) {
        var a = at, b = at;
        while (a > 0 && /[A-Za-z0-9().]/.test(s.charAt(a - 1))) a--;
        while (b < s.length && /[A-Za-z0-9().]/.test(s.charAt(b))) b++;
        return isFormulaWord(s.substring(a, b).replace(/\.$/, ""));
    }

    function runs(s) {
        // 種類: "t" 本文、"n" 数字、"s" 下付き
        if (root.numeric) return [{ "t": s, "k": "n" }];   // ファイル名や式：下付きにしない
        var out = [];
        // 数字のかたまり、または「_」のあとの下付き（E_d → E と下付きの d、N_A → N と下付きの A）
        var re = root.underscores ? /(\d[\d,.:\/]*(?:[–-]\d[\d,.:\/]*)*)|_([A-Za-z0-9]+)/g : /(\d[\d,.:\/]*(?:[–-]\d[\d,.:\/]*)*)/g;   // 0.10–0.60、2026-09-28 も 1 つの数字のかたまり
        var last = 0, m;
        function pushText(t) { if (t.length) out.push({ "t": t, "k": "t" }); }
        while ((m = re.exec(s)) !== null) {
            pushText(s.substring(last, m.index));
            if (m[2] !== undefined) {
                out.push({ "t": m[2], "k": "s" });
            } else {
                var prev = m.index > 0 ? s.charAt(m.index - 1) : "";
                var isSub = root.formulas && /[A-Za-z\)]/.test(prev) && /^\d+(\.\d+)?$/.test(m[1]) && root.inFormulaWord(s, m.index);
                out.push({ "t": m[1], "k": isSub ? "s" : "n" });
            }
            last = re.lastIndex;
        }
        pushText(s.substring(last));
        return out;
    }

    FontMetrics { id: fmT; font.family: Theme.fontSans; font.pixelSize: root.size; font.weight: root.weight }
    FontMetrics { id: fmN; font.family: Theme.fontNum; font.pixelSize: root.size; font.weight: root.numWeight }
    FontMetrics { id: fmS; font.family: Theme.fontSans; font.pixelSize: root.subSize; font.weight: root.weight }
    readonly property real asc: Math.max(fmT.ascent, fmN.ascent)

    clip: maxWidth > 0
    implicitWidth: maxWidth > 0 ? Math.min(row.implicitWidth, maxWidth) : row.implicitWidth
    implicitHeight: Math.ceil(asc + Math.max(fmT.descent, fmN.descent) + size * 0.12)
    baselineOffset: Math.round(asc)

    Row {
        id: row
        Repeater {
            model: root.runs(root.shown)
            Text {
                required property var modelData
                readonly property bool isNum: modelData.k === "n"
                readonly property bool isSub: modelData.k === "s"
                text: modelData.t
                color: root.color
                font.family: isNum ? Theme.fontNum : Theme.fontSans
                font.pixelSize: isSub ? root.subSize : root.size
                font.weight: isNum ? root.numWeight : root.weight
                font.features: isNum ? Theme.numFeatures : ({})
                topPadding: Math.round(root.asc - (isNum ? fmN.ascent : isSub ? fmS.ascent - root.size * 0.2 : fmT.ascent))
                textFormat: Text.PlainText
                renderType: Text.QtRendering
            }
        }
    }
}
