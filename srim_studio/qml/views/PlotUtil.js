.pragma library

// 目盛りがすべて割り切れる最小の小数桁数（1〜4）。0.25 刻みなら 2 桁
function decimals(ticks) {
    for (var d = 1; d < 4; d++) {
        var ok = true, f = Math.pow(10, d);
        for (var i = 0; i < (ticks ? ticks.length : 0); i++)
            if (Math.abs(ticks[i] * f - Math.round(ticks[i] * f)) > 1e-6 * Math.max(1, f)) ok = false;
        if (ok) return d;
    }
    return 4;
}
