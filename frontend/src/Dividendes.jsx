import React, { useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { nf, pct, pctPlain, tone } from "./format.js";
import { useLoad } from "./useLoad.js";

const COLONNES = [
  ["code", "Titre", false], ["dernier_exercice", "Exercice", true], ["dernier_dividende", "Dividende (FCFA)", true],
  ["variation_pct", "Variation", true], ["rendement_pct", "Rendement", true], ["serie_payee", "Années payées d'affilée", true],
  ["croissance_annuelle_pct", "Croissance annuelle moy.", true], ["nb_exercices", "Exercices connus", true],
];
const jma = (iso) => (iso ? iso.split("-").reverse().join("/") : "—");

/** Barres du dividende par exercice, avec la variation sur l'exercice précédent au-dessus de chaque barre. */
function Barres({ annees }) {
  const pts = annees.filter((a) => a.dividende != null);
  if (!pts.length) return <p className="muted small">Aucun dividende renseigné pour ce titre.</p>;
  const W = Math.max(520, pts.length * 46 + 70), H = 250, L = 52, R = 12, T = 28, B = 34;
  const max = Math.max(...pts.map((p) => p.dividende)) * 1.12 || 1;
  const bw = Math.min(30, ((W - L - R) / pts.length) * 0.62);
  const x = (i) => L + ((i + 0.5) * (W - L - R)) / pts.length;
  const y = (v) => T + (1 - v / max) * (H - T - B);
  const graduations = [0, 0.25, 0.5, 0.75, 1].map((k) => k * max);
  return (
    <div className="scroll">
      <svg viewBox={`0 0 ${W} ${H}`} className="chart" style={{ minWidth: W }} role="img" aria-label="Dividende par action et par exercice">
        {graduations.map((g) => (
          <g key={g}>
            <line x1={L} x2={W - R} y1={y(g)} y2={y(g)} stroke="currentColor" opacity="0.12" />
            <text x={L - 6} y={y(g) + 4} textAnchor="end" className="axis">{nf(g, g < 100 ? 1 : 0)}</text>
          </g>
        ))}
        {pts.map((p, i) => (
          <g key={p.annee}>
            <rect x={x(i) - bw / 2} y={y(p.dividende)} width={bw} height={Math.max(1, y(0) - y(p.dividende))} rx="2"
              fill={p.variation_pct == null ? "#2b5fa8" : p.variation_pct >= 0 ? "#2f9e6e" : "#d6504a"}>
              <title>{`Exercice ${p.annee} : ${nf(p.dividende, 2)} FCFA par action${p.variation_pct != null ? ` (${pct(p.variation_pct)} sur l'exercice précédent)` : ""}${p.date_paiement ? ` · payé le ${jma(p.date_paiement)}` : ""}`}</title>
            </rect>
            <text x={x(i)} y={y(p.dividende) - 14} textAnchor="middle" className="axis">{nf(p.dividende, p.dividende < 100 ? 1 : 0)}</text>
            {p.variation_pct != null && <text x={x(i)} y={y(p.dividende) - 4} textAnchor="middle" className="axis" fill={p.variation_pct >= 0 ? "#2f9e6e" : "#d6504a"} style={{ fontSize: 9 }}>{p.variation_pct > 0 ? "+" : ""}{nf(p.variation_pct, 0)}%</text>}
            <text x={x(i)} y={H - 14} textAnchor="middle" className="axis">{p.annee}</text>
          </g>
        ))}
      </svg>
      <p className="legend"><span><i style={{ background: "#2f9e6e", transform: "none" }} />Hausse</span><span><i style={{ background: "#d6504a", transform: "none" }} />Baisse</span><span><i style={{ background: "#2b5fa8", transform: "none" }} />Premier exercice connu</span></p>
    </div>
  );
}

function Detail({ ticker, onOpen }) {
  const { data: d, loading, error } = useLoad(() => api.dividendesTitre(ticker), [ticker]);
  if (loading) return <div className="card"><p className="muted">Chargement…</p></div>;
  if (error) return <div className="card"><p className="muted">Dividendes indisponibles : {error.message}</p></div>;
  const r = d.resume;
  return (
    <div className="card">
      <div className="card-head">
        <div>
          <div className="card-title">{d.nom || d.ticker} <small className="muted">{d.ticker}</small></div>
          {r && <div className="muted small">{r.nb_exercices} exercices connus ({r.premier_exercice} à {r.dernier_exercice}) · {r.serie_payee} payé{r.serie_payee > 1 ? "s" : ""} d'affilée · {r.hausses} hausse{r.hausses > 1 ? "s" : ""}{r.croissance_annuelle_pct != null ? ` · croissance annuelle moyenne ${pct(r.croissance_annuelle_pct)}` : ""}</div>}
        </div>
        <button className="ghost" onClick={() => onOpen?.(d.ticker)}>Ouvrir la fiche</button>
      </div>
      <Barres annees={d.annees} />
      {d.annees.length > 0 && (
        <div className="scroll">
          <table>
            <thead><tr><th>Exercice</th><th className="r">Dividende (FCFA)</th><th className="r">Variation</th><th className="r">Indice (1er exercice = 100)</th><th className="r">Date de paiement</th></tr></thead>
            <tbody>{[...d.annees].reverse().map((a) => (
              <tr key={a.annee}>
                <td>{a.annee}</td><td className="num">{nf(a.dividende, 2)}</td>
                <td className={`num ${tone(a.variation_pct)}`}>{a.variation_pct == null ? "—" : pct(a.variation_pct)}</td>
                <td className="num">{nf(a.indice_base_100, 0)}</td><td className="num">{jma(a.date_paiement)}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Historique({ onOpen, cible }) {
  const { data: d, loading, error } = useLoad(() => api.dividendes(), []);
  const [tri, setTri] = useState({ k: "dernier_dividende", sens: -1 });
  const [sel, setSel] = useState(cible || null);
  const haut = useRef(null);
  const voir = (ticker) => { setSel(ticker); setTimeout(() => haut.current?.scrollIntoView({ behavior: "smooth", block: "start" }), 50); };   // la liste défile dans la page, pas dans la fenêtre
  const lignes = useMemo(() => {
    const f = [...(d?.titres || [])];
    const k = tri.k;
    return f.sort((a, b) => {
      const va = a[k], vb = b[k];
      if (va == null && vb == null) return 0;
      if (va == null) return 1;
      if (vb == null) return -1;
      return (typeof va === "string" ? va.localeCompare(vb) : va - vb) * tri.sens;
    });
  }, [d, tri]);
  const choix = useMemo(() => [...(d?.titres || [])].sort((a, b) => (a.nom || a.code).localeCompare(b.nom || b.code, "fr")), [d]);
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="muted">Dividendes indisponibles : {error.message}</p>;
  const choisi = sel || choix[0]?.ticker;
  return (
    <>
      <p className="muted">Dividende par action de chaque société et son évolution d'un exercice à l'autre. Clique sur une ligne pour voir l'historique.</p>
      <div className="div-recherche">
        <label htmlFor="div-titre"><strong>Société</strong></label>
        <select id="div-titre" value={choisi || ""} onChange={(e) => setSel(e.target.value)}>
          {choix.map((t) => <option key={t.ticker} value={t.ticker}>{t.nom ? `${t.nom} (${t.code})` : t.code}</option>)}
        </select>
        <span className="muted small">{choix.length} sociétés avec dividende</span>
      </div>
      {choisi && <div ref={haut} className="div-detail"><Detail key={choisi} ticker={choisi} onOpen={onOpen} /></div>}
      <div className="card">
        <div className="card-head">
          <div className="card-title">Toutes les sociétés ({lignes.length})</div>
        </div>
        <div className="scroll">
          <table className="div-table">
            <thead><tr>{COLONNES.map(([k, t, num]) => (
              <th key={k} className={num ? "r" : ""}>
                <button className="link" onClick={() => setTri((s) => ({ k, sens: s.k === k ? -s.sens : num ? -1 : 1 }))}>{t}{tri.k === k ? (tri.sens < 0 ? " ▼" : " ▲") : ""}</button>
              </th>))}</tr></thead>
            <tbody>{lignes.map((t) => (
              <tr key={t.ticker} className={`click${t.ticker === choisi ? " on" : ""}`} onClick={() => voir(t.ticker)}>
                <td><strong>{t.code}</strong> <small className="muted">{t.nom}</small></td>
                <td className="num">{t.dernier_exercice}</td><td className="num">{nf(t.dernier_dividende, 2)}</td>
                <td className={`num ${tone(t.variation_pct)}`}>{t.variation_pct == null ? "—" : pct(t.variation_pct)}</td>
                <td className="num">{t.rendement_pct == null ? "—" : pctPlain(t.rendement_pct, 2)}</td>
                <td className="num">{t.serie_payee}</td>
                <td className={`num ${tone(t.croissance_annuelle_pct)}`}>{t.croissance_annuelle_pct == null ? "—" : pct(t.croissance_annuelle_pct)}</td>
                <td className="num">{t.nb_exercices}</td>
              </tr>))}
            </tbody>
          </table>
        </div>
        {d.sans_dividende?.length > 0 && <p className="muted small">Sans dividende en base ({d.sans_dividende.length}) : {d.sans_dividende.join(", ")}.</p>}
        <p className="muted small">{d.note}</p>
      </div>
    </>
  );
}

const STATUTS = { "Payé": ["#E3F4EC", "#0B7A5A"], "Annoncé": ["#E6EEF9", "#2b5fa8"] };
const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const cle = (l) => l.detachement || l.paiement;
const jours = (iso, ref) => Math.round((new Date(`${iso}T00:00:00`) - new Date(`${ref}T00:00:00`)) / 86400000);
const moisDe = (iso) => `${MOIS[Number(iso.slice(5, 7)) - 1]} ${iso.slice(0, 4)}`;

function Statut({ s }) {
  const [bg, fg] = STATUTS[s] || ["#FFF1DC", "#7A4500"];
  return <span style={{ background: bg, color: fg, padding: "3px 9px", borderRadius: 999, fontSize: 12.5, fontWeight: 600, whiteSpace: "nowrap" }}>{s}</span>;
}

function Compteur({ n, t }) {
  return <div className="card" style={{ flex: "1 1 150px", textAlign: "center", padding: "14px 10px" }}><div style={{ fontSize: 28, fontWeight: 700 }}>{n}</div><div className="muted small">{t}</div></div>;
}

/** Calendrier des dividendes : compteurs, filtres, puis une ligne par dividende (société, détachement, paiement, montant, statut). */
function Calendrier({ onOpen, onHistorique }) {
  const { data: d, loading, error } = useLoad(() => api.dividendesCalendrier(), []);
  const [q, setQ] = useState("");
  const [periode, setPeriode] = useState("toutes");
  const [mois, setMois] = useState("");
  const [avecPaiement, setAvecPaiement] = useState(false);
  const aujourdhui = d?.date_du_jour;
  const lignes = d?.lignes || [];
  const stats = useMemo(() => {
    if (!aujourdhui) return null;
    const dt = (l) => l.detachement;
    const venir = lignes.filter((l) => l.statut === "Annoncé" || (l.paiement && l.paiement > aujourdhui));
    return {
      venir: venir.length,
      sept: lignes.filter((l) => dt(l) && jours(dt(l), aujourdhui) >= 0 && jours(dt(l), aujourdhui) <= 7).length,
      societes: new Set(lignes.map((l) => l.ticker)).size,
      trente: lignes.filter((l) => dt(l) && jours(dt(l), aujourdhui) < 0 && jours(dt(l), aujourdhui) >= -30).length,
      an: lignes.filter((l) => dt(l) && jours(dt(l), aujourdhui) <= -335 && jours(dt(l), aujourdhui) >= -365).length,
    };
  }, [lignes, aujourdhui]);
  const listeMois = useMemo(() => [...new Set(lignes.map(cle).filter(Boolean).map((x) => x.slice(0, 7)))].sort().reverse(), [lignes]);
  const filtrees = useMemo(() => {
    if (!aujourdhui) return [];
    const an = aujourdhui.slice(0, 4), ms = aujourdhui.slice(0, 7);
    const f = lignes.filter((l) => {
      const k = cle(l);
      if (!`${l.ticker} ${l.nom || ""}`.toLowerCase().includes(q.toLowerCase())) return false;
      if (avecPaiement && !l.paiement) return false;
      if (mois && !(k || "").startsWith(mois)) return false;
      if (periode === "avenir") return l.statut === "Annoncé" || (l.paiement && l.paiement > aujourdhui);
      if (periode === "semaine") return l.detachement && jours(l.detachement, aujourdhui) >= 0 && jours(l.detachement, aujourdhui) <= 7;
      if (periode === "mois") return (k || "").startsWith(ms);
      if (periode === "30j") return l.detachement && jours(l.detachement, aujourdhui) <= 0 && jours(l.detachement, aujourdhui) >= -30;
      if (periode === "annee") return (k || "").startsWith(an);
      return true;
    });
    return f.sort((a, b) => (periode === "avenir" ? 1 : -1) * (cle(a) || "").localeCompare(cle(b) || ""));
  }, [lignes, q, periode, mois, avecPaiement, aujourdhui]);
  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="muted">Calendrier indisponible : {error.message}</p>;
  const maj = lignes.map((l) => l.paiement || l.detachement).filter(Boolean).sort().pop();
  return (
    <>
      <p className="muted">Détachement et paiement des dividendes d'après les documents officiels de la BRVM.{maj && <> Dernière date connue : {jma(maj)}.</>}</p>
      <div style={{ display: "flex", flexWrap: "wrap", gap: 12, margin: "6px 0 14px" }}>
        <Compteur n={stats.venir} t="dividendes à venir" /><Compteur n={stats.sept} t="détachements sous 7 jours" />
        <Compteur n={stats.trente} t="détachés ces 30 derniers jours" /><Compteur n={stats.an} t="même période l'an dernier" />
        <Compteur n={stats.societes} t="sociétés recensées" />
      </div>
      <div className="card">
        <div className="div-filtres">
          <input type="search" placeholder="Rechercher une société…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher une société" />
          <select value={periode} onChange={(e) => setPeriode(e.target.value)} aria-label="Période">
            <option value="toutes">Toutes les échéances</option><option value="avenir">À venir</option><option value="semaine">Cette semaine</option>
            <option value="mois">Ce mois-ci</option><option value="30j">30 derniers jours</option><option value="annee">Cette année</option>
          </select>
          <select value={mois} onChange={(e) => setMois(e.target.value)} aria-label="Mois">
            <option value="">Tous les mois</option>{listeMois.map((m) => <option key={m} value={m}>{moisDe(`${m}-01`)}</option>)}
          </select>
          <label className="small"><input type="checkbox" checked={avecPaiement} onChange={(e) => setAvecPaiement(e.target.checked)} /> Date de paiement connue</label>
          <span className="muted small">{filtrees.length} résultat{filtrees.length > 1 ? "s" : ""}</span>
        </div>
        <div className="scroll">
          <table>
            <thead><tr><th>Société</th><th>Détachement</th><th>Paiement</th><th className="r">Montant par action</th><th>Statut</th></tr></thead>
            <tbody>
              {filtrees.length === 0 && <tr><td colSpan={5} className="muted">Aucun dividende ne correspond à ces filtres.</td></tr>}
              {filtrees.map((l) => (
                <tr key={`${l.ticker}-${l.exercice}`}>
                  <td>
                    <strong>{l.nom || l.code}</strong> <small className="muted">{l.code}</small>
                    <div className="small"><button className="link" onClick={() => onHistorique(l.ticker)}>Historique des dividendes</button> · <button className="link" onClick={() => onOpen?.(l.ticker)}>Fiche</button></div>
                  </td>
                  <td>{jma(l.detachement)}</td>
                  <td>{l.paiement ? jma(l.paiement) : <span className="muted">Non communiquée</span>}</td>
                  <td className="num">{nf(l.net, 2)} FCFA<div className="muted small">net · exercice {l.exercice}{l.brut ? ` · brut ${nf(l.brut, 2)}` : ""}</div></td>
                  <td><Statut s={l.statut} /></td>
                </tr>))}
            </tbody>
          </table>
        </div>
        {d.exercices_sans_date > 0 && <p className="muted small">{d.exercices_sans_date} exercices ont un montant (Sika) mais aucune date dans les documents de la BRVM : ils figurent dans l'onglet « Historique par société ».</p>}
        <p className="muted small">{d.note}</p>
      </div>
    </>
  );
}

export default function Dividendes({ onOpen }) {
  const [onglet, setOnglet] = useState("calendrier");
  const [cible, setCible] = useState(null);
  return (
    <section className="page">
      <h2>Dividendes</h2>
      <div className="tabs2 hub" role="tablist">
        <button role="tab" aria-selected={onglet === "calendrier"} className={onglet === "calendrier" ? "on" : ""} onClick={() => setOnglet("calendrier")}>Calendrier</button>
        <button role="tab" aria-selected={onglet === "historique"} className={onglet === "historique" ? "on" : ""} onClick={() => setOnglet("historique")}>Historique par société</button>
      </div>
      {onglet === "calendrier"
        ? <Calendrier onOpen={onOpen} onHistorique={(t) => { setCible(t); setOnglet("historique"); }} />
        : <Historique key={cible || "tous"} onOpen={onOpen} cible={cible} />}
    </section>
  );
}
