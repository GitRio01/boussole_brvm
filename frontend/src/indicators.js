/** Indicateurs techniques calculés dans le navigateur (mêmes définitions que app/features/technical.py :
 *  RSI de Wilder, EMA non ajustée, Bollinger à écart-type d'échantillon). Les tableaux renvoyés ont la longueur de l'entrée,
 *  avec null tant que la fenêtre n'est pas remplie. */

export function sma(v, n) {
  const out = new Array(v.length).fill(null);
  let sum = 0;
  for (let i = 0; i < v.length; i++) {
    sum += v[i];
    if (i >= n) sum -= v[i - n];
    if (i >= n - 1) out[i] = sum / n;
  }
  return out;
}

export function ema(v, n, minPeriods = n) {
  const out = new Array(v.length).fill(null), a = 2 / (n + 1);
  let prev = null;
  for (let i = 0; i < v.length; i++) {
    prev = prev == null ? v[i] : a * v[i] + (1 - a) * prev;
    if (i >= minPeriods - 1) out[i] = prev;
  }
  return out;
}

export function bollinger(v, n = 20, k = 2) {
  const mid = sma(v, n);
  const upper = mid.map(() => null), lower = mid.map(() => null);
  for (let i = n - 1; i < v.length; i++) {
    let s = 0;
    for (let j = i - n + 1; j <= i; j++) s += (v[j] - mid[i]) ** 2;
    const sd = Math.sqrt(s / (n - 1));
    upper[i] = mid[i] + k * sd; lower[i] = mid[i] - k * sd;
  }
  return { mid, upper, lower };
}

export function rsi(v, n = 14) {
  const out = new Array(v.length).fill(null), a = 1 / n;
  let g = null, l = null;
  for (let i = 1; i < v.length; i++) {
    const d = v[i] - v[i - 1], up = Math.max(d, 0), dn = Math.max(-d, 0);
    g = g == null ? up : a * up + (1 - a) * g;
    l = l == null ? dn : a * dn + (1 - a) * l;
    if (i >= n) out[i] = l === 0 ? 100 : 100 - 100 / (1 + g / l);
  }
  return out;
}

export function macd(v, fast = 12, slow = 26, signal = 9) {
  const f = ema(v, fast), s = ema(v, slow);
  const line = v.map((_, i) => (f[i] == null || s[i] == null ? null : f[i] - s[i]));
  // la ligne de signal est une EMA de la ligne MACD, calculée à partir de sa première valeur définie
  const first = line.findIndex((x) => x != null);
  const sig = new Array(v.length).fill(null);
  if (first >= 0) {
    const e = ema(line.slice(first), signal);
    e.forEach((x, i) => { sig[first + i] = x; });
  }
  const hist = line.map((x, i) => (x == null || sig[i] == null ? null : x - sig[i]));
  return { line, signal: sig, hist };
}

/** Tous les indicateurs d'un coup, à partir des lignes d'historique {close, volume,...}. */
export function computeIndicators(rows) {
  const close = rows.map((r) => r.close);
  return {
    close, sma20: sma(close, 20), sma50: sma(close, 50), sma200: sma(close, 200),
    ema12: ema(close, 12), ema26: ema(close, 26),
    bb: bollinger(close, 20, 2), rsi14: rsi(close, 14), macd: macd(close),
  };
}
