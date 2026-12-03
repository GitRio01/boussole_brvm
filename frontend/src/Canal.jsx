import React, { useEffect, useRef, useState } from "react";
import { LineSeries, LineStyle, createChart } from "lightweight-charts";
import { interpole } from "./canalUtils.js";

const f = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
const pc = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${f(v, d)} %`);

/** Lecture en mots de la position dans le canal : on décrit, on ne prédit pas. */
function lecturePosition(z) {
  const a = Math.abs(z);
  if (a < 0.5) return "sur sa tendance historique";
  const sens = z > 0 ? "au-dessus" : "en dessous";
  return a < 1 ? `légèrement ${sens} de sa tendance` : a < 2 ? `nettement ${sens} de sa tendance` : `très ${sens} de sa tendance (${f(a, 1)} σ)`;
}

const COL = { px: "#14201C", droite: "#0B7A5A", b1: "#6aa896", b2: "#b9cfc6", cone: "#E0912B", scen: "#7c3aed" };
const PERIODES = [["2 ans", 2], ["5 ans", 5], ["Tout", null]];
const moinsAns = (iso, n) => { const x = new Date(`${iso}T00:00:00Z`); x.setUTCFullYear(x.getUTCFullYear() - n); return x.toISOString().slice(0, 10); };

/** Graphique dédié : tout l'historique en échelle logarithmique (la droite du canal est une droite), bandes, cône à 80 %, scénario en option. */
function Graphique({ d, scenario, ans }) {
  const box = useRef(null);
  useEffect(() => {
    if (!box.current) return undefined;
    const chart = createChart(box.current, {
      height: 430, width: box.current.clientWidth,
      layout: { background: { color: "#ffffff" }, textColor: "#5B6660", fontFamily: "Inter, Segoe UI, system-ui, sans-serif" },
      grid: { vertLines: { color: "#EEECE4" }, horzLines: { color: "#EEECE4" } },
      rightPriceScale: { borderColor: "#E6E4DA", mode: 1 }, timeScale: { borderColor: "#E6E4DA", rightOffset: 6 },
    });
    const s = d.serie, ligne = (cle, couleur, opts = {}) => {
      const l = chart.addSeries(LineSeries, { color: couleur, lineWidth: 1, priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false, ...opts });
      l.setData(s.date.map((t, i) => ({ time: t, value: s[cle][i] })));
      return l;
    };
    ligne("-2", COL.b2, { lineStyle: LineStyle.Dashed }); ligne("-1", COL.b1, { lineStyle: LineStyle.Dashed });
    ligne("+1", COL.b1, { lineStyle: LineStyle.Dashed }); ligne("+2", COL.b2, { lineStyle: LineStyle.Dashed });
    ligne("droite", COL.droite, { lineWidth: 2 }); ligne("valeur", COL.px, { lineWidth: 2, lastValueVisible: true });
    const last = { time: s.date[s.date.length - 1], value: s.valeur[s.valeur.length - 1] }, c = d.cone;
    for (const k of c.points.length ? ["haut", "median", "bas"] : []) {
      chart.addSeries(LineSeries, { color: COL.cone, lineWidth: k === "median" ? 1 : 2, lineStyle: k === "median" || !c.fiable ? LineStyle.Dotted : LineStyle.Solid,
        priceLineVisible: false, lastValueVisible: false, crosshairMarkerVisible: false }).setData(interpole(last, c.points.map((p) => ({ time: p.date, value: p[k] }))));
    }
    if (scenario && d.scenario_tendance) {
      chart.addSeries(LineSeries, { color: COL.scen, lineWidth: 2, lineStyle: LineStyle.LargeDashed, priceLineVisible: false, lastValueVisible: false })
        .setData(interpole({ time: last.time, value: d.niveaux_actuels.droite }, [{ time: d.scenario_tendance.date, value: d.scenario_tendance.droite }]));
    }
    const fin = [c.points.at(-1)?.date, scenario && d.scenario_tendance?.date, last.time].filter(Boolean).sort().at(-1);
    if (ans) chart.timeScale().setVisibleRange({ from: moinsAns(last.time, ans), to: fin }); else chart.timeScale().fitContent();
    const onResize = () => box.current && chart.applyOptions({ width: box.current.clientWidth });
    window.addEventListener("resize", onResize);
    return () => { window.removeEventListener("resize", onResize); chart.remove(); };
  }, [d, scenario, ans]);
  return <div ref={box} className="canal-chart" />;
}

/** Lecture chiffrée du canal et du cône ; le tracé est dans le graphique principal (cases « Canal », « Cône 80 % », « Scénario tendance »). */
export default function Canal({ canal: r }) {
  const [scenario, setScenario] = useState(false);
  const [ans, setAns] = useState(5);
  if (r.loading && !r.data) return <p className="muted">Calcul du canal et de sa fiabilité (quelques secondes)…</p>;
  if (r.error || !r.data) return <p className="muted">Canal indisponible{r.error ? ` : ${r.error.message}` : ""}.</p>;
  const d = r.data, s = d.stats, c = d.cone, bt = d.backtest_canal;
  return (
    <div>
      <aside className="limits"><strong>Lecture de l'historique, pas une prévision.</strong> {d.avertissement}</aside>
      <div className="kpis">
        <div className="kpi"><span className="muted">Tendance historique</span><b>{pc(s.pente_pct_an)} / an</b><small className="muted">sur {f(s.annees, 1)} ans, cours seul (hors dividendes)</small></div>
        <div className="kpi"><span className="muted">Position actuelle</span><b>{s.z > 0 ? "+" : ""}{f(s.z, 2)} σ</b><small className="muted">{lecturePosition(s.z)}</small></div>
        <div className="kpi"><span className="muted">Régularité (R²)</span><b>{f(s.r2 * 100, 0)} %</b><small className="muted">part de l'historique expliquée par la droite</small></div>
        <div className="kpi"><span className="muted">Largeur du canal (±1σ)</span><b>±{f((Math.exp(s.sigma) - 1) * 100, 0)} %</b><small className="muted">autour de la droite</small></div>
      </div>
      <div className="seg-row noprint" style={{ display: "flex", gap: 10, flexWrap: "wrap", alignItems: "center" }}>
        <span className="seg">{PERIODES.map(([l, n]) => <button key={l} className={ans === n ? "on" : ""} onClick={() => setAns(n)}>{l}</button>)}</span>
        <label className="pill"><input type="checkbox" checked={scenario} onChange={() => setScenario((v) => !v)} />Montrer la prolongation de tendance à 12 mois (scénario)</label>
      </div>
      <Graphique d={d} scenario={scenario} ans={ans} />
      <p className="legend">
        <span><i style={{ background: COL.px }} />Cours</span><span><i style={{ background: COL.droite }} />Droite de tendance</span>
        <span><i style={{ background: COL.b1 }} />±1σ</span><span><i style={{ background: COL.b2 }} />±2σ</span>
        <span><i style={{ background: COL.cone }} />Cône à 80 % ({d.cone.fiable ? "fiable" : "peu fiable : pointillé"})</span>
        {scenario && <span><i style={{ background: COL.scen }} />Scénario de tendance (non validé)</span>}
      </p>
      {d.scenario_tendance && (
        <p className="muted small">Scénario de tendance : si la droite historique se prolongeait, le cours serait vers {f(d.scenario_tendance.droite)} FCFA le {d.scenario_tendance.date}.
          Ce prolongement n'a pas de valeur prédictive démontrée : {bt["250"]?.couv_1s != null && `à 250 séances, l'intervalle ±1σ prolongé n'a contenu le cours réel que dans ${f(bt["250"].couv_1s * 100, 0)} % des cas (68 % attendus).`}</p>
      )}
      <h4>Cône d'incertitude (intervalle à 80 %)</h4>
      <div className={c.fiable ? "panel-ok" : "panel-warn"}>
        {c.couverture_mesuree == null ? <strong>Fiabilité non mesurable (historique trop court).</strong>
          : c.fiable ? <><strong>Fiabilité mesurée : {f(c.couverture_mesuree * 100, 0)} % des cours réels sont tombés dans l'intervalle (80 % attendus).</strong></>
            : <><strong>Intervalle peu fiable pour ce titre : {f(c.couverture_mesuree * 100, 0)} % de couverture mesurée (80 % attendus).</strong> À lire comme un ordre de grandeur.</>}
        <p className="muted small">Calculé avec les variations passées du titre à chaque horizon{c.methode === "volatilite" ? ", ramenées à sa volatilité du moment" : ""}. Aucune direction n'est annoncée : le milieu est le dernier cours (à peu près).</p>
      </div>
      <div className="scroll"><table>
        <thead><tr><th>Horizon</th><th>Date</th><th className="r">Bas (10 %)</th><th className="r">Milieu</th><th className="r">Haut (90 %)</th><th className="r">Couverture mesurée</th></tr></thead>
        <tbody>{c.points.map((p) => {
          const cv = c.par_horizon.find((x) => x.h === p.h);
          return <tr key={p.h}><td>{p.h} séances</td><td>{p.date}</td>
            <td className="r">{f(p.bas)} <small className="muted">({pc((p.bas / s.dernier - 1) * 100, 0)})</small></td>
            <td className="r">{f(p.median)}</td>
            <td className="r">{f(p.haut)} <small className="muted">({pc((p.haut / s.dernier - 1) * 100, 0)})</small></td>
            <td className="r">{cv ? <span style={cv.couverture < 0.7 || cv.couverture > 0.9 ? { color: "#B3400A", fontWeight: 600 } : undefined}>{f(cv.couverture * 100, 0)} %{cv.couverture < 0.7 ? " · trop étroit" : cv.couverture > 0.9 ? " · trop large" : ""}</span> : "—"}{cv && <small className="muted"> (≈{cv.n_indep} cas indép.)</small>}</td></tr>;
        })}</tbody></table></div>
      <h4>Le canal a-t-il prédit quelque chose ? (test hors échantillon sur ce titre)</h4>
      <div className="scroll"><table>
        <thead><tr><th>Horizon</th><th className="r">Droite vs « ne bouge pas »</th><th className="r">Position → rendement futur</th><th className="r">±1σ couvre (68 % attendus)</th></tr></thead>
        <tbody>{Object.entries(bt).map(([h, x]) => (
          <tr key={h}><td>{h} séances</td>
            <td className="r">{x.skill == null ? "—" : x.skill > 0 ? <b className="up">meilleure ({f(x.skill, 2)})</b> : `moins bonne (${f(x.skill, 2)})`}</td>
            <td className="r">{x.corr_z == null ? "—" : `corr. ${f(x.corr_z, 2)}`}</td>
            <td className="r">{x.couv_1s == null ? "—" : `${f(x.couv_1s * 100, 0)} %`}</td></tr>))}</tbody></table></div>
      <p className="muted small">Moins bonne = prolonger la droite se trompe davantage que supposer que le cours ne bouge pas. Corrélation proche de 0 = être en haut ou en bas du canal n'annonce rien sur la suite.</p>
    </div>
  );
}
