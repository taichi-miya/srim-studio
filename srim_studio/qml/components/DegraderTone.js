.pragma library
// ディグレーダーの種類の塗り分け（色は増やさない：text の透明度の段・斜線・枠だけ）。リング・帯・表の見本で共通。
// 穴＝塗らない（枠だけ）／箔＝箔の順に濃くなる灰色／遮蔽＝濃い灰色＋斜線／未割り当て＝点線の枠。

function foilRank(entries, i) {
    var k = 0;
    for (var j = 0; j < i && j < entries.length; j++) if (entries[j].kind === "foil") k++;
    return k;
}

// { a: 塗りの濃さ（text の透明度）, hatch: 斜線, outline: 枠だけ }
function tone(entries, i) {
    if (i === null || i === undefined || i < 0 || i >= entries.length) return { "a": 0, "hatch": false, "outline": true, "unassigned": true };
    var e = entries[i];
    if (e.kind === "open") return { "a": 0, "hatch": false, "outline": true, "unassigned": false };
    if (e.kind === "shield") return { "a": 0.30, "hatch": true, "outline": false, "unassigned": false };
    return { "a": Math.min(0.42, 0.09 + 0.08 * foilRank(entries, i)), "hatch": false, "outline": false, "unassigned": false };
}

// 扇形・帯の中に書く短い名前（穴・厚さの数・遮蔽の材料）。穴と遮蔽の略号は呼ぶ側が言語に合わせて渡す（この部品は辞書を持たない）
function shortName(e, openText, shieldText) {
    if (!e) return "";
    if (e.kind === "open") return openText;
    if (e.kind === "shield") return e.formula ? e.formula : shieldText;
    return e.thicknessUm ? String(Number(Number(e.thicknessUm).toPrecision(3))) : (e.formula || "?");
}
