import React, { useEffect, useState } from "react";
import { api } from "./api.js";

const f = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));

/** Évolution du cours pendant la séance (instantanés enregistrés toutes les 30 s environ, uniquement quand le cours bouge). */
export default function Seance({ ticker }) {
  const [d, setD] = useState(null);
  useEffect(() => {
    let on = true, timer;
    setD(null);
    const tick = () => api.intraday(ticker).then((x) => on && setD(x)).catch(() => {}).finally(() => {
      if (on) timer = setTimeout(tick, document.hidden ? 120000 : 30000);
    });
    tick();
    return () => { on = false; clearTimeout(timer); };
  }, [ticker]);
  const pts = d?.points || [];
  if (pts.length < 2) return null;
  const W = 760, H = 200, P = { l: 56, r: 12, t: 16, b: 28 };
  const t0 = new Date(pts[0].t).getTime(), t1 = new Date(pts[pts.length - 1].t).getTime() || t0 + 1;
  const vals = pts.map((p) => p.last), lo = Math.min(...vals), hi = Math.max(...vals), pad = (hi - lo) * 0.1 || hi * 0.01;
  const x = (t) => P.l + ((new Date(t).getTime() - t0) / Math.max(t1 - t0, 1)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - (v - (lo - pad)) / (hi - lo + 2 * pad)) * (H - P.t - P.b);
  const line = pts.map((p, i) => `${i ? "L" : "M"}${x(p.t)},${y(p.last)}`).join(" ");
  const last = pts[pts.length - 1], first = pts[0];
  const hh = (t) => new Date(t).toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const up = last.last >= first.last;
  const jour = new Date(`${d.date}T00:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long" });
  const ancien = d.date < new Date().toISOString().slice(0, 10);   // les points ne sont pas d'aujourd'hui : le titre n'a pas encore coté (ou le relevé ne tourne pas)
  return (
    <div className="seance">
      <h3>{ancien ? "Dernière séance en direct" : "Évolution en séance"} <small className="muted">{jour}</small></h3>
      {ancien && <p className="badge-warn">Aucune cotation enregistrée aujourd'hui pour ce titre : le graphique montre la séance du {jour}.</p>}
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Cours pendant la séance">
        {[lo, (lo + hi) / 2, hi].map((k) => (
          <g key={k}><line x1={P.l} x2={W - P.r} y1={y(k)} y2={y(k)} className="grid" /><text x={P.l - 8} y={y(k) + 4} textAnchor="end" className="axis">{f(k, 0)}</text></g>
        ))}
        <path d={line} fill="none" stroke={up ? "var(--up)" : "var(--down)"} strokeWidth="2" strokeLinejoin="round" />
        {pts.map((p) => <circle key={p.t} cx={x(p.t)} cy={y(p.last)} r="2.5" fill={up ? "var(--up)" : "var(--down)"}><title>{`${hh(p.t)} — ${f(p.last, 2)} FCFA`}</title></circle>)}
        <text x={P.l} y={H - 8} className="axis">{hh(first.t)}</text>
        <text x={W - P.r} y={H - 8} textAnchor="end" className="axis">{hh(last.t)}</text>
      </svg>
      <p className="muted small">{pts.length} cotations enregistrées · dernier cours {f(last.last, 0)} FCFA · mise à jour automatique.</p>
    </div>
  );
}
