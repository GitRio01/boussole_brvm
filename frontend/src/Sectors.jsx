import React, { useEffect, useState } from "react";
import { api } from "./api.js";
import { HBars } from "./Charts.jsx";
import { compact, nf, pct, pctPlain, tone } from "./format.js";

const PERIODS = [["1d", "1 jour"], ["1w", "1 semaine"], ["2w", "2 semaines"], ["1m", "1 mois"], ["3m", "3 mois"], ["6m", "6 mois"],
  ["ytd", "Depuis janvier"], ["1y", "1 an"], ["2y", "2 ans"], ["3y", "3 ans"], ["5y", "5 ans"], ["7y", "7 ans"], ["10y", "10 ans"]];

let MEMO = null;   // gardé entre deux visites de la page : le retour sur « Secteurs » est instantané

export default function Sectors({ onOpen }) {
  const [s, setS] = useState({ data: MEMO, error: null });
  const [period, setPeriod] = useState("1m");
  const [sel, setSel] = useState(null);
  useEffect(() => { api.sectors().then((data) => { MEMO = data; setS({ data, error: null }); }).catch((error) => setS({ data: null, error })); }, []);
  const d = s.data;
  useEffect(() => { if (d && !sel && d.sectors.length) setSel(d.sectors[0].name); }, [d, sel]);
  if (s.error) return <section className="page"><p className="muted">Secteurs indisponibles : {s.error.message}</p></section>;
  if (!d) return <section className="page"><p className="muted">Chargement…</p></section>;
  if (!d.sectors.length) return <section className="page"><h2>Secteurs</h2><p className="muted">Aucun cours en base.</p></section>;

  const label = PERIODS.find(([k]) => k === period)[1];
  const rows = [...d.sectors].sort((a, b) => (b.perfs?.[period] ?? -1e9) - (a.perfs?.[period] ?? -1e9))
    .map((x) => ({ id: x.name, label: x.name, value: x.perfs?.[period] ?? null }));
  const cur = d.sectors.find((x) => x.name === sel) || d.sectors[0];
  const refVal = d.reference?.[`perf_${period}`] ?? null;
  const lead = rows[0], tail = rows[rows.length - 1];

  return (
    <section className="page">
      <header className="page-head">
        <h2>Secteurs</h2>
        <p>Comparez la tenue des sept secteurs de la BRVM, puis ouvrez un secteur pour voir ses titres.</p>
      </header>

      <div className="card">
        <div className="card-head">
          <div>
            <h3>Performance par secteur</h3>
            <p className="muted small">{lead?.value != null && <>Le plus fort : <strong>{lead.label}</strong> ({pct(lead.value)}). </>}
              {tail?.value != null && tail.id !== lead.id && <>Le plus faible : <strong>{tail.label}</strong> ({pct(tail.value)}).</>}</p>
          </div>
          <label className="period-pick">Période
            <select value={period} onChange={(e) => setPeriod(e.target.value)}>
              {PERIODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
          </label>
        </div>
        <HBars rows={rows} reference={refVal} refLabel="BRVM Composite" selected={sel} onSelect={setSel} />
        <p className="muted small">Moyenne simple des titres de chaque secteur{refVal != null && ", comparée à l'indice BRVM Composite (pointillés)"}. Cliquez sur un secteur pour le détailler.</p>
      </div>

      <div className="card flush">
        <div className="scroll bare">
          <table className="clean">
            <thead><tr><th>Secteur</th><th className="r">Titres</th><th className="r">Hausse / baisse</th><th className="r">{label}</th>
              <th className="r" title="Écart-type des variations quotidiennes sur 60 séances (médiane des titres)">Volatilité</th>
              <th className="r" title="Cours / bénéfice par action (médiane)">PER</th><th className="r" title="Dividende / cours (médiane)">Rendement</th>
              <th className="r" title="Résultat net / capitaux propres (médiane)">ROE</th>
              <th className="r" title="Somme des montants échangés sur 20 séances">Échangé (20 j)</th></tr></thead>
            <tbody>
              {[...d.sectors].sort((a, b) => (b.perfs?.[period] ?? -1e9) - (a.perfs?.[period] ?? -1e9)).map((x) => (
                <tr key={x.name} className={`click ${x.name === cur.name ? "sel" : ""}`} onClick={() => setSel(x.name)}>
                  <td><strong>{x.name}</strong></td><td className="num">{x.n_titles}</td>
                  <td className="num"><span className="up">{x.n_up} ▲</span> <span className="down">{x.n_down} ▼</span></td>
                  <td className={`num strong ${tone(x.perfs?.[period])}`}>{pct(x.perfs?.[period])}</td>
                  <td className="num">{pctPlain(x.vol_60, 2)}</td><td className="num">{nf(x.per, 1)}</td>
                  <td className="num">{pctPlain(x.dividend_yield, 1)}</td><td className="num">{pctPlain(x.roe, 1)}</td>
                  <td className="num">{compact(x.turnover_20 == null ? null : x.turnover_20 * 1e6)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <div className="card">
        <div className="card-head">
          <div><h3>{cur.name}</h3>
            <p className="muted small">{cur.n_titles} titre(s){cur.best && <> · meilleur sur 1 mois : <strong>{cur.best}</strong></>}{cur.worst && cur.worst !== cur.best && <> · plus faible : <strong>{cur.worst}</strong></>}</p></div>
        </div>
        <div className="scroll bare">
          <table className="clean">
            <thead><tr><th>Titre</th><th className="r">Cours</th><th className="r">Jour</th><th className="r">1 mois</th><th className="r">Depuis janvier</th>
              <th className="r">Volatilité</th><th className="r">PER</th><th className="r">Rendement</th><th className="r">ROE</th></tr></thead>
            <tbody>
              {cur.titles.map((t) => (
                <tr key={t.ticker} className="click" onClick={() => onOpen(t.ticker)}>
                  <td><span className="t-name">{t.name || t.ticker}</span> <span className="t-code">{t.ticker}</span></td>
                  <td className="num">{nf(t.last_close, t.last_close < 100 ? 2 : 0)}</td>
                  <td className={`num ${tone(t.variation)}`}>{pct(t.variation, 2)}</td>
                  <td className={`num ${tone(t.perf_1m)}`}>{pct(t.perf_1m)}</td><td className={`num ${tone(t.perf_ytd)}`}>{pct(t.perf_ytd)}</td>
                  <td className="num">{pctPlain(t.vol_60, 2)}</td><td className="num">{nf(t.per, 1)}</td>
                  <td className="num">{pctPlain(t.dividend_yield, 1)}</td><td className="num">{pctPlain(t.roe, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="muted small foot">{d.note} Un « — » signifie que la donnée n'est pas disponible (par exemple le ROE tant que les états financiers ne sont pas lus).</p>
    </section>
  );
}
