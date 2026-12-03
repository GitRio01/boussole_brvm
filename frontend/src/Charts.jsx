import React, { useRef, useState } from "react";
import { compact, nf, pct } from "./format.js";

const MONTHS = ["janv.", "févr.", "mars", "avr.", "mai", "juin", "juil.", "août", "sept.", "oct.", "nov.", "déc."];
const dayLabel = (ms) => { const d = new Date(ms); return `${d.getUTCDate()} ${MONTHS[d.getUTCMonth()]} ${d.getUTCFullYear()}`; };

function niceTicks(min, max, n = 4) {
  const raw = (max - min) / n, mag = 10 ** Math.floor(Math.log10(raw || 1));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => s >= raw) || mag * 10;
  const out = [];
  for (let v = Math.ceil(min / step) * step; v <= max + 1e-9; v += step) out.push(v);
  return out;
}

/** Barres horizontales cliquables (performance par secteur) avec une valeur de référence en pointillés. */
export function HBars({ rows, reference, refLabel, selected, onSelect }) {
  const W = 820, rowH = 38, lab = 210, right = 78, top = 8, bottom = 26, H = top + rows.length * rowH + bottom;
  const vals = rows.map((r) => r.value ?? 0).concat(reference != null ? [reference] : [], [0]);
  let lo = Math.min(...vals), hi = Math.max(...vals);
  const pad = (hi - lo) * 0.08 || 1; lo -= pad; hi += pad;
  const x = (v) => lab + ((v - lo) / (hi - lo)) * (W - lab - right);
  const ticks = niceTicks(lo, hi, 5);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="hbars" role="img" aria-label="Performance par secteur">
      {ticks.map((t) => (
        <g key={t}><line x1={x(t)} x2={x(t)} y1={top} y2={H - bottom} className="grid" />
          <text x={x(t)} y={H - 8} textAnchor="middle" className="axis">{nf(t, 0)} %</text></g>
      ))}
      <line x1={x(0)} x2={x(0)} y1={top} y2={H - bottom} className="zero" />
      {reference != null && (
        <g><line x1={x(reference)} x2={x(reference)} y1={top} y2={H - bottom} className="ref" />
          <text x={x(reference)} y={top + 10} textAnchor="middle" className="axis refl">{refLabel}</text></g>
      )}
      {rows.map((r, i) => {
        const y = top + i * rowH, v = r.value ?? 0, on = selected === r.id;
        const x0 = x(Math.min(0, v)), w = Math.max(2, Math.abs(x(v) - x(0)));
        return (
          <g key={r.id} className={`hrow ${on ? "on" : ""}`} onClick={() => onSelect?.(r.id)} tabIndex={0} role="button"
             onKeyDown={(e) => (e.key === "Enter" || e.key === " ") && onSelect?.(r.id)} aria-label={`${r.label} : ${pct(r.value)}`}>
            <rect x="0" y={y} width={W} height={rowH} className="hbg" />
            <text x="8" y={y + rowH / 2 + 5} className="hlabel">{r.label}</text>
            <rect x={x0} y={y + 8} width={w} height={rowH - 16} rx="4" className={v >= 0 ? "bar-up" : "bar-down"} />
            <text x={v >= 0 ? x(v) + 8 : x(v) - 8} y={y + rowH / 2 + 5} textAnchor={v >= 0 ? "start" : "end"} className="hval">{r.value == null ? "—" : pct(r.value)}</text>
          </g>
        );
      })}
    </svg>
  );
}

/** Valeur du portefeuille : passé rejoué + cône de marge à 90 % à droite de « aujourd'hui ». Survol = valeurs à la date. */
export function ConeChart({ history, cone, now }) {
  const W = 880, H = 380, P = { l: 70, r: 96, t: 18, b: 34 }, FUT = 0.26;
  const ref = useRef(null);
  const [hv, setHv] = useState(null);
  if (!history?.length) return null;
  const hist = history.map((p) => ({ t: Date.parse(p.date), v: p.value }));
  const fut = (cone || []).map((c) => ({ t: Date.parse(c.date), lo: c.lower, up: c.upper, h: c.horizon }));
  const t0 = hist[0].t, tn = hist[hist.length - 1].t, t1 = fut.length ? fut[fut.length - 1].t : tn + 1;
  const plotW = W - P.l - P.r, xSplit = P.l + plotW * (fut.length ? 1 - FUT : 1);
  const sx = (t) => (t <= tn ? P.l + ((t - t0) / (tn - t0 || 1)) * (xSplit - P.l) : xSplit + ((t - tn) / (t1 - tn || 1)) * (P.l + plotW - xSplit));
  const ys = hist.map((p) => p.v).concat(fut.flatMap((f) => [f.lo, f.up]));
  let lo = Math.min(...ys), hi = Math.max(...ys);
  const pad = (hi - lo) * 0.08 || hi * 0.05; lo -= pad; hi += pad;
  const sy = (v) => P.t + (1 - (v - lo) / (hi - lo)) * (H - P.t - P.b);
  const line = hist.map((p, i) => `${i ? "L" : "M"}${sx(p.t).toFixed(1)},${sy(p.v).toFixed(1)}`).join(" ");
  const area = `${line} L${sx(tn)},${H - P.b} L${sx(t0)},${H - P.b} Z`;
  const band = fut.length ? `M${sx(tn)},${sy(now)} ${fut.map((f) => `L${sx(f.t).toFixed(1)},${sy(f.up).toFixed(1)}`).join(" ")} ${[...fut].reverse().map((f) => `L${sx(f.t).toFixed(1)},${sy(f.lo).toFixed(1)}`).join(" ")} Z` : "";
  const span = (tn - t0) / (365.25 * 864e5);
  const xt = [], step = span > 2.2 ? 12 : span > 0.8 ? 3 : 1, d0 = new Date(t0);
  for (let d = new Date(Date.UTC(d0.getUTCFullYear(), step === 12 ? 0 : Math.floor(d0.getUTCMonth() / step) * step, 1)); d.getTime() <= tn;
       d = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + step, 1))) {
    if (d.getTime() >= t0) xt.push(d.getTime());
  }
  const tick = (t) => { const d = new Date(t); return span > 2.2 ? `${d.getUTCFullYear()}` : `${MONTHS[d.getUTCMonth()]} ${String(d.getUTCFullYear()).slice(2)}`; };
  const yt = niceTicks(lo, hi, 4);
  const last = fut[fut.length - 1];

  const onMove = (e) => {
    const r = ref.current.getBoundingClientRect(), vx = ((e.clientX - r.left) / r.width) * W;
    if (vx < P.l || vx > P.l + plotW) return setHv(null);
    if (vx <= xSplit || !fut.length) {
      let best = 0, bd = Infinity;
      hist.forEach((p, i) => { const d = Math.abs(sx(p.t) - vx); if (d < bd) { bd = d; best = i; } });
      setHv({ kind: "hist", x: sx(hist[best].t), p: hist[best] });
    } else {
      const k = (vx - xSplit) / (P.l + plotW - xSplit), pts = [{ t: tn, lo: now, up: now, h: 0 }, ...fut];
      const target = tn + k * (t1 - tn);
      let i = pts.findIndex((p) => p.t >= target); if (i < 1) i = pts.length - 1;
      const a = pts[i - 1], b = pts[i], f = (target - a.t) / (b.t - a.t || 1);
      setHv({ kind: "fut", x: vx, t: target, lo: a.lo + (b.lo - a.lo) * f, up: a.up + (b.up - a.up) * f });
    }
  };
  const tip = hv && (hv.kind === "hist"
    ? [dayLabel(hv.p.t), `${nf(hv.p.v)} FCFA`]
    : [dayLabel(hv.t), `${nf(hv.lo)} – ${nf(hv.up)} FCFA`, `${pct((hv.lo / now - 1) * 100)} / ${pct((hv.up / now - 1) * 100)}`]);
  const tw = 196, tx = hv ? Math.min(Math.max(hv.x + 12, P.l), W - tw - 4) : 0;
  return (
    <svg ref={ref} viewBox={`0 0 ${W} ${H}`} className="cone" role="img" aria-label="Valeur du portefeuille, passé et marge à 90 %"
         onMouseMove={onMove} onMouseLeave={() => setHv(null)}>
      {yt.map((v) => (<g key={v}><line x1={P.l} x2={W - P.r} y1={sy(v)} y2={sy(v)} className="grid" />
        <text x={P.l - 8} y={sy(v) + 4} textAnchor="end" className="axis">{compact(v, 1)}</text></g>))}
      {xt.map((t) => (<g key={t}><line x1={sx(t)} x2={sx(t)} y1={H - P.b} y2={H - P.b + 4} className="grid" />
        <text x={sx(t)} y={H - 12} textAnchor="middle" className="axis">{tick(t)}</text></g>))}
      <path d={area} className="cone-area" />
      <path d={line} className="cone-line" />
      {fut.length > 0 && (
        <>
          <line x1={xSplit} x2={xSplit} y1={P.t} y2={H - P.b} className="today" />
          <text x={xSplit + 6} y={P.t + 10} className="axis">Aujourd'hui</text>
          <path d={band} className="cone-band" />
          <line x1={xSplit} x2={sx(t1)} y1={sy(now)} y2={sy(now)} className="cone-center" />
          <circle cx={xSplit} cy={sy(now)} r="4.5" className="cone-dot" />
          <text x={sx(t1) + 8} y={sy(last.up) + 4} className="cone-end up">{compact(last.up, 2)}</text>
          <text x={sx(t1) + 8} y={sy(now) + 4} className="cone-end">{compact(now, 2)}</text>
          <text x={sx(t1) + 8} y={sy(last.lo) + 4} className="cone-end down">{compact(last.lo, 2)}</text>
        </>
      )}
      {hv && (
        <g pointerEvents="none">
          <line x1={hv.x} x2={hv.x} y1={P.t} y2={H - P.b} className="cone-cross" />
          <g transform={`translate(${tx},${P.t + 6})`}>
            <rect width={tw} height={tip.length * 18 + 10} rx="8" className="cone-tip" />
            {tip.map((s, i) => <text key={i} x="10" y={20 + i * 18} className={i === 0 ? "tip-d" : "tip-v"}>{s}</text>)}
          </g>
        </g>
      )}
    </svg>
  );
}
