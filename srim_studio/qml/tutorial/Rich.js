.pragma library

// チュートリアルの文を RichText にする（StyledText は上付き・下付きを描かない）：「10^16」「Si^2+」→ 上付き、「R_p」「E_d」→ 下付き、改行 → <br>。
// 書体に上付き・下付きの数字が無くても、同じ書体のまま小さく上げ下げして描く（Unicode の上付き文字は使わない）。
function html(s) {
    var t = String(s === undefined || s === null ? "" : s);
    t = t.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
    t = t.replace(/\^\{([^}]*)\}/g, "<sup>$1</sup>");
    t = t.replace(/\^([+-]?\d+[+-]?|[+-])/g, "<sup>$1</sup>");
    t = t.replace(/([A-Za-zΔ])_([A-Za-z0-9]+)/g, "$1<sub>$2</sub>");
    t = t.replace(/\n/g, "<br>");
    return t;
}
