import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import Dashboard from "./Dashboard.jsx";
import News from "./News.jsx";
import Acteurs from "./Acteurs.jsx";
import { Flag, TickerLogo } from "./Logo.jsx";
import { useLoad } from "./useLoad.js";
import { overlayLive, useLive, withLiveBar } from "./useLive.js";
import Seance from "./Seance.jsx";
import { LegendeZones, Pastille, useZones } from "./ZoneCanal.jsx";
import Analyse from "./Analyse.jsx";
import Obligations from "./Obligations.jsx";
import Alertes from "./Alertes.jsx";
import Synthese from "./Synthese.jsx";
import Fundamentals from "./Fundamentals.jsx";
import PriceChart, { EVENT_STYLE } from "./PriceChart.jsx";
import Technical from "./Technical.jsx";
import Dividendes from "./Dividendes.jsx";
import Sectors from "./Sectors.jsx";
import Sgi from "./Sgi.jsx";
import Simulation from "./Simulation.jsx";
import Apropos from "./Apropos.jsx";
import Lexique from "./Lexique.jsx";
import { printPage, stockCsv } from "./export.js";

const fmt = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
const pct = (v) => (v == null ? "—" : `${v > 0 ? "+" : ""}${v.toFixed(2).replace(".", ",")} %`);
const TYPES = { convocations_ag: "Convocation d'AG", projets_resolution: "Projets de résolution", notations: "Notation",
  changements_dirigeants: "Changement de dirigeants", communique_societe: "Communiqué", communiques_emetteurs: "Communiqué",
  avis: "Avis" };
const HORIZONS = [1, 5, 10, 20, 40, 60];
const TABS = [["synthese", "Synthèse"], ["prevision", "Prévision"], ["technique", "Analyse technique"], ["fondamental", "Analyse fondamentale"], ["publications", "Publications"]];

/** Prévision à 5 séances (modèle entraîné, repli sur le scénario si aucun modèle) ; scénario de risque au-delà. */
const loadForecast = (t, horizon) => (horizon === 5
  ? api.predict(t, 5).catch((e) => (e.status === 404 ? api.scenario(t, 5) : Promise.reject(e)))
  : api.scenario(t, horizon));

function Segmented({ value, options, onChange, label }) {
  return (
    <div className="seg" role="group" aria-label={label}>
      {options.map((o) => (
        <button key={o.value} className={value === o.value ? "on" : ""} aria-pressed={value === o.value}
                onClick={() => onChange(o.value)}>{o.label}</button>
      ))}
    </div>
  );
}

const fmtPx = (v) => fmt(v, 2);   // cours : 2 décimales, comme le graphique (la série est ajustée, donc non entière)

function ForecastText({ f, horizon }) {
  const scenario = f.method === "scenario_historique";
  return (
    <div className="forecast">
      <div className="range">
        <span className="big">{fmtPx(f.lower_90)} – {fmtPx(f.upper_90)}</span>
        <span className="muted"> FCFA, à 90 %, au {f.target_date}</span>
      </div>
      <p>
        Valeur centrale : <strong>{fmtPx(f.predicted_close)}</strong> FCFA (dernier cours {fmtPx(f.last_close)} au {f.last_date}).
        {scenario
          ? ` Scénario de risque à ${horizon} séances : l'intervalle vient des variations passées de ce titre sur ${horizon} séances (${fmt(f.n_samples)} observations), aucune direction n'est annoncée.`
          : f.central_is_last_close && " Le modèle ne bat pas « le cours ne bouge pas » : la valeur centrale est le dernier cours."}
      </p>
      {f.interval_coverage != null && (
        <p className={f.interval_coverage < 0.8 ? "alert" : "muted"}>
          Fiabilité mesurée de l'intervalle : {Math.round(f.interval_coverage * 100)} % des cas réels y sont tombés
          (objectif 90 %){f.interval_coverage < 0.8 && " — intervalle à prendre avec prudence pour ce titre."}
        </p>
      )}
      {f.interval_widened && (
        <p className="alert">Marge élargie de 20 % : {f.recent_documents} publication(s) de la société ces 7 derniers jours.
          Cela annonce des variations plus amples, pas leur sens.</p>
      )}
    </div>
  );
}

/** Taille du titre selon la longueur du nom : un nom long reste sur la même ligne, au même emplacement. */
const nameSize = (n) => (!n || n.length <= 22 ? "" : n.length <= 34 ? "m" : n.length <= 48 ? "s" : "xs");

function Stock({ stock, onBack, tab: tabProp, onTab }) {
  const t = stock.ticker;
  const [horizon, setHorizon] = useState(5);
  const [tabLocal, setTabLocal] = useState("synthese");
  const tab = TABS.some(([k]) => k === tabProp) ? tabProp : tabLocal;          // l'onglet est dans l'adresse (#/titre/SNTS.SN/technique)
  const setTab = (k) => { setTabLocal(k); onTab?.(k); };
  const hist = useLoad(() => api.history(t), [t]);
  const fc = useLoad(() => loadForecast(t, horizon), [t, horizon]);
  const events = useLoad(() => api.events(t, 1600).catch(() => []), [t]);
  const docs = useLoad(() => api.alerts(30, t), [t]);
  const news = useLoad(() => api.news(t).catch(() => []), [t]);
  const histLive = useMemo(() => withLiveBar(hist.data, stock), [hist.data, stock.en_seance, stock.last_date, stock.last_close, stock.open, stock.high, stock.low, stock.volume]);   // la bougie du jour suit le direct
  const kinds = [...new Set((events.data || []).map((e) => e.kind))];
  return (
    <section>
      <header className="stock-head">
        <button className="back noprint" onClick={onBack}>← Retour au tableau de bord</button>
        <div className="sh-row">
          <div>
            <div className="sh-title">
              <TickerLogo ticker={t} name={stock.name} size={56} />
              <h2 className={`co ${nameSize(stock.name)}`} title={stock.name ? `${stock.name} (${t})` : t}>{stock.name || t}{stock.name && <span className="tk">{t}</span>}</h2>
              {stock.country && <span className="pill-accent"><Flag code={stock.country} size={16} /> {stock.country}</span>}
            </div>
            <div className="muted">Cotée à la BRVM · {fmt(stock.observations)} séances d'historique · dernière séance : {stock.last_date ? new Date(`${stock.last_date}T00:00:00`).toLocaleDateString("fr-FR") : "—"}{stock.en_seance ? " (en direct)" : ""}</div>
          </div>
          <div className="sh-price">
            <div className="price-big">{fmt(stock.last_close, 2)} <small>FCFA</small></div>
            <div className={stock.variation > 0 ? "up" : stock.variation < 0 ? "down" : "muted"}>{stock.variation > 0 ? "▲ " : stock.variation < 0 ? "▼ " : ""}{pct(stock.variation)}</div>
          </div>
        </div>
        <span className="tools noprint">
          <button className="ghost" onClick={() => stockCsv(t, hist.data, fc.data, events.data)} disabled={!hist.data}>Exporter CSV</button>
          <button className="ghost" onClick={printPage}>Imprimer / PDF</button>
        </span>
      </header>
      {fc.data?.interval_widened && (
        <p className="badge-warn">Marge élargie : {fc.data.recent_documents} publication(s) récente(s) de la société</p>
      )}
      {hist.loading ? <p className="muted">Chargement…</p> : hist.error ? <p className="muted">Historique indisponible : {hist.error.message}</p>
        : <PriceChart history={histLive} forecast={fc.data} events={events.data || []} horizon={horizon} onHorizon={setHorizon} horizons={HORIZONS} />}
      <Seance ticker={t} />
      {kinds.length > 0 && (
        <p className="legend">{kinds.map((k) => (
          <span key={k}><i style={{ background: EVENT_STYLE[k]?.color, transform: "none", borderRadius: "50%" }} />{EVENT_STYLE[k]?.label || k}</span>
        ))}<span className="muted">repères : passer la souris sur la séance pour lire l'intitulé</span></p>
      )}
      <div className="card flush stk-card">
      <div className="tabs2 stk-tabs noprint" role="tablist">
        {TABS.map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}
      </div>
        <div className="stk-body">
      {tab === "synthese" && <Synthese ticker={t} />}
      {tab === "prevision" && (
        <>
          <h3>Prévision à {horizon} séances</h3>
          {fc.data && (
            <div className="kpi3">
              <div><span>Valeur centrale à {horizon} séances</span><b>{fmtPx(fc.data.predicted_close)}</b></div>
              <div><span>Borne basse (90 %)</span><b>{fmtPx(fc.data.lower_90)}</b></div>
              <div><span>Borne haute (90 %)</span><b>{fmtPx(fc.data.upper_90)}</b></div>
            </div>
          )}
          {fc.loading ? <p className="muted">Calcul…</p>
            : fc.error ? <p className="muted">{fc.error.status === 422 ? `Historique trop court pour ce titre : ${fc.error.message}` : `Prévision indisponible : ${fc.error.message}`}</p>
            : <ForecastText f={fc.data} horizon={horizon} />}
          <aside className="limits">
            <strong>Limites.</strong> Aucun modèle testé (XGBoost, Prophet, avec ou sans actualités et variables BCEAO)
            ne bat de façon fiable « le cours ne bouge pas ». La valeur centrale est donc le dernier cours ; la partie utile est
            l'intervalle d'incertitude. L'actualité n'élargit la marge que lorsque la société vient de publier. Au-delà de
            5 séances, il s'agit d'un scénario de risque, pas d'une prévision. Projection indicative, pas un conseil d'investissement.
          </aside>
        </>
      )}
      {tab === "technique" && <><h3>Analyse technique</h3>{hist.data ? <Technical history={hist.data} /> : <p className="muted">Chargement…</p>}</>}
      {tab === "fondamental" && <><h3>Analyse fondamentale</h3><Fundamentals ticker={t} /></>}
      {tab === "publications" && (
        <>
          <h3>Publications récentes (30 jours)</h3>
          {docs.data?.length ? (
            <ul className="list">
              {docs.data.map((d) => (
                <li key={d.url}><span className="muted">{d.published_at.slice(0, 10)}</span>{" "}
                  <a href={d.url} target="_blank" rel="noreferrer">{d.title}</a>{" "}
                  <span className="tag">{TYPES[d.doc_type] || d.doc_type}</span></li>
              ))}
            </ul>
          ) : <p className="muted">Aucune publication de la société ces 30 jours.</p>}
          {news.data?.length > 0 && (
            <>
              <h3>Actualités</h3>
              <ul className="list">
                {news.data.slice(0, 8).map((a) => (
                  <li key={a.id}><span className="muted">{a.published_at?.slice(0, 10)}</span>{" "}
                    <a href={a.url} target="_blank" rel="noreferrer">{a.title}</a></li>
                ))}
              </ul>
            </>
          )}
        </>
      )}
        </div>
      </div>
    </section>
  );
}

/** Écran Marché : les actions (analyse ci-dessous) et les obligations (rendements comparés). */
function MarketHub({ children }) {
  const [tab, setTab] = useState("actions");
  return (
    <>
      <h2 className="hub-title">Marché</h2>
      <div className="tabs2 hub" role="tablist" aria-label="Marché">
        {[["actions", "Actions"], ["obligations", "Obligations"]].map(([k, l]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>
        ))}
      </div>
      {tab === "actions" ? children : <Obligations />}
    </>
  );
}

function Market({ rows: brut, funds, loading, error, onOpen }) {
  const base = useZones(brut);                       // + zone dans le canal de régression (zc, zcz) de chaque action
  const rows = useMemo(() => (base || []).map((r) => ({ ...r, per: funds?.[r.ticker]?.per ?? null, dividend_yield: funds?.[r.ticker]?.dividend_yield ?? null,
    roe: funds?.[r.ticker]?.roe ?? null, debt_to_equity: funds?.[r.ticker]?.debt_to_equity ?? null })), [base, funds]);
  const [type, setType] = useState("tous");
  const [onlyWidened, setOnlyWidened] = useState(false);
  const [sort, setSort] = useState({ key: "range_5_adjusted", dir: -1 });
  const list = useMemo(() => (rows || [])
    .filter((r) => (type === "tous" || r.instrument_type === type) && (!onlyWidened || r.interval_widened))
    .sort((a, b) => ((a[sort.key] ?? -Infinity) > (b[sort.key] ?? -Infinity) ? 1 : -1) * sort.dir || a.ticker.localeCompare(b.ticker)),
  [rows, type, onlyWidened, sort]);
  const prevClose = useRef({});
  const flash = {};
  for (const r of list) {
    const p = prevClose.current[r.ticker];
    if (p != null && r.last_close !== p) flash[r.ticker] = r.last_close > p ? "flash-up" : "flash-down";
  }
  useEffect(() => { prevClose.current = Object.fromEntries((rows || []).map((r) => [r.ticker, r.last_close])); });
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="muted">Marché indisponible : {error.message}</p>;
  const enSeance = list.some((r) => r.en_seance);
  const widened = (rows || []).filter((r) => r.interval_widened);
  const th = (key, label, title, left) => (
    <th className={left ? "" : "r"} aria-sort={sort.key === key ? (sort.dir > 0 ? "ascending" : "descending") : "none"} title={title}>
      <button className="th" onClick={() => setSort((s) => ({ key, dir: s.key === key ? -s.dir : -1 }))}>
        {label}{sort.key === key ? (sort.dir > 0 ? " ▲" : " ▼") : ""}
      </button>
    </th>);
  return (
    <section>
      <p className="muted">Classement des titres selon l'amplitude de variation attendue à 5 séances (intervalle à 90 %,
        estimé sur la volatilité des 60 dernières séances). Un titre à marge élargie vient de publier un document :
        les variations qui suivent sont en moyenne 20 % plus amples.</p>
      <div className="panel-warn">
        <strong>Marge élargie cette semaine : {widened.length} titre(s)</strong>
        {widened.length > 0 && (
          <p className="chips">{widened.map((r) => (
            <button key={r.ticker} className="chip" onClick={() => onOpen(r.ticker)}>{r.ticker} <small>{r.recent_documents}</small></button>
          ))}</p>
        )}
      </div>
      <div className="controls">
        <Segmented label="Type" value={type} onChange={setType}
                   options={[{ value: "tous", label: "Tous" }, { value: "action", label: "Actions" }, { value: "indice", label: "Indices" }]} />
        <label className="check"><input type="checkbox" checked={onlyWidened} onChange={(e) => setOnlyWidened(e.target.checked)} /> Marge élargie seulement</label>
      </div>
      <LegendeZones rows={list} onOpen={onOpen} />
      {enSeance && <p className="live-note"><span className="live-dot" /> Séance en cours : cours en direct, mis à jour toutes les 30 secondes.</p>}
      <div className="scroll">
        <table className="mk-table">
          <thead><tr>
            {th("ticker", "Titre", undefined, true)}
            {th("previous_close", "Veille", "Cours de veille : dernière clôture du titre avant la séance")}
            {th("open", "Ouverture", "Cours d'ouverture de la dernière séance")}{th("low", "Bas", "Cours le plus bas de la dernière séance")}{th("high", "Haut", "Cours le plus haut de la dernière séance")}
            {th("last_close", enSeance ? "Dernier" : "Clôture", enSeance ? "Dernier cours de la séance en cours (mis à jour toutes les 30 secondes)" : "Cours de clôture de la dernière séance")}{th("variation", "Var. jour")}{th("zcz", "Zone canal", "Part des séances que le titre a passées dans la zone où il est aujourd'hui (zones = écart à la droite de régression). Vert : il y séjourne souvent. ⚑ : vient d'atteindre une zone habituelle.")}
            {th("vol_20", "Volat. 20 j", "Écart-type des rendements quotidiens, 20 dernières séances")}
            {th("vol_60", "Volat. 60 j", "Écart-type des rendements quotidiens, 60 dernières séances")}
            {th("per", "PER", "Cours / BNPA du dernier exercice")}{th("dividend_yield", "Rendement", "Dernier dividende / cours")}
            {th("roe", "ROE", "Résultat net / capitaux propres moyens (états financiers PDF)")}{th("debt_to_equity", "Dette / CP", "Dettes financières / capitaux propres")}
            {th("range_5_adjusted", "Amplitude 5 séances", "± % à 90 %, élargie de 20 % après publication")}
            {th("recent_documents", "Marge", undefined, true)}
          </tr></thead>
          <tbody>
            {list.map((r) => (
              <tr key={r.ticker} className="click" onClick={() => onOpen(r.ticker)}>
                <td><button className="link" onClick={() => onOpen(r.ticker)}>{r.ticker}</button></td>
                <td className="num" title={r.previous_date ? `Clôture du ${r.previous_date}` : undefined}>{r.previous_close == null ? "—" : fmt(r.previous_close, 2)}
                  {r.previous_date && r.last_date && (new Date(r.last_date) - new Date(r.previous_date)) / 864e5 > 4 && <small className="muted"> ({new Date(`${r.previous_date}T00:00:00`).toLocaleDateString("fr-FR", { day: "2-digit", month: "2-digit" })})</small>}</td>
                <td className="num">{r.open == null ? "—" : fmt(r.open, 2)}</td>
                <td className="num">{r.low == null ? "—" : fmt(r.low, 2)}</td>
                <td className="num">{r.high == null ? "—" : fmt(r.high, 2)}</td>
                <td key={`c-${r.ticker}-${r.last_close}`} className={`num ${flash[r.ticker] || ""}`}><strong>{fmt(r.last_close, 2)}</strong></td>
                <td key={`v-${r.ticker}-${r.variation}`} className={`num ${r.variation > 0 ? "up" : r.variation < 0 ? "down" : ""} ${flash[r.ticker] || ""}`}>{pct(r.variation)}</td>
                <td className="zc-td"><Pastille zc={r.zc} /></td>
                <td className="num">{r.vol_20 == null ? "—" : `${fmt(r.vol_20, 2)} %`}</td>
                <td className="num">{r.vol_60 == null ? "—" : `${fmt(r.vol_60, 2)} %`}</td>
                <td className="num">{r.per == null ? "—" : fmt(r.per, 1)}</td>
                <td className="num">{r.dividend_yield == null ? "—" : `${fmt(r.dividend_yield, 1)} %`}</td>
                <td className="num">{r.roe == null ? "—" : `${fmt(r.roe, 1)} %`}</td>
                <td className="num">{r.debt_to_equity == null ? "—" : `×${fmt(r.debt_to_equity, 2)}`}</td>
                <td className="num"><strong>{r.range_5_adjusted == null ? "—" : `± ${fmt(r.range_5_adjusted, 1)} %`}</strong></td>
                <td>{r.interval_widened ? <span className="tag warn">élargie ({r.recent_documents})</span> : <span className="muted">normale</span>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted">Veille : dernière clôture du titre avant la séance (la date s'affiche si elle remonte à plus de 4 jours : titre peu échangé). Ouverture, Bas et Haut : cours d'ouverture et extrêmes de
        la dernière séance. Sur la BRVM, la cotation se fait surtout au fixing (un prix par séance) : Bas = Haut = Clôture est donc fréquent. « — » : valeur non fournie par la source.</p>
    </section>
  );
}

function Evaluation() {
  const { data, error, loading } = useLoad(() => api.evaluation(5), []);
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="muted">Bilan indisponible : {error.message}</p>;
  return (
    <section>
      <h2>Bilan des modèles (5 séances)</h2>
      <p>
        {data.n_beating_naive} modèle(s) sur {data.n_models} battent « le cours ne bouge pas »
        {data.median_skill != null && <> ; gain médian {fmt(data.median_skill, 3)}</>}.
      </p>
      <p className="muted">{data.note}</p>
      <div className="scroll">
        <table>
          <thead><tr><th>Titre</th><th>Modèle retenu</th><th className="r">Gain (skill)</th><th className="r">RMSE (FCFA)</th></tr></thead>
          <tbody>
            {data.items.map((i) => (
              <tr key={i.ticker}>
                <td>{i.ticker}</td><td>{i.model}</td><td className="num">{fmt(i.skill_vs_naive, 3)}</td>
                <td className="num">{fmt(i.rmse, 2)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </section>
  );
}

const ICON = {
  accueil: <><rect x="3" y="3" width="7" height="9" /><rect x="14" y="3" width="7" height="5" /><rect x="14" y="12" width="7" height="9" /><rect x="3" y="16" width="7" height="5" /></>,
  marche: <path d="M3 20h18M6 16v-5M11 16V6M16 16v-8M21 16v-3" />,
  alertes: <><path d="M6 17V11a6 6 0 0 1 12 0v6l2 2H4z" /><path d="M10 21a2 2 0 0 0 4 0" /></>,
  titre: <><path d="M3 17l5-5 4 3 9-9" /><path d="M3 21h18" /></>,
  actus: <path d="M4 5h16v11H9l-5 4z" />,
  dividendes: <><circle cx="12" cy="12" r="9" /><path d="M14.5 9.2c-.6-.8-1.5-1.2-2.6-1.2-1.6 0-2.7.8-2.7 2s1 1.7 2.8 2.1c1.8.4 2.8.9 2.8 2.1s-1.1 2-2.8 2c-1.2 0-2.3-.5-2.9-1.4M12 6.5V8m0 8v1.5" /></>,
  secteurs: <><path d="M12 3v9h9" /><path d="M20.5 15A9 9 0 1 1 9 3.5" /></>,
  simulation: <><path d="M3 7h18v13H3z" /><path d="M8 7V4h8v3" /></>,
  sgi: <><path d="M4 21V9l8-5 8 5v12" /><path d="M9 21v-6h6v6" /></>,
  acteurs: <><circle cx="9" cy="8" r="3.2" /><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" /><path d="M16 5.5a3 3 0 0 1 0 5.6M18 14.3c1.8.8 3 2.6 3 4.7" /></>,
  analyse: <><path d="M4 20V10M10 20V4M16 20v-7M22 20H2" /><circle cx="16" cy="8" r="2.5" /></>,
  bilan: <><path d="M5 12l4 4 10-10" /></>,
  lexique: <><path d="M4 5a2 2 0 0 1 2-2h13v16H6a2 2 0 0 0-2 2z" /><path d="M4 21V5M9 7h6" /></>,
  apropos: <><circle cx="12" cy="12" r="9" /><path d="M12 11v5M12 8h.01" /></>,
};
const PAGES = ["accueil", "marche", "alertes", "titre", "analyse", "actus", "secteurs", "dividendes", "simulation", "sgi", "acteurs", "bilan", "lexique", "apropos"];
function lireHash() {       // "#/titre/SNTS.SN/technique" -> { view: "titre", ticker: "SNTS.SN", tab: "technique" } ; la page « analyse » (statistiques et canal) a sa propre adresse : #/analyse/SNTS.SN
  const [v, t, tab] = (window.location.hash || "").replace(/^#\/?/, "").split("/");
  const view = PAGES.includes(v) ? v : "accueil";
  return { view, ticker: t ? decodeURIComponent(t) : null, tab: view === "titre" ? tab || null : null };
}
const RUBRIQUES = { accueil: "Marché", marche: "Marché", alertes: "Marché", titre: "Analyse", actus: "Analyse", secteurs: "Analyse", dividendes: "Analyse", analyse: "Analyse", simulation: "Outils", sgi: "Outils", acteurs: "Outils", bilan: "Outils", lexique: "Aide", apropos: "Aide" };
/** Menu en quatre groupes : surveiller le marché, étudier un titre ou un secteur, outils, aide. */
const GROUPES = [
  ["Marché", [["accueil", "Tableau de bord"], ["marche", "Marché"], ["alertes", "Alertes"]]],
  ["Analyse", [["titre", "Fiche d'un titre"], ["analyse", "Statistiques et canal"], ["actus", "Actualités & sentiment"], ["secteurs", "Secteurs"], ["dividendes", "Dividendes"]]],
  ["Outils", [["simulation", "Simulation"], ["sgi", "SGI"], ["acteurs", "Acteurs du marché"], ["bilan", "Bilan des modèles"]]],
  ["Aide", [["lexique", "Lexique"], ["apropos", "À propos"]]],
];

function StockPicker({ list, q, setQ, selected, onPick, widened, loading, error }) {
  const [open, setOpen] = useState(false);
  const ref = React.useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const away = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    const esc = (e) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away); document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  const pick = (s) => { onPick(s); setOpen(false); setQ(""); };
  return (
    <div className="picker noprint" ref={ref}>
      <button type="button" className="picker-btn" aria-haspopup="listbox" aria-expanded={open} onClick={() => setOpen(!open)}>
        <span className="picker-label">Titre</span>
        <strong>{selected ? selected.ticker : "Choisir un titre"}</strong>
        {selected?.name && <span className="muted picker-name">{selected.name}</span>}
        <span className="picker-caret" aria-hidden="true">▾</span>
      </button>
      {open && (
        <div className="picker-panel">
          <input type="search" autoFocus placeholder="Chercher un titre" aria-label="Chercher un titre" value={q} onChange={(e) => setQ(e.target.value)} />
          {loading && <p className="muted">Chargement…</p>}
          {error && <p className="muted">API injoignable ({error.message}). Lancer run_api.bat.</p>}
          <ul className="stocks" role="listbox">
            {list.map((s) => (
              <li key={s.ticker}>
                <button role="option" aria-selected={selected?.ticker === s.ticker} className={selected?.ticker === s.ticker ? "on" : ""} onClick={() => pick(s)} title={s.name || s.ticker}>
                  <span>{s.ticker}{s.name && <small className="muted"> {s.name}</small>}{widened.has(s.ticker) && <i className="dot" title="Marge élargie : publication récente" />}</span>
                  <span className={s.variation > 0 ? "up" : s.variation < 0 ? "down" : "muted"}>{pct(s.variation)}</span>
                </button>
              </li>
            ))}
            {!list.length && <li className="muted small">Aucun titre trouvé.</li>}
          </ul>
        </div>
      )}
    </div>
  );
}

export default function App() {
  const { data: stocks, error, loading } = useLoad(() => api.stocks(), []);
  const mkt = useLoad(() => api.market(), []);
  const live = useLive();
  const marketRows = useMemo(() => overlayLive(mkt.data, live), [mkt.data, live]);
  const stocksLive = useMemo(() => overlayLive(stocks, live), [stocks, live]);   // les indices du tableau de bord suivent aussi le direct
  const fund = useLoad(() => api.fundamentalsAll().catch(() => []), []);
  const funds = useMemo(() => Object.fromEntries((fund.data || []).map((r) => [r.ticker, r])), [fund.data]);
  const [selected, setSelected] = useState(null);
  const [view, setView] = useState("accueil");   // à l'ouverture on arrive toujours sur le tableau de bord (l'adresse mémorisée d'une visite précédente est ignorée)
  const [tabTitre, setTabTitre] = useState(null);          // onglet ouvert sur la fiche d'un titre          // la page affichée est dans l'adresse (#/marche, #/titre/SNTS.SN) : un rechargement la garde
  const tickerHash = useRef(null);
  const [preset, setPreset] = useState(null);       // SGI choisie sur la page SGI, reprise par la simulation
  const [q, setQ] = useState("");
  const [ouvert, setOuvert] = useState(null);       // sous-menu déroulant ouvert (titre du groupe)
  useEffect(() => {
    if (!ouvert) return undefined;
    const dehors = (e) => { if (!e.target.closest?.(".topnav")) setOuvert(null); };
    const echap = (e) => { if (e.key === "Escape") setOuvert(null); };
    document.addEventListener("mousedown", dehors); document.addEventListener("keydown", echap);
    return () => { document.removeEventListener("mousedown", dehors); document.removeEventListener("keydown", echap); };
  }, [ouvert]);
  const widened = useMemo(() => new Set((mkt.data || []).filter((r) => r.interval_widened).map((r) => r.ticker)), [mkt.data]);
  const list = useMemo(() => (stocks || []).filter((s) => `${s.ticker} ${s.name || ""}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => (a.instrument_type === "indice" ? -1 : 0) - (b.instrument_type === "indice" ? -1 : 0) || a.ticker.localeCompare(b.ticker)),
  [stocks, q]);
  useEffect(() => {
    if (!selected && stocks?.length) {
      const voulu = tickerHash.current && stocks.find((s) => s.ticker === tickerHash.current);
      setSelected(voulu || stocks.find((s) => s.ticker === "BRVMC") || stocks[0]);
    }
  }, [stocks, selected]);
  useEffect(() => {     // adresse <- page courante ; boutons précédent/suivant du navigateur -> page
    const h = view === "analyse" && selected ? `#/analyse/${selected.ticker}` : view === "titre" && selected ? `#/titre/${selected.ticker}${tabTitre && tabTitre !== "synthese" ? `/${tabTitre}` : ""}` : `#/${view}`;
    if (window.location.hash !== h) window.location.hash = h;
  }, [view, selected, tabTitre]);
  useEffect(() => {
    const on = () => {
      const { view: v, ticker, tab } = lireHash();
      setView(v);
      if (v === "titre") setTabTitre(tab);
      if (ticker) { const s = (stocks || []).find((x) => x.ticker === ticker); if (s) setSelected(s); else tickerHash.current = ticker; }
    };
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, [stocks]);
  const open = (ticker) => { const s = (stocks || []).find((x) => x.ticker === ticker); if (s) { setSelected(s); setTabTitre(null); setView("titre"); window.scrollTo?.(0, 0); } };
  const toSimulation = (p) => { setPreset(p); setView("simulation"); window.scrollTo?.(0, 0); };
  const side = view === "titre" || view === "analyse";
  const lastDate = (stocksLive || []).map((x) => x.last_date).filter(Boolean).sort().pop();
  const go = (k) => { setView(k); setOuvert(null); window.scrollTo?.(0, 0); };
  const LIBELLE = Object.fromEntries(GROUPES.flatMap(([, items]) => items));
  const goMarket = () => { setView("marche"); window.scrollTo?.(0, 0); };
  return (
    <div className="layout">
      <aside className="sidebar noprint">
        <div className="sb-brand">
          <div className="sb-logo" aria-hidden="true"><svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="#0B3D2E" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round"><circle cx="12" cy="12" r="9.5" /><path d="M15.8 8.2l-2.1 5.5-5.5 2.1 2.1-5.5z" fill="#0B3D2E" /></svg></div>
          <div className="sb-name">Boussole<span> BRVM</span></div>
        </div>
        <nav className="sb-nav" aria-label="Navigation principale">
          {GROUPES.map(([titre, items]) => (
            <div key={titre} className="sb-group" role="group" aria-label={titre}>
              <div className="sb-group-t">{titre}</div>
              {items.map(([k, l]) => (
                <button key={k} className={view === k ? "on" : ""} aria-current={view === k ? "page" : undefined} onClick={() => { setView(k); window.scrollTo?.(0, 0); }}>
                  <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{ICON[k]}</svg>{l}
                </button>
              ))}
            </div>
          ))}
        </nav>
        <div className="sb-note">
          <strong>Sources des données</strong>
          Cours : Sika Finance et Richbourse, relevés toutes les 30 secondes pendant la séance.{lastDate && <> Dernière séance : {new Date(`${lastDate}T00:00:00`).toLocaleDateString("fr-FR")}{(stocksLive || []).some((x) => x.en_seance) ? " (en direct, confirmée le soir)" : ""}.</>}
          <small className="sb-legal">Projet personnel, non affilié à la BRVM. Information indicative, pas un conseil d'investissement.</small>
        </div>
      </aside>
      <div className="content">
        <main className="full">
          <div className="art-meta">
            <span className="art-chip">{RUBRIQUES[view] || "Marché"}</span>
            {lastDate && <span>Données au {new Date(`${lastDate}T00:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}</span>}
          </div>
          {side && (
            <StockPicker list={list} q={q} setQ={setQ} selected={selected} onPick={setSelected} widened={widened}
              loading={loading} error={error} />
          )}
          {view === "accueil" ? <Dashboard stocks={stocksLive} market={marketRows} onOpen={open} onMarket={goMarket} />
            : view === "alertes" ? <Alertes onOpen={open} />
            : view === "analyse" ? <Analyse ticker={selected?.ticker} name={selected?.name} />
            : view === "actus" ? <News onOpen={open} />
            : view === "bilan" ? <Evaluation />
            : view === "marche" ? <MarketHub><Market rows={marketRows} funds={funds} loading={mkt.loading} error={mkt.error} onOpen={open} /></MarketHub>
            : view === "secteurs" ? <Sectors onOpen={open} />
            : view === "dividendes" ? <Dividendes onOpen={open} />
            : view === "simulation" ? <Simulation stocks={stocks} preset={preset} onPresetUsed={() => setPreset(null)} onOpen={open} />
            : view === "acteurs" ? <Acteurs />
            : view === "sgi" ? <Sgi onSimulate={toSimulation} />
            : view === "lexique" ? <Lexique onNavigate={(v) => { setView(v); window.scrollTo?.(0, 0); }} />
            : view === "apropos" ? <Apropos onNavigate={(v) => { setView(v); window.scrollTo?.(0, 0); }} />
            : selected ? <Stock key={selected.ticker} tab={tabTitre} onTab={setTabTitre} stock={{ ...selected, ...(stocksLive || []).find((x) => x.ticker === selected.ticker && x.en_seance) }} onBack={() => setView("accueil")} /> : <p className="muted">Sélectionner un titre.</p>}
        </main>
      </div>
    </div>
  );
}
