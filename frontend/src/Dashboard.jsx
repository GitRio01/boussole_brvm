import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { LegendeZones, Pastille, useZones } from "./ZoneCanal.jsx";
import { nf, pct } from "./format.js";
import { LABEL, parTicker, repartition } from "./sentiment.js";
import { Flag, TickerLogo } from "./Logo.jsx";
import { useLoad } from "./useLoad.js";

const PERIODS = [["1S", 5, "1 semaine"], ["1M", 21, "1 mois"], ["3M", 63, "3 mois"], ["1A", 252, "1 an"]];
const dayMonth = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "short" });
const monthYear = (iso) => new Date(`${iso}T00:00:00`).toLocaleDateString("fr-FR", { month: "short", year: "numeric" });

/** Tracé « M x y L x y … » d'une série dans une boîte w × h (marge verticale pad). */
function path(values, w, h, pad) {
  if (values.length < 2) return "";
  const min = Math.min(...values), max = Math.max(...values), n = values.length;
  return values.map((v, i) => `${i ? "L" : "M"}${((i / (n - 1)) * w).toFixed(1)} ${(h - pad - ((v - min) / (max - min || 1)) * (h - 2 * pad)).toFixed(1)}`).join(" ");
}

/** Les trois indices de la maquette : Composite, BRVM 30, Prestige ; à défaut, les premiers indices disponibles. */
export function pickIndices(stocks) {
  const idx = (stocks || []).filter((s) => s.instrument_type === "indice");
  const find = (rx) => idx.find((s) => rx.test(`${s.ticker} ${s.name || ""}`));
  const chosen = [find(/composite|^brvmc$/i), find(/30/), find(/prestige|^brvmpr/i)].filter(Boolean);
  for (const s of idx) { if (chosen.length >= 3) break; if (!chosen.includes(s)) chosen.push(s); }
  return chosen.slice(0, 3);
}

function IndexCard({ stock, onOpen }) {
  const h = useLoad(() => api.history(stock.ticker, 30), [stock.ticker]);
  const closes = (h.data || []).map((p) => p.close);
  const up = (stock.variation ?? 0) >= 0;
  const color = up ? "var(--up)" : "var(--down)";
  return (
    <button className="idx-card" onClick={() => onOpen(stock.ticker)}>
      <div className="idx-top"><span>{stock.name || stock.ticker}</span><span className="muted small">pts</span></div>
      <div className="idx-main">
        <div>
          <div className="idx-val">{nf(stock.last_close, 2)}</div>
          <div className="idx-chg" style={{ color }}>{stock.variation == null ? "—" : `${stock.variation > 0 ? "▲ " : stock.variation < 0 ? "▼ " : ""}${pct(stock.variation, 2)}`}</div>
        </div>
        <svg width="120" height="40" viewBox="0 0 120 40" aria-hidden="true">
          <path d={path(closes, 120, 40, 4)} fill="none" stroke={color} strokeWidth="2" strokeLinejoin="round" strokeLinecap="round" />
        </svg>
      </div>
    </button>
  );
}

/** Tous les indices (les trois de tête ont déjà leur carte) : valeur et variation du jour, un clic ouvre la fiche. */
function AllIndices({ stocks, onOpen }) {
  const idx = (stocks || []).filter((s) => s.instrument_type === "indice").sort((a, b) => (a.name || a.ticker).localeCompare(b.name || b.ticker));
  const [open, setOpen] = useState(false);
  if (idx.length <= 3) return null;
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">Tous les indices ({idx.length})</div>
          <div className="muted small">Indice composite, BRVM 30, Prestige et indices sectoriels.</div>
        </div>
        <button className="ghost" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? "Masquer" : "Afficher"}</button>
      </div>
      {open && (
        <div className="idx-all">
          {idx.map((s) => (
            <button key={s.ticker} className="idx-chip" onClick={() => onOpen(s.ticker)}>
              <span className="idx-chip-name">{s.name || s.ticker}<small className="muted">{s.ticker}</small></span>
              <span className="idx-chip-val">{nf(s.last_close, 2)}</span>
              <span className={s.variation > 0 ? "up" : s.variation < 0 ? "down" : "muted"}>{s.variation == null ? "—" : `${s.variation > 0 ? "▲ " : s.variation < 0 ? "▼ " : ""}${pct(s.variation, 2)}`}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function IndexChart({ stock }) {
  const [period, setPeriod] = useState("3M");
  const h = useLoad(() => api.history(stock.ticker, 260), [stock.ticker]);
  const n = PERIODS.find(([k]) => k === period)[1];
  const rows = (h.data || []).slice(-n);
  const line = path(rows.map((p) => p.close), 720, 260, 24);
  const first = rows[0]?.close, last = rows[rows.length - 1]?.close;
  const perf = first && last ? ((last / first) - 1) * 100 : null;
  const long = period === "1A";
  const lab = (i) => (rows[i] ? (long ? monthYear : dayMonth)(rows[i].session_date) : "");
  return (
    <div className="card dash-chart">
      <div className="card-head">
        <div>
          <div className="card-title">{stock.name || stock.ticker}</div>
          <div className="muted small">Évolution sur la période sélectionnée{perf != null && <> · <strong className={perf >= 0 ? "up" : "down"}>{pct(perf, 2)}</strong></>}</div>
        </div>
        <div className="seg-soft" role="group" aria-label="Période">
          {PERIODS.map(([k]) => <button key={k} aria-pressed={period === k} className={period === k ? "on" : ""} onClick={() => setPeriod(k)}>{k}</button>)}
        </div>
      </div>
      {h.loading ? <p className="muted">Chargement…</p> : h.error ? <p className="muted">Historique indisponible : {h.error.message}</p> : (
        <>
          <svg viewBox="0 0 720 260" preserveAspectRatio="none" className="dash-svg" role="img" aria-label={`Courbe de ${stock.name || stock.ticker}`}>
            {[65, 130, 195].map((y) => <line key={y} x1="0" y1={y} x2="720" y2={y} stroke="var(--line-soft)" vectorEffect="non-scaling-stroke" />)}
            <path d={`${line} L720 260 L0 260 Z`} fill="var(--accent)" fillOpacity="0.10" />
            <path d={line} fill="none" stroke="var(--accent)" strokeWidth="2.5" strokeLinejoin="round" vectorEffect="non-scaling-stroke" />
          </svg>
          <div className="axis-row"><span>{lab(0)}</span><span>{lab(Math.floor(rows.length / 2))}</span><span>{lab(rows.length - 1)}</span></div>
        </>
      )}
    </div>
  );
}

function Sentiment({ news }) {
  const week = useMemo(() => {
    const items = news || [];
    const dated = items.filter((a) => a.published_at);
    if (!dated.length) return { items, label: "derniers articles collectés" };
    const end = new Date(Math.max(...dated.map((a) => +new Date(a.published_at))));
    const recent = dated.filter((a) => end - new Date(a.published_at) <= 7 * 86400000);
    return recent.length >= 5 ? { items: recent, label: "7 derniers jours" } : { items, label: "derniers articles collectés" };
  }, [news]);
  const rep = repartition(week.items);
  const latest = (news || []).slice(0, 3);
  return (
    <div className="card dash-side">
      <div>
        <div className="card-title">Sentiment des actualités</div>
        <div className="muted small">Analyse de texte, {week.label}</div>
      </div>
      {!rep ? <p className="muted">Aucun article noté pour le moment.</p> : (
        <>
          <div className="sent-bar" role="img" aria-label={`Répartition : ${rep.pos} % positif, ${rep.neu} % neutre, ${rep.neg} % négatif`}>
            <div style={{ width: `${rep.pos}%`, background: "var(--accent)" }} /><div style={{ width: `${rep.neu}%`, background: "#B9B7AC" }} /><div style={{ width: `${rep.neg}%`, background: "var(--down)" }} />
          </div>
          <div className="sent-legend">
            {[["pos", rep.pos], ["neu", rep.neu], ["neg", rep.neg]].map(([k, v]) => <div key={k}><span>{LABEL[k]}</span><strong>{v} %</strong></div>)}
          </div>
          <div className="muted small">{nf(rep.total)} article(s) notés</div>
        </>
      )}
      {latest.length > 0 && (
        <div className="news-mini">
          {latest.map((a) => (
            <a key={a.id} href={a.url} target="_blank" rel="noreferrer">
              <span className="news-t">{a.title}</span>
              <span className="muted small">{a.source}{a.published_at ? ` · ${a.published_at.slice(0, 10)}` : ""}</span>
            </a>
          ))}
        </div>
      )}
    </div>
  );
}

function Watchlist({ market: brut, stocks, sectorOf, sentOf, onOpen, onMarket }) {
  const market = useZones(brut);
  const [q, setQ] = useState("");
  const [all, setAll] = useState(false);
  const names = useMemo(() => Object.fromEntries((stocks || []).map((s) => [s.ticker, s.name])), [stocks]);
  const countryOf = useMemo(() => Object.fromEntries((stocks || []).map((s) => [s.ticker, s.country])), [stocks]);
  const rows = useMemo(() => (market || []).filter((r) => r.instrument_type === "action")
    .filter((r) => `${r.ticker} ${names[r.ticker] || ""}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => a.ticker.localeCompare(b.ticker)), [market, names, q]);
  const shown = all || q ? rows : rows.slice(0, 12);
  const maxR = Math.max(1, ...rows.map((r) => r.range_5_adjusted || 0));
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">Valeurs suivies — prévisions à 5 séances</div>
          <div className="muted small">La barre montre l'intervalle d'incertitude (90 %) ; le repère, la valeur centrale (le dernier cours : aucun modèle ne bat « le cours ne bouge pas »).</div>
        </div>
        <label className="search-box">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true"><circle cx="11" cy="11" r="7" /><path d="M20 20l-4-4" /></svg>
          <input type="search" placeholder="Rechercher une valeur ou un ticker" aria-label="Rechercher une valeur ou un ticker" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
      </div>
      <LegendeZones rows={rows} onOpen={onOpen} />
      <div className="scroll bare">
        <table className="watch">
          <thead><tr><th>Valeur</th><th>Secteur</th><th className="r">Cours (FCFA)</th><th className="r">Var. jour</th><th title="Part des séances que le titre a passées dans la zone où il est aujourd'hui (zones = écart à la droite de régression). Vert : il y séjourne souvent. ⚑ : vient d'atteindre une zone habituelle.">Zone canal</th><th style={{ minWidth: 230 }}>Prévision J+5 et intervalle</th><th>Sentiment</th></tr></thead>
          <tbody>
            {shown.map((r) => {
              const w = 20 + 60 * ((r.range_5_adjusted || 0) / maxR);
              const c = sentOf[r.ticker];
              return (
                <tr key={r.ticker} className="click" onClick={() => onOpen(r.ticker)}>
                  <td><div className="tk-row"><TickerLogo ticker={r.ticker} name={names[r.ticker]} size={36} /><button className="link tk-cell" onClick={(e) => { e.stopPropagation(); onOpen(r.ticker); }}><strong>{r.ticker} <Flag code={countryOf[r.ticker]} size={14} /></strong><span className="muted small">{names[r.ticker] || ""}</span></button></div></td>
                  <td className="muted">{sectorOf[r.ticker] || "—"}</td>
                  <td className="num">{nf(r.last_close, 2)}</td>
                  <td className={`num strong ${r.variation > 0 ? "up" : r.variation < 0 ? "down" : ""}`}>{r.variation == null ? "—" : `${r.variation > 0 ? "▲ " : r.variation < 0 ? "▼ " : ""}${pct(r.variation, 1)}`}</td>
                  <td><Pastille zc={r.zc} /></td>
                  <td>
                    <div className="fc-cell">
                      <div className="fc-track" title={r.range_5_adjusted == null ? "" : `± ${nf(r.range_5_adjusted, 1)} % à 90 %`}>
                        {r.range_5_adjusted != null && <><div className="fc-band" style={{ left: `${50 - w / 2}%`, width: `${w}%` }} /><div className="fc-mark" /></>}
                      </div>
                      <span className="fc-txt">{r.range_5_adjusted == null ? "—" : `± ${nf(r.range_5_adjusted, 1)} %`}{r.interval_widened && <i className="dot" title="Marge élargie : publication récente" />}</span>
                    </div>
                  </td>
                  <td>{c ? <span className={`pill-s ${c}`}>{LABEL[c]}</span> : <span className="muted">—</span>}</td>
                </tr>
              );
            })}
            {!shown.length && <tr><td colSpan="7" className="muted">Aucune valeur trouvée.</td></tr>}
          </tbody>
        </table>
      </div>
      <div className="card-foot">
        {!q && rows.length > 12 && <button className="ghost" onClick={() => setAll(!all)}>{all ? "Réduire la liste" : `Afficher les ${rows.length} valeurs`}</button>}
        <button className="ghost" onClick={onMarket}>Classement complet du marché →</button>
      </div>
    </div>
  );
}


/** Séance de référence : la plus récente ; seuls les titres cotés CE jour-là entrent dans les classements (une variation plus ancienne serait trompeuse). */
function Mouvements({ market, stocks, onOpen }) {
  const names = useMemo(() => Object.fromEntries((stocks || []).map((s) => [s.ticker, s.name])), [stocks]);
  const m = useMemo(() => {
    const acts = (market || []).filter((r) => r.instrument_type === "action");
    const day = acts.map((r) => r.last_date).sort().pop();
    const traded = acts.filter((r) => r.last_date === day && r.variation != null);
    const up = traded.filter((r) => r.variation > 0), down = traded.filter((r) => r.variation < 0), flat = traded.filter((r) => r.variation === 0);
    return { day, total: acts.length, traded: traded.length, up: up.length, down: down.length, flat: flat.length, absent: acts.length - traded.length,
      top: [...up].sort((a, b) => b.variation - a.variation).slice(0, 5), flop: [...down].sort((a, b) => a.variation - b.variation).slice(0, 5) };
  }, [market]);
  if (!m.day) return null;
  const jour = new Date(`${m.day}T00:00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long" });
  const box = (title, rows, cls) => (
    <div className="bx">
      <div className="bx-head"><span>{title}</span><span>Cours</span><span>Variation</span></div>
      {rows.map((r) => (
        <button key={r.ticker} className="bx-row" onClick={() => onOpen(r.ticker)} title={names[r.ticker] || ""}>
          <strong>{r.ticker.split(".")[0]}</strong><span>{nf(r.last_close, 0)}</span>
          <span className={`strong ${cls}`}>{pct(r.variation, 2)} {cls === "up" ? "▲" : "▼"}</span>
        </button>
      ))}
      {!rows.length && <div className="bx-row muted">Aucun titre.</div>}
    </div>
  );
  const ligne = (label, n, cls, tip) => (
    <div className="bx-row bx-stat" title={tip}><span className={cls}>{label}</span><strong>{n}</strong></div>
  );
  return (
    <div>
      <div className="muted small" style={{ marginBottom: 8 }}>Séance du {jour} · variation de la clôture par rapport à la séance précédente du titre</div>
      <div className="bx-grid">
        {box("TOP 5", m.top, "up")}
        {box("FLOP 5", m.flop, "down")}
        <div className="bx">
          <div className="bx-head"><span>ACTIVITÉ DE LA SÉANCE</span><span>Titres</span></div>
          {ligne("▲ En hausse", m.up, "up")}
          {ligne("▼ En baisse", m.down, "down")}
          {ligne("= Constantes", m.flat, "", "Clôture identique à la séance précédente")}
          {ligne("Non cotées", m.absent, "muted", "Aucune transaction à cette séance")}
          <div className="bx-row bx-stat bx-total"><span>Actions suivies</span><strong>{m.total}</strong></div>
        </div>
      </div>
    </div>
  );
}

/** Emprunts cotés non échus, avec un cours à la dernière collecte : ceux qu'on peut encore acheter sur le marché. */
function ObligationsOuvertes({ onMarket }) {
  const ob = useLoad(() => api.obligations().catch(() => null), []);
  const [all, setAll] = useState(false);
  const items = (ob.data?.items || []).filter((x) => !x.echue && x.cours > 0 && (x.annees_restantes == null || x.annees_restantes > 0));
  const cetteAnnee = (ob.data?.items || []).filter((x) => !x.echue && x.cours > 0 && x.annees_restantes === 0).length;
  const rows = [...items].sort((a, b) => (b.rendement_courant ?? -1) - (a.rendement_courant ?? -1) || a.code.localeCompare(b.code));
  const shown = all ? rows : rows.slice(0, 8);
  const d = ob.data?.date;
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">Obligations encore disponibles à l'achat</div>
          <div className="muted small">{ob.loading ? "Chargement…" : d ? <>Emprunts cotés non échus, cours du {new Date(`${d}T00:00:00`).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })} · {items.length} emprunt(s)</> : "Aucune cotation d'obligation en base."}</div>
        </div>
      </div>
      {items.length > 0 && (
        <div className="scroll bare">
          <table className="watch">
            <thead><tr><th>Emprunt</th><th>Catégorie</th><th className="r">Taux</th><th className="r">Échéance</th><th className="r">Cours (FCFA)</th><th className="r">Rendement courant</th></tr></thead>
            <tbody>
              {shown.map((x) => (
                <tr key={x.code}>
                  <td><strong>{x.code}</strong> <span className="muted small">{x.nom}</span></td>
                  <td className="muted">{{ etat: "État", prive: "Privée", regional: "Régionale" }[x.categorie] || "—"}</td>
                  <td className="num">{x.taux_nominal == null ? "—" : `${nf(x.taux_nominal, 2)} %`}</td>
                  <td className="num">{x.echeance ?? "—"}</td>
                  <td className="num">{nf(x.cours, 0)}</td>
                  <td className="num strong">{x.rendement_courant == null ? <span className="muted" title={x.raison_sans_rendement || ""}>—</span> : `${nf(x.rendement_courant, 2)} %`}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <div className="muted small" style={{ marginTop: 8 }}>
        Rendement courant = coupon annuel / cours (pas un rendement à l'échéance). « — » : donnée absente, non devinée.
        {cetteAnnee > 0 && <> {cetteAnnee} emprunt(s) à échéance cette année ne sont pas listés (date de remboursement exacte inconnue).</>}
      </div>
      <div className="card-foot">
        {rows.length > 8 && <button className="ghost" onClick={() => setAll(!all)}>{all ? "Réduire la liste" : `Afficher les ${rows.length} emprunts`}</button>}
        <button className="ghost" onClick={onMarket}>Toutes les obligations →</button>
      </div>
    </div>
  );
}

export default function Dashboard({ stocks, market, onOpen, onMarket }) {
  const indices = useMemo(() => pickIndices(stocks), [stocks]);
  const news = useLoad(() => api.latestNews(200).catch(() => []), []);
  const sectors = useLoad(() => api.sectors().catch(() => null), []);
  const sectorOf = useMemo(() => Object.fromEntries((sectors.data?.sectors || []).flatMap((s) => s.titles.map((t) => [t.ticker, s.name]))), [sectors.data]);
  const sentOf = useMemo(() => parTicker(news.data || []), [news.data]);
  const last = (stocks || []).map((s) => s.last_date).filter(Boolean).sort().pop();
  const date = last ? new Date(`${last}T00:00:00`).toLocaleDateString("fr-FR", { weekday: "long", day: "numeric", month: "long", year: "numeric" }) : "";
  return (
    <section className="page dash">
      <header className="page-head">
        <h1>Tableau de bord</h1>
        <p>Marché actions de la BRVM{date && <> · dernière séance : {date}</>}</p>
      </header>
      {indices.length > 0 && <div className="idx-grid" aria-label="Indices">{indices.map((s) => <IndexCard key={s.ticker} stock={s} onOpen={onOpen} />)}</div>}
      <AllIndices stocks={stocks} onOpen={onOpen} />
      <div className="dash-row">
        {indices[0] ? <IndexChart key={indices[0].ticker} stock={indices[0]} /> : <div className="card dash-chart"><p className="muted">Aucun indice en base.</p></div>}
        <Sentiment news={news.data} />
      </div>
      <Mouvements market={market} stocks={stocks} onOpen={onOpen} />
      <ObligationsOuvertes onMarket={onMarket} />
      <Watchlist market={market} stocks={stocks} sectorOf={sectorOf} sentOf={sentOf} onOpen={onOpen} onMarket={onMarket} />
    </section>
  );
}
