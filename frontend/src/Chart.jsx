import React from "react";

const W = 820, H = 340, PAD = { l: 56, r: 24, t: 16, b: 40 };
const fmt = (v) => new Intl.NumberFormat("fr-FR", { maximumFractionDigits: v < 100 ? 2 : 0 }).format(v);
export const EVENT_STYLE = {
  ag: { color: "#c2410c", label: "Convocation / résolutions d'AG" },
  dividende: { color: "#15803d", label: "Avis de dividende" },
  split: { color: "#6d28d9", label: "Fractionnement" },
  document: { color: "#8a7a6b", label: "Autre publication" },
};

/** Courbe des clôtures + cône de prévision (valeur centrale en pointillés, intervalle à 90 % en bande)
 *  + repères d'événements (losanges sous la courbe, info-bulle au survol). */
export default function Chart({ history, forecast, events = [] }) {
  if (!history?.length) return <p className="muted">Pas d'historique.</p>;
  const n = history.length;
  const h = forecast?.horizon ?? 0;
  const closes = history.map((p) => p.close);
  const ys = [...closes, ...(forecast ? [forecast.lower_90, forecast.upper_90, forecast.predicted_close] : [])];
  const lo = Math.min(...ys), hi = Math.max(...ys);
  const span = hi - lo || 1;
  const x = (i) => PAD.l + (i / (n - 1 + h)) * (W - PAD.l - PAD.r);
  const y = (v) => PAD.t + (1 - (v - lo) / span) * (H - PAD.t - PAD.b);
  const line = closes.map((c, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(c).toFixed(1)}`).join(" ");
  const ticks = [lo, lo + span / 2, hi];
  const first = history[0].session_date, last = history[n - 1].session_date;
  const xl = x(n - 1), xt = x(n - 1 + h);
  // Chaque événement est placé sur la première séance à sa date ou après ; ceux hors de la période sont ignorés.
  const marks = events.map((e) => ({ e, i: history.findIndex((p) => p.session_date >= e.date) }))
    .filter((m) => m.i >= 0 && m.e.date >= first && m.e.date <= last);
  const yEv = H - PAD.b + 12;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" className="chart"
         aria-label={`Cours de clôture du ${first} au ${last}${forecast ? ", avec intervalle de prévision à 90 %" : ""}`}>
      {ticks.map((t) => (
        <g key={t}>
          <line x1={PAD.l} x2={W - PAD.r} y1={y(t)} y2={y(t)} className="grid" />
          <text x={PAD.l - 8} y={y(t) + 4} textAnchor="end" className="axis">{fmt(t)}</text>
        </g>
      ))}
      <text x={PAD.l} y={H - 6} className="axis">{first}</text>
      <text x={W - PAD.r} y={H - 6} textAnchor="end" className="axis">{forecast ? forecast.target_date : last}</text>
      {marks.map(({ e, i }, k) => (
        <g key={k}>
          <line x1={x(i)} x2={x(i)} y1={PAD.t} y2={H - PAD.b} stroke={EVENT_STYLE[e.kind]?.color} strokeOpacity="0.22" />
          <path d={`M${x(i)},${yEv - 6} l5,6 l-5,6 l-5,-6 z`} fill={EVENT_STYLE[e.kind]?.color}>
            <title>{`${e.date} — ${e.label}`}</title>
          </path>
        </g>
      ))}
      {forecast && h > 0 && (
        <g>
          <polygon className="band"
            points={`${xl},${y(forecast.last_close)} ${xt},${y(forecast.upper_90)} ${xt},${y(forecast.lower_90)}`} />
          <line x1={xl} y1={y(forecast.last_close)} x2={xt} y2={y(forecast.predicted_close)} className="central" />
          <circle cx={xt} cy={y(forecast.predicted_close)} r="4" className="central-dot" />
          <line x1={xl} x2={xl} y1={PAD.t} y2={H - PAD.b} className="today" />
        </g>
      )}
      <path d={line} className="price" fill="none" />
      <circle cx={xl} cy={y(closes[n - 1])} r="3.5" className="price-dot" />
    </svg>
  );
}
