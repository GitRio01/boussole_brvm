import React, { useEffect, useMemo, useRef, useState } from "react";
import { CandlestickSeries, HistogramSeries, LineSeries, LineStyle, createChart, createSeriesMarkers } from "lightweight-charts";
import { computeIndicators } from "./indicators.js";
import { TipBody } from "./Tip.jsx";

export const EVENT_STYLE = {
  ag: { color: "#c2410c", label: "Convocation / résolutions d'AG", text: "AG" },
  dividende: { color: "#15803d", label: "Avis de dividende", text: "Div" },
  split: { color: "#6d28d9", label: "Fractionnement", text: "Split" },
  document: { color: "#7c8a84", label: "Autre publication", text: "" },
};
const C = { up: "#0B7A5A", down: "#B3400A", fg: "#14201C", muted: "#5B6660", grid: "#EEECE4", accent: "#0B7A5A",
  sma20: "#E0912B", sma50: "#2b5fa8", sma200: "#7c3aed", ema12: "#0f9d8a", ema26: "#b45309", bb: "#a08c78" };
const RANGES = [{ k: "1j", label: "1 jour", d: 1 }, { k: "3j", label: "3 jours", d: 3 }, { k: "1s", label: "1 semaine", d: 7 },
  { k: "1m", label: "1 mois", d: 31 }, { k: "3m", label: "3 mois", d: 92 }, { k: "6m", label: "6 mois", d: 183 }, { k: "1a", label: "1 an", d: 365 },
  { k: "3a", label: "3 ans", d: 1095 }, { k: "5a", label: "5 ans", d: 1826 }, { k: "tout", label: "Tout", d: null }];
const DEFAULTS = { type: "candle", sma20: true, sma50: true, sma200: false, ema12: false, ema26: false, bb: false, volume: true,
  rsi: false, macd: false, events: true, forecast: true };
// Une couleur par indicateur : celle de sa courbe (version un peu plus sombre quand le blanc doit rester lisible sur la pastille allumée).
const PILL = { sma20: "#B86E0A", sma50: "#2b5fa8", sma200: "#7c3aed", ema12: "#0b8576", ema26: "#92400e", bb: "#8a6f55", volume: "#475569", rsi: "#db2777",
  macd: "#0369a1", events: "#c2410c", forecast: "#0B7A5A" };
const TOGGLES = [["sma20", "MM 20"], ["sma50", "MM 50"], ["sma200", "MM 200"], ["ema12", "EMA 12", "ema"], ["ema26", "EMA 26", "ema"],
  ["bb", "Bollinger"], ["volume", "Volume"], ["rsi", "RSI"], ["macd", "MACD"], ["events", "Repères"], ["forecast", "Prévision"]];

const num = (v, d = 2) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: v < 100 ? d : 0 }).format(v));
const addDays = (iso, n) => { const d = new Date(`${iso}T00:00:00Z`); d.setUTCDate(d.getUTCDate() + n); return d.toISOString().slice(0, 10); };

/** Barres OHLC : les cours manquants retombent sur la clôture ; on repère les séances « plates » (O=H=L=C). */
export function toBars(history) {
  return history.map((p) => {
    const o = p.open ?? p.close, c = p.close;
    return { time: p.session_date, open: o, close: c, high: Math.max(p.high ?? c, o, c), low: Math.min(p.low ?? c, o, c), volume: p.volume };
  });
}

/** Graphique interactif (zoom à la molette, déplacement, réticule), bougies ou ligne, indicateurs, prévision, repères. */
export default function PriceChart({ history, forecast, events = [], horizon, onHorizon, horizons }) {
  const box = useRef(null);
  const [opt, setOpt] = useState(DEFAULTS);
  const [range, setRange] = useState("6m");
  const [legend, setLegend] = useState(null);
  const vue = useRef(null);   // fenêtre visible : conservée quand une mise à jour du direct reconstruit le graphique
  const bars = useMemo(() => toBars(history), [history]);
  const ind = useMemo(() => computeIndicators(bars), [bars]);
  const flat = useMemo(() => {
    const last = bars.slice(-120);
    return last.length ? last.filter((b) => b.open === b.high && b.high === b.low && b.low === b.close).length / last.length : 0;
  }, [bars]);
  const set = (k) => setOpt((o) => ({ ...o, [k]: !o[k] }));

  useEffect(() => {
    if (!box.current || !bars.length) return undefined;
    const panes = 1 + (opt.rsi ? 1 : 0) + (opt.macd ? 1 : 0);
    const height = 430 + (panes - 1) * 140;   // hauteur totale : le graphique principal garde ~400 px, chaque sous-panneau ~140 px
    box.current.style.height = `${height}px`;
    const chart = createChart(box.current, {
      height, width: box.current.clientWidth,
      layout: { background: { color: "#ffffff" }, textColor: C.muted, fontFamily: "Inter, Segoe UI, system-ui, sans-serif", panes: { separatorColor: "#E6E4DA" } },
      grid: { vertLines: { color: C.grid }, horzLines: { color: C.grid } },
      rightPriceScale: { borderColor: "#E6E4DA" }, timeScale: { borderColor: "#E6E4DA", rightOffset: 4 },
      crosshair: { mode: 0 },
    });
    const t = bars.map((b) => b.time);
    const pts = (arr) => arr.map((v, i) => (v == null ? null : { time: t[i], value: v })).filter(Boolean);
    const line = (data, color, extra = {}, paneIndex = 0) => {
      const s = chart.addSeries(LineSeries, { color, lineWidth: 2, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...extra }, paneIndex);
      s.setData(data); return s;
    };
    const main = opt.type === "candle"
      ? chart.addSeries(CandlestickSeries, { upColor: C.up, downColor: C.down, borderUpColor: C.up, borderDownColor: C.down, wickUpColor: C.up, wickDownColor: C.down })
      : chart.addSeries(LineSeries, { color: C.fg, lineWidth: 2 });
    main.setData(opt.type === "candle" ? bars.map(({ time, open, high, low, close }) => ({ time, open, high, low, close }))
      : bars.map((b) => ({ time: b.time, value: b.close })));

    if (opt.volume) {
      const v = chart.addSeries(HistogramSeries, { priceFormat: { type: "volume" }, priceScaleId: "vol", priceLineVisible: false, lastValueVisible: false });
      v.priceScale().applyOptions({ scaleMargins: { top: 0.82, bottom: 0 } });
      v.setData(bars.map((b, i) => ({ time: b.time, value: b.volume, color: i && b.close < bars[i - 1].close ? "rgba(179,64,10,.28)" : "rgba(11,122,90,.28)" })));
    }
    const overlays = [["sma20", ind.sma20, C.sma20], ["sma50", ind.sma50, C.sma50], ["sma200", ind.sma200, C.sma200],
      ["ema12", ind.ema12, C.ema12], ["ema26", ind.ema26, C.ema26]];
    overlays.forEach(([k, arr, color]) => opt[k] && line(pts(arr), color, { lineWidth: 1.5 }));
    if (opt.bb) {
      line(pts(ind.bb.upper), C.bb, { lineWidth: 1, lineStyle: LineStyle.Dashed });
      line(pts(ind.bb.lower), C.bb, { lineWidth: 1, lineStyle: LineStyle.Dashed });
    }
    let pane = 1;
    if (opt.rsi) {
      const r = chart.addSeries(LineSeries, { color: PILL.rsi, lineWidth: 2, priceLineVisible: false, lastValueVisible: true }, pane);
      r.setData(pts(ind.rsi14));
      [70, 30].forEach((lv) => r.createPriceLine({ price: lv, color: lv === 70 ? C.down : C.up, lineStyle: LineStyle.Dashed, lineWidth: 1, axisLabelVisible: true, title: "" }));
      pane += 1;
    }
    if (opt.macd) {
      const h = chart.addSeries(HistogramSeries, { priceLineVisible: false, lastValueVisible: false }, pane);
      h.setData(ind.macd.hist.map((v, i) => (v == null ? null : { time: t[i], value: v, color: v >= 0 ? "rgba(11,122,90,.55)" : "rgba(179,64,10,.55)" })).filter(Boolean));
      line(pts(ind.macd.line), PILL.macd, { lineWidth: 1.5 }, pane);
      line(pts(ind.macd.signal), C.accent, { lineWidth: 1.5 }, pane);
    }
    // Prévision : valeur centrale et bornes à 90 % entre la dernière séance et la date cible.
    let end = t[t.length - 1];
    if (opt.forecast && forecast) {
      end = forecast.target_date;
      const seg = (v, color, style, w) => chart.addSeries(LineSeries, { color, lineStyle: style, lineWidth: w, priceLineVisible: false,
        lastValueVisible: false, crosshairMarkerVisible: false }).setData([{ time: forecast.last_date, value: forecast.last_close }, { time: forecast.target_date, value: v }]);
      seg(forecast.upper_90, C.accent, LineStyle.Dotted, 2);
      seg(forecast.lower_90, C.accent, LineStyle.Dotted, 2);
      seg(forecast.predicted_close, C.accent, LineStyle.Dashed, 2);
    }
    // Repères d'événements : sur la première séance à la date de l'événement ou après.
    const byTime = new Map();
    if (opt.events) {
      const markers = [];
      events.forEach((e) => {
        const bar = bars.find((b) => b.time >= e.date);
        if (!bar || e.date > t[t.length - 1]) return;
        const st = EVENT_STYLE[e.kind] || EVENT_STYLE.document;
        markers.push({ time: bar.time, position: "belowBar", shape: "circle", color: st.color, text: st.text });
        byTime.set(bar.time, [...(byTime.get(bar.time) || []), e]);
      });
      markers.sort((a, b) => (a.time < b.time ? -1 : 1));
      createSeriesMarkers(main, markers);
    }
    chart.subscribeCrosshairMove((p) => {
      const key = p.time;
      const i = key ? t.indexOf(key) : -1;
      if (i < 0) { setLegend(null); return; }
      const b = bars[i];
      setLegend({ time: key, b, prev: i ? bars[i - 1].close : null, sma20: ind.sma20[i], sma50: ind.sma50[i], sma200: ind.sma200[i],
        rsi: ind.rsi14[i], macd: ind.macd.line[i], signal: ind.macd.signal[i], events: byTime.get(key) || [] });
    });
    const r = RANGES.find((x) => x.k === range);
    if (vue.current?.k === range && vue.current.vr) { try { chart.timeScale().setVisibleRange(vue.current.vr); } catch { /* fenêtre invalide : on garde le défaut */ } }
    else if (r?.d) chart.timeScale().setVisibleRange({ from: addDays(t[t.length - 1], -r.d), to: addDays(end, 3) });
    else chart.timeScale().fitContent();
    chart.timeScale().subscribeVisibleTimeRangeChange((vr) => { if (vr) vue.current = { k: range, vr }; });
    const place = () => {   // proportions : le graphique principal pèse 3 fois un sous-panneau (RSI, MACD)
      const ps = chart.panes();
      if (ps.length > 1) ps.forEach((pn, i) => pn.setStretchFactor(i === 0 ? 3 : 1));
    };
    place();
    const timers = [setTimeout(place, 0), setTimeout(place, 120)];   // la mise en page interne s'achève après le premier rendu
    // largeur suivie à la main (autoSize redistribue la hauteur des sous-panneaux et écrase les tailles ci-dessus)
    const ro = new ResizeObserver(() => { chart.resize(box.current.clientWidth, height); place(); });
    ro.observe(box.current);
    return () => { timers.forEach(clearTimeout); ro.disconnect(); chart.remove(); };
  }, [bars, ind, opt, range, forecast, events]);

  const l = legend ?? (bars.length ? { time: bars[bars.length - 1].time, b: bars[bars.length - 1], prev: bars.length > 1 ? bars[bars.length - 2].close : null,
    sma20: ind.sma20.at(-1), sma50: ind.sma50.at(-1), sma200: ind.sma200.at(-1), rsi: ind.rsi14.at(-1), macd: ind.macd.line.at(-1),
    signal: ind.macd.signal.at(-1), events: [] } : null);
  const chg = l?.prev ? (l.b.close / l.prev - 1) * 100 : null;
  if (!history?.length) return <p className="muted">Pas d'historique.</p>;
  return (
    <div className="pc">
      <div className="pc-bar noprint">
        <label className="pick">Graphique
          <select value={opt.type} onChange={(e) => setOpt((o) => ({ ...o, type: e.target.value }))} title="Une bougie résume une séance : ouverture, plus haut, plus bas, clôture. Verte = clôture au-dessus de l'ouverture, rouge = en dessous.">
            <option value="candle">Bougies</option><option value="line">Ligne</option>
          </select>
        </label>
        <label className="pick">Période affichée
          <select value={range} onChange={(e) => setRange(e.target.value)}>
            {RANGES.map((r) => <option key={r.k} value={r.k}>{r.label}</option>)}
          </select>
        </label>
        {horizons && (
          <label className="pick">Horizon de la prévision
            <select value={horizon} onChange={(e) => onHorizon(Number(e.target.value))}>
              {horizons.map((h) => <option key={h} value={h}>{h} séance{h > 1 ? "s" : ""}</option>)}
            </select>
          </label>
        )}
      </div>
      <div className="pc-toggles noprint" role="group" aria-label="Indicateurs">
        {TOGGLES.map(([k, label, gk], i) => (
          <span key={k} className={`tip tip-wrap ${i >= 7 ? "tip-right" : ""}`}>
            <label className={`pill pill-c ${opt[k] ? "on" : ""}`} style={{ "--c": PILL[k] }}><input type="checkbox" checked={opt[k]} onChange={() => set(k)} />{label}</label>
            <TipBody id={gk || k} />
          </span>
        ))}
        <span className="muted small tip-hint">Survolez un indicateur pour lire son explication.</span>
      </div>
      {l && (
        <div className="pc-legend" aria-live="off">
          <strong>{l.time}</strong>
          <span>Ouv {num(l.b.open)}</span><span>Haut {num(l.b.high)}</span><span>Bas {num(l.b.low)}</span>
          <span>Clôt <b>{num(l.b.close)}</b></span>
          {chg != null && <span className={chg > 0 ? "up" : chg < 0 ? "down" : "muted"}>{chg > 0 ? "+" : ""}{num(chg)} %</span>}
          <span>Vol {num(l.b.volume, 0)}</span>
          {opt.sma20 && <span style={{ color: C.sma20 }}>MM20 {num(l.sma20)}</span>}
          {opt.sma50 && <span style={{ color: C.sma50 }}>MM50 {num(l.sma50)}</span>}
          {opt.sma200 && <span style={{ color: C.sma200 }}>MM200 {num(l.sma200)}</span>}
          {opt.rsi && <span style={{ color: PILL.rsi }}>RSI {num(l.rsi, 1)}</span>}
          {opt.macd && <span>MACD {num(l.macd)} / sig. {num(l.signal)}</span>}
          {l.events.map((e, i) => <span key={i} className="ev" style={{ borderColor: EVENT_STYLE[e.kind]?.color }}>{EVENT_STYLE[e.kind]?.label} : {e.label}</span>)}
        </div>
      )}
      <div ref={box} className="pc-box" role="img" aria-label="Graphique interactif des cours : molette pour zoomer, glisser pour se déplacer" />
      {flat > 0.6 && opt.type === "candle" && (
        <p className="muted small">Pour ce titre, {Math.round(flat * 100)} % des séances récentes ont ouverture, plus-haut, plus-bas et clôture identiques
          (peu d'échanges) : les bougies sont souvent plates, la vue « Ligne » est plus lisible.</p>
      )}
    </div>
  );
}
