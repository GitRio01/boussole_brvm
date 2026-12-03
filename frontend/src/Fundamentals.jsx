import React, { useEffect, useState } from "react";
import { api } from "./api.js";

const f = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
const pc = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${f(v, d)} %`);
const mds = (v) => (v == null ? "—" : f(v / 1000, 1));   // millions -> milliards de FCFA

/** Barres groupées chiffre d'affaires / résultat net par exercice (SVG, valeurs en milliards de FCFA). */
function Bars({ years, revenueLabel }) {
  const W = 760, H = 250, P = { l: 56, r: 12, t: 20, b: 34 };
  const max = Math.max(...years.flatMap((y) => [y.revenue ?? 0, y.net_income ?? 0]), 1);
  const slot = (W - P.l - P.r) / years.length, bw = Math.min(46, slot / 2.6);
  const y = (v) => P.t + (1 - v / max) * (H - P.t - P.b);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Chiffre d'affaires et résultat net par exercice">
      {[0, 0.5, 1].map((k) => (
        <g key={k}><line x1={P.l} x2={W - P.r} y1={y(max * k)} y2={y(max * k)} className="grid" />
          <text x={P.l - 8} y={y(max * k) + 4} textAnchor="end" className="axis">{f((max * k) / 1000, 0)}</text></g>
      ))}
      {years.map((d, i) => {
        const cx = P.l + slot * (i + 0.5);
        return (
          <g key={d.year}>
            {d.revenue != null && <rect x={cx - bw - 2} y={y(d.revenue)} width={bw} height={H - P.b - y(d.revenue)} fill="#0B7A5A"><title>{`${d.year} — ${revenueLabel} : ${mds(d.revenue)} Mds FCFA`}</title></rect>}
            {d.net_income != null && <rect x={cx + 2} y={y(d.net_income)} width={bw} height={H - P.b - y(d.net_income)} fill="#2b5fa8"><title>{`${d.year} — Résultat net : ${mds(d.net_income)} Mds FCFA`}</title></rect>}
            <text x={cx} y={H - 12} textAnchor="middle" className="axis">{d.year}</text>
          </g>
        );
      })}
      <text x={P.l} y={11} className="axis">Mds FCFA</text>
    </svg>
  );
}

/** Évolution du dividende par action (barres) comparé au BNPA (points) : on voit si le dividende suit les bénéfices. */
function Dividends({ years }) {
  const pts = years.filter((d) => d.dividend_ps != null || d.eps != null);
  if (!pts.some((d) => d.dividend_ps != null)) {
    return <p className="muted small">Aucun dividende renseigné pour ce titre (ou aucun versé sur la période).</p>;
  }
  const W = 760, H = 250, P = { l: 56, r: 12, t: 24, b: 34 };
  const vals = pts.flatMap((d) => [d.dividend_ps ?? 0, d.eps ?? 0]);
  const max = Math.max(...vals, 1), min = Math.min(...vals, 0);
  const slot = (W - P.l - P.r) / pts.length, bw = Math.min(46, slot / 1.8);
  const y = (v) => P.t + (1 - (v - min) / (max - min)) * (H - P.t - P.b);
  const ticks = min < 0 ? [min, 0, max] : [0, max / 2, max];
  const xs = (i) => P.l + slot * (i + 0.5);
  const eps = pts.map((d, i) => (d.eps == null ? null : [xs(i), y(d.eps)]));
  const seg = (est) => eps.map((p, i) => {   // trait plein entre valeurs publiées, pointillé dès qu'un point estimé est touché
    const q = eps[i - 1];
    return p && q && (!!pts[i].eps_estimated || !!pts[i - 1].eps_estimated) === est ? `M${q[0]},${q[1]} L${p[0]},${p[1]}` : null;
  }).filter(Boolean).join(" ");
  const line = seg(false), lineEst = seg(true), nEst = pts.filter((d) => d.eps_estimated).length;
  return (
    <>
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Dividende par action et BNPA par exercice">
        {ticks.map((k) => (
          <g key={k}><line x1={P.l} x2={W - P.r} y1={y(k)} y2={y(k)} className="grid" />
            <text x={P.l - 8} y={y(k) + 4} textAnchor="end" className="axis">{f(k, 0)}</text></g>
        ))}
        {pts.map((d, i) => (
          <g key={d.year}>
            {d.dividend_ps != null && (
              <>
                <rect x={xs(i) - bw / 2} y={Math.min(y(d.dividend_ps), y(0))} width={bw} height={Math.abs(y(0) - y(d.dividend_ps))} fill="#E0912B">
                  <title>{`${d.year} — dividende : ${f(d.dividend_ps, 2)} FCFA par action${d.payout != null ? ` (payout ${f(d.payout, 0)} %)` : ""}`}</title>
                </rect>
                <text x={xs(i)} y={Math.min(y(d.dividend_ps), y(0)) - 5} textAnchor="middle" className="axis">{f(d.dividend_ps, d.dividend_ps < 100 ? 1 : 0)}</text>
              </>
            )}
            <text x={xs(i)} y={H - 12} textAnchor="middle" className="axis">{d.year}</text>
          </g>
        ))}
        {line && <path d={line} fill="none" stroke="#2b5fa8" strokeWidth="2" />}
        {lineEst && <path d={lineEst} fill="none" stroke="#2b5fa8" strokeWidth="2" strokeDasharray="5 4" />}
        {eps.map((p, i) => p && (pts[i].eps_estimated
          ? <circle key={i} cx={p[0]} cy={p[1]} r="4" fill="#fff" stroke="#2b5fa8" strokeWidth="2"><title>{`${pts[i].year} — BNPA estimé : ${f(pts[i].eps, 2)} FCFA (résultat net du bilan ÷ nombre d'actions actuel)`}</title></circle>
          : <circle key={i} cx={p[0]} cy={p[1]} r="4" fill="#2b5fa8"><title>{`${pts[i].year} — BNPA : ${f(pts[i].eps, 2)} FCFA`}</title></circle>))}
        <text x={P.l} y={11} className="axis">FCFA par action</text>
      </svg>
      <p className="legend"><span><i style={{ background: "#E0912B", transform: "none" }} />Dividende par action</span><span><i style={{ background: "#2b5fa8", transform: "none" }} />BNPA (bénéfice par action)</span></p>
      {nEst > 0 && <p className="muted small">Points creux en pointillés : BNPA <strong>estimé</strong> (résultat net du bilan ÷ nombre d'actions actuel, supposé inchangé). Il n'est pas publié ; le payout n'est pas calculé pour ces années.</p>}
      {nEst === 0 && (() => {
        const first = pts.find((d) => d.eps != null)?.year;
        return first && pts[0].year < first ? <p className="muted small">Le BNPA n'est publié qu'à partir de {first} : avant, seul le dividende est connu (non estimable pour ce titre : nombre d'actions instable ou données insuffisantes).</p> : null;
      })()}
    </>
  );
}

/** Bilan résumé (états financiers PDF) : ROE, ROA, autonomie financière, endettement. */
function Balance({ d }) {
  const rows = d.balance || [];
  if (!rows.length) {
    return (
      <div className="panel-warn"><strong>Bilan non disponible pour ce titre.</strong>
        <p>{d.balance_hint || "États financiers non collectés."}</p></div>
    );
  }
  const y = rows[rows.length - 1], bank = y.framework === "bancaire";
  const x = (v, dd = 1, suf = "") => (v == null ? "—" : `${f(v, dd)}${suf}`);
  const tiles = [
    [`ROE ${y.year}`, x(y.roe, 1, " %"), y.roe_basis ? `sur capitaux propres ${y.roe_basis === "moyenne" ? "moyens" : "de fin d'exercice"}` : "non calculable"],
    ["ROA", x(y.roa, 1, " %"), "résultat net / total actif"],
    ["Autonomie financière", x(y.equity_ratio, 1, " %"), "capitaux propres / total actif"],
    ["Levier", y.leverage == null ? "—" : `×${f(y.leverage, 1)}`, "total actif / capitaux propres"],
    ...(bank ? [] : [["Dettes financières / CP", y.debt_to_equity == null ? "—" : `×${f(y.debt_to_equity, 2)}`, `${mds(y.financial_debt)} Mds de dettes`],
                     ["Dette nette / CP", y.net_debt_to_equity == null ? "—" : `×${f(y.net_debt_to_equity, 2)}`, `dette nette ${mds(y.net_debt)} Mds`]]),
    ["Total actif", `${mds(y.total_assets)} Mds`, `exercice ${y.year}`], ["Capitaux propres", `${mds(y.equity)} Mds`, y.framework + (y.scope === "consolide" ? " · consolidé" : "")],
  ];
  const warn = rows.filter((r) => r.note);
  return (
    <div>
      <div className="kpis">{tiles.map(([label, value, sub]) => (
        <div className="kpi" key={label}><span className="muted">{label}</span><b>{value}</b><small className="muted">{sub}</small></div>))}</div>
      {bank && <p className="muted small">Banque : pas de « dettes financières » au sens SYSCOHADA (les dépôts de la clientèle sont l'essentiel du passif) ; l'endettement n'est pas calculé.</p>}
      <div className="scroll">
        <table>
          <thead><tr><th>Exercice</th><th className="r">Total actif</th><th className="r">Capitaux propres</th><th className="r">Dettes financières</th>
            <th className="r">Résultat net</th><th className="r">ROE</th><th className="r">ROA</th><th className="r">Autonomie</th><th className="r">Dette / CP</th></tr></thead>
          <tbody>
            {[...rows].reverse().map((r) => (
              <tr key={r.year}>
                <td>{r.year}{r.note && <span title={r.note} className="tag warn"> !</span>}</td>
                <td className="num">{f(r.total_assets)}</td><td className="num">{f(r.equity)}</td><td className="num">{r.financial_debt == null ? "—" : f(r.financial_debt)}</td>
                <td className={`num ${r.net_income < 0 ? "down" : ""}`}>{f(r.net_income)}</td>
                <td className="num">{x(r.roe, 1, " %")}</td><td className="num">{x(r.roa, 1, " %")}</td>
                <td className="num">{x(r.equity_ratio, 1, " %")}</td><td className="num">{r.debt_to_equity == null ? "—" : `×${f(r.debt_to_equity, 2)}`}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <p className="muted small">Montants en millions de FCFA, lus dans les états financiers publiés sur brvm.org.</p>
      {warn.map((r) => <p key={r.year} className="alert">{r.year} : {r.note}</p>)}
    </div>
  );
}

export default function Fundamentals({ ticker }) {
  const [s, set] = useState({ data: null, error: null, loading: true });
  useEffect(() => {
    let live = true; set({ data: null, error: null, loading: true });
    api.fundamentals(ticker).then((data) => live && set({ data, error: null, loading: false })).catch((error) => live && set({ data: null, error, loading: false }));
    return () => { live = false; };
  }, [ticker]);
  if (s.loading) return <p className="muted">Chargement…</p>;
  if (s.error) return <p className="muted">Analyse fondamentale indisponible : {s.error.message}</p>;
  const d = s.data;
  if (!d.available) {
    return (
      <div>
        <div className="panel-warn"><strong>Pas de chiffres pour {ticker}.</strong><p>{d.hint}</p></div>
        {d.balance?.length > 0 && <><h3>Bilan et rentabilité</h3><Balance d={d} /></>}
      </div>
    );
  }
  const full = d.years.filter((r) => r.revenue != null || r.eps != null);
  const y = full.length ? full[full.length - 1] : d.years[d.years.length - 1];
  const span = (k) => { const a = d.years.filter((r) => r[k] != null); return a.length > 1 ? a[a.length - 1].year - a[0].year : 0; };
  const first = d.years[0].year, rl = d.revenue_label || "Chiffre d'affaires";
  const tiles = [
    [`${rl} ${y.year}`, `${mds(y.revenue)} Mds`, pc(y.revenue_growth)], ["Résultat net", `${mds(y.net_income)} Mds`, pc(y.net_income_growth)],
    ["Marge nette", y.net_margin == null ? "—" : `${f(y.net_margin, 1)} %`, "résultat net / " + rl.toLowerCase()],
    ["BNPA", `${f(y.eps, 2)} FCFA`, `exercice ${y.year}`], ["Dividende", `${f(y.dividend_ps, 2)} FCFA`, `payout ${y.payout == null ? "—" : f(y.payout, 0) + " %"}`],
    ["PER", d.per == null ? "—" : f(d.per, 1), "cours actuel / BNPA"], ["Rendement", d.dividend_yield == null ? "—" : `${f(d.dividend_yield, 2)} %`, "dividende / cours actuel"],
    ["Capitalisation", d.market_cap == null ? "—" : `${f(d.market_cap / 1000, 0)} Mds`, `≈ ${f(d.implied_shares / 1e6, 1)} M de titres (déduit)`],
    [`Croissance ${rl.toLowerCase()}`, d.revenue_cagr == null ? "—" : `${f(d.revenue_cagr, 1)} %/an`, `sur ${span("revenue")} ans`],
    ["Croissance résultat net", d.net_income_cagr == null ? "—" : `${f(d.net_income_cagr, 1)} %/an`, `sur ${span("net_income")} ans`],
  ];
  return (
    <div>
      <div className="kpis">{tiles.map(([label, value, sub]) => (
        <div className="kpi" key={label}><span className="muted">{label}</span><b>{value}</b><small className="muted">{sub}</small></div>))}</div>
      <Bars years={d.years} revenueLabel={rl} />
      <p className="legend"><span><i style={{ background: "#0B7A5A", transform: "none" }} />{rl}</span><span><i style={{ background: "#2b5fa8", transform: "none" }} />Résultat net</span></p>
      <h3>Évolution du dividende</h3>
      <Dividends years={d.years} />
      <div className="scroll">
        <table>
          <thead><tr><th>Exercice</th><th className="r">{rl} (M FCFA)</th><th className="r">Var.</th><th className="r">Résultat net (M FCFA)</th><th className="r">Var.</th>
            <th className="r">Marge nette</th><th className="r">BNPA</th><th className="r">Dividende</th><th className="r">Payout</th><th>Source</th></tr></thead>
          <tbody>
            {[...d.years].reverse().map((r) => (
              <tr key={r.year}>
                <td>{r.year}</td><td className="num">{f(r.revenue)}</td><td className={`num ${r.revenue_growth > 0 ? "up" : r.revenue_growth < 0 ? "down" : ""}`}>{pc(r.revenue_growth)}</td>
                <td className="num">{f(r.net_income)}</td><td className={`num ${r.net_income_growth > 0 ? "up" : r.net_income_growth < 0 ? "down" : ""}`}>{pc(r.net_income_growth)}</td>
                <td className="num">{r.net_margin == null ? "—" : `${f(r.net_margin, 1)} %`}</td><td className="num">{f(r.eps, 2)}</td>
                <td className="num">{f(r.dividend_ps, 2)}</td><td className="num">{r.payout == null ? "—" : `${f(r.payout, 0)} %`}</td>
                <td className="muted small">{r.source || "—"}</td>
              </tr>))}
          </tbody>
        </table>
      </div>
      <h3>Bilan et rentabilité</h3>
      <Balance d={d} />
      <aside className="limits">{d.note} Historique depuis {first} : les exercices antérieurs à Sika viennent des bilans PDF (résultat net) et des documents officiels (dividendes) ; chiffre d'affaires, BNPA, marge et payout restent « — » quand la source ne les donne pas. Montants publiés par la société, repris tels quels ; le PER et le rendement utilisent le cours de la dernière séance.</aside>
    </div>
  );
}
