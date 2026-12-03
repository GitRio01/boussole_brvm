import React, { useMemo } from "react";
import { toBars } from "./PriceChart.jsx";
import { computeIndicators } from "./indicators.js";
import Tip from "./Tip.jsx";
import { glossaryKeyForRow } from "./glossary.js";

const f = (v, d = 2) => (v == null || Number.isNaN(v) ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
const last = (a) => a[a.length - 1];

/** Lecture de l'état technique à la dernière séance. Renvoie des lignes { group, name, value, read, tone } où tone ∈ up | down | flat. */
export function technicalReading(history) {
  const bars = toBars(history), n = bars.length;
  if (n < 30) return null;
  const ind = computeIndicators(bars), close = last(ind.close);
  const rows = [];
  const add = (group, name, value, read, tone = "flat") => rows.push({ group, name, value, read, tone });

  for (const [k, label] of [["sma20", "20"], ["sma50", "50"], ["sma200", "200"]]) {
    const v = last(ind[k]);
    if (v != null) add("Tendance", `Moyenne mobile ${label} séances`, f(v), close > v ? `Cours au-dessus (${f((close / v - 1) * 100, 1)} %)` : `Cours en dessous (${f((close / v - 1) * 100, 1)} %)`, close > v ? "up" : "down");
  }
  const s20 = last(ind.sma20), s50 = last(ind.sma50);
  if (s20 != null && s50 != null) {
    // un croisement récent = changement de position relative des deux moyennes dans les 10 dernières séances
    const idx = ind.sma20.map((v, i) => (v != null && ind.sma50[i] != null ? v - ind.sma50[i] : null));
    const recent = idx.slice(-11).filter((v) => v != null);
    const crossed = recent.length > 1 && recent.some((v) => Math.sign(v) !== Math.sign(last(recent)));
    add("Tendance", "MM 20 vs MM 50", f(s20 - s50), `${s20 > s50 ? "MM 20 au-dessus de la MM 50 (orientation haussière)" : "MM 20 sous la MM 50 (orientation baissière)"}${crossed ? " — croisement ces 10 dernières séances" : ""}`, s20 > s50 ? "up" : "down");
  }
  const r = last(ind.rsi14);
  if (r != null) add("Élan", "RSI 14", f(r, 1), r >= 70 ? "Zone de surachat (≥ 70)" : r <= 30 ? "Zone de survente (≤ 30)" : "Zone neutre (30–70)", r >= 70 ? "down" : r <= 30 ? "up" : "flat");
  const m = last(ind.macd.line), sg = last(ind.macd.signal), h = last(ind.macd.hist);
  if (m != null && sg != null) add("Élan", "MACD (12, 26, 9)", `${f(m)} / ${f(sg)}`, h >= 0 ? "MACD au-dessus de sa ligne de signal" : "MACD sous sa ligne de signal", h >= 0 ? "up" : "down");
  if (n > 21) { const roc = (close / ind.close[n - 21] - 1) * 100; add("Élan", "Variation sur 20 séances", `${f(roc, 1)} %`, roc >= 0 ? "Hausse" : "Baisse", roc >= 0 ? "up" : "down"); }

  const u = last(ind.bb.upper), lo = last(ind.bb.lower), mid = last(ind.bb.mid);
  if (u != null) {
    const pb = (close - lo) / (u - lo);
    add("Volatilité", "Bandes de Bollinger (20, 2)", `${f(lo)} – ${f(u)}`, pb > 1 ? "Cours au-dessus de la bande haute" : pb < 0 ? "Cours sous la bande basse" : `Position dans la bande : ${f(pb * 100, 0)} %`, pb > 1 ? "down" : pb < 0 ? "up" : "flat");
    add("Volatilité", "Largeur des bandes", `${f(((u - lo) / mid) * 100, 1)} %`, "Écart haut–bas rapporté à la moyenne : plus elle est large, plus le titre est agité");
  }
  const rets = ind.close.slice(1).map((c, i) => Math.log(c / ind.close[i]));
  const sd = (a) => { const mu = a.reduce((x, y) => x + y, 0) / a.length; return Math.sqrt(a.reduce((x, y) => x + (y - mu) ** 2, 0) / (a.length - 1)) * 100; };
  if (rets.length >= 60) add("Volatilité", "Écart-type quotidien 20 j / 60 j", `${f(sd(rets.slice(-20)))} % / ${f(sd(rets.slice(-60)))} %`, "Variation quotidienne typique du titre");

  const vols = bars.map((b) => b.volume), v20 = vols.slice(-20).reduce((a, b) => a + b, 0) / Math.min(20, vols.length);
  if (v20 > 0) add("Volume", "Volume vs moyenne 20 séances", `×${f(last(vols) / v20, 2)}`, last(vols) > 1.5 * v20 ? "Volume inhabituellement élevé" : last(vols) < 0.5 * v20 ? "Volume faible" : "Volume normal");

  const win = (k) => bars.slice(-k), hi = (k) => Math.max(...win(k).map((b) => b.high)), lw = (k) => Math.min(...win(k).map((b) => b.low));
  for (const [k, label] of [[60, "3 mois"], [250, "52 semaines"]]) {
    if (n >= Math.min(k, 60)) add("Niveaux", `Plus-haut / plus-bas ${label}`, `${f(hi(k))} / ${f(lw(k))}`, `Cours à ${f((close / hi(k) - 1) * 100, 1)} % du plus-haut et ${f((close / lw(k) - 1) * 100, 1)} % au-dessus du plus-bas`);
  }
  const zero = ind.close.slice(-61).slice(1).filter((c, i) => c === ind.close.slice(-61)[i]).length / Math.min(60, n - 1);
  const bullish = rows.filter((x) => x.tone === "up").length, bearish = rows.filter((x) => x.tone === "down").length;
  return { rows, bullish, bearish, zero, close };
}

export default function Technical({ history }) {
  const t = useMemo(() => technicalReading(history || []), [history]);
  if (!t) return <p className="muted">Historique trop court pour une analyse technique (30 séances minimum).</p>;
  const groups = [...new Set(t.rows.map((r) => r.group))];
  return (
    <div>
      <div className="kpis">
        <div className="kpi"><span className="muted">Signaux haussiers</span><b className="up">{t.bullish}</b></div>
        <div className="kpi"><span className="muted">Signaux baissiers</span><b className="down">{t.bearish}</b></div>
        <div className="kpi"><span className="muted">Séances sans variation (60 j)</span><b>{f(t.zero * 100, 0)} %</b></div>
      </div>
      {t.zero > 0.3 && (
        <p className="alert">{f(t.zero * 100, 0)} % des 60 dernières séances n'ont aucune variation de cours : sur un titre aussi peu échangé,
          les moyennes mobiles, le RSI et le MACD sont peu fiables (ils lissent beaucoup de séances « vides »).</p>
      )}
      <div className="scroll">
        <table>
          <thead><tr><th>Indicateur</th><th className="r">Valeur</th><th>Lecture</th></tr></thead>
          <tbody>
            {groups.map((g) => (
              <React.Fragment key={g}>
                <tr className="grp"><td colSpan={3}>{g}</td></tr>
                {t.rows.filter((r) => r.group === g).map((r) => (
                  <tr key={r.name}>
                    <td>{r.name} <Tip id={glossaryKeyForRow(r.name)} /></td><td className="num">{r.value}</td>
                    <td><span className={`dotk ${r.tone}`} />{r.read}</td>
                  </tr>
                ))}
              </React.Fragment>
            ))}
          </tbody>
        </table>
      </div>
      <aside className="limits">
        <strong>À savoir.</strong> Ces indicateurs décrivent le passé du cours. Dans nos tests (voir « Bilan »), les mêmes indicateurs,
        donnés à des modèles d'apprentissage, n'ont pas permis de battre « le cours ne bouge pas » à 5 séances : ils ne prédisent pas
        la suite, ils résument où en est le titre.
      </aside>
    </div>
  );
}
