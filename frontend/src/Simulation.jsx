import React, { useEffect, useMemo, useRef, useState } from "react";
import { api } from "./api.js";
import { ConeChart } from "./Charts.jsx";
import { compact, fcfa, nf, pct, tone } from "./format.js";

const HORIZONS = [[5, "1 semaine"], [20, "1 mois"], [60, "3 mois"], [120, "6 mois"], [250, "1 an"], [1250, "5 ans"], [2500, "10 ans"]];
const PLANS = [["unique", "Tout d'un coup", "tout le budget est investi le premier jour"], ["mensuel", "Un peu chaque mois", "le budget est partagé en versements égaux, un par mois"], ["annuel", "Un peu chaque année", "le budget est partagé en versements égaux, un par an"]];
const KEY = "brvm.simulation.v1";
const UNITES = [[1, "séances (jours de bourse)"], [5, "semaines"], [21, "mois"], [250, "ans"]];   // séances de bourse par unité
const fmtHorizon = (h) => {
  if (h >= 250) { const a = h / 250; return `${Number.isInteger(a) ? a : nf(a, 1)} an${a >= 2 ? "s" : ""}`; }
  if (h >= 21) { const m = Math.round(h / 21); return `${m} mois`; }
  if (h % 5 === 0) return `${h / 5} semaine${h > 5 ? "s" : ""}`;
  return `${h} séance${h > 1 ? "s" : ""}`;
};

const MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"];
const joursDans = (a, m) => new Date(a, m, 0).getDate();

/** Date en trois listes : jour, mois, année. Renvoie « AAAA-MM-JJ » dès que les trois sont choisis (« » sinon). `facultatif` ajoute « — ». */
function DateFr({ value, onChange, anneeMin, anneeMax, label, facultatif = false }) {
  const [a0, m0, j0] = value ? value.split("-").map(Number) : [0, 0, 0];
  const [j, setJ] = useState(j0), [m, setM] = useState(m0), [a, setA] = useState(a0);
  useEffect(() => { const [aa, mm, jj] = value ? value.split("-").map(Number) : [0, 0, 0]; setJ(jj); setM(mm); setA(aa); }, [value]);
  const emit = (jj, mm, aa) => {
    if (jj && mm && aa) { const jx = Math.min(jj, joursDans(aa, mm)); onChange(`${aa}-${String(mm).padStart(2, "0")}-${String(jx).padStart(2, "0")}`); }
    else if (!jj && !mm && !aa) onChange("");
  };
  const annees = []; for (let y = anneeMax; y >= anneeMin; y--) annees.push(y);
  const vide = <option value="0">—</option>;
  return (
    <div className="sim-date" role="group" aria-label={label}>
      <select aria-label={`${label} : jour`} value={j || 0} onChange={(e) => { const v = Number(e.target.value); setJ(v); emit(v, m, a); }}>
        {vide}{Array.from({ length: m && a ? joursDans(a, m) : 31 }, (_, i) => <option key={i + 1} value={i + 1}>{i + 1}</option>)}</select>
      <select aria-label={`${label} : mois`} value={m || 0} onChange={(e) => { const v = Number(e.target.value); setM(v); emit(j, v, a); }}>
        {vide}{MOIS.map((n, i) => <option key={n} value={i + 1}>{n}</option>)}</select>
      <select aria-label={`${label} : année`} value={a || 0} onChange={(e) => { const v = Number(e.target.value); setA(v); emit(j, m, v); }}>
        {vide}{annees.map((y) => <option key={y} value={y}>{y}</option>)}</select>
      {facultatif && value && <button type="button" className="ghost" onClick={() => { setJ(0); setM(0); setA(0); onChange(""); }}>Effacer</button>}
    </div>
  );
}
const ANNEE = new Date().getFullYear();
const isoIl = (ans) => { const d = new Date(); d.setFullYear(d.getFullYear() - ans); return d.toISOString().slice(0, 10); };
const isoDans = (seances) => { const d = new Date(Date.now() + seances * (365.25 / 250) * 86400000); return d.toISOString().slice(0, 10); };
const RACCOURCIS_HORIZON = [[5, "1 semaine"], [20, "1 mois"], [60, "3 mois"], [120, "6 mois"], [250, "1 an"], [1250, "5 ans"], [2500, "10 ans"]];
/** Rangée de raccourcis : un clic remplit la date, qui reste modifiable à la main. */
const Raccourcis = ({ items, onPick, label }) => (
  <div className="sim-chips" role="group" aria-label={label}><small className="muted">Raccourcis :</small>
    {items.map(([v, l]) => <button type="button" key={l} className="chip-b" onClick={() => onPick(v)}>{l}</button>)}</div>
);
const seancesJusquau = (iso) => Math.max(0, Math.round(((new Date(iso) - new Date()) / 86400000) * (250 / 365.25)));

const digits = (s) => String(s).replace(/\D/g, "");

function loadSaved() {
  try { return JSON.parse(localStorage.getItem(KEY) || "null"); } catch { return null; }
}

export default function Simulation({ stocks, preset, onPresetUsed, onOpen }) {
  const actions = useMemo(() => (stocks || []).filter((s) => s.instrument_type === "action"), [stocks]);
  const saved = useMemo(loadSaved, []);
  const [rows, setRows] = useState(saved?.rows?.length ? saved.rows : null);
  const [horizon, setHorizon] = useState(saved?.horizon ?? 60);
  const [years, setYears] = useState(saved?.years ?? 3);
  const [sgiRate, setSgiRate] = useState(saved?.sgiRate ?? "1");
  const [tax, setTax] = useState(saved?.tax ?? "0");
  const [sgiName, setSgiName] = useState(saved?.sgiName ?? "");
  const [sgis, setSgis] = useState([]);
  const [plan, setPlan] = useState(saved?.plan ?? "unique");
  const [reinv, setReinv] = useState(saved?.reinv ?? true);
  const [duree, setDuree] = useState(saved?.duree ?? 5);
  const [retenue, setRetenue] = useState(saved?.retenue ?? "0");
  const [rej, setRej] = useState(null);
  const [rejErr, setRejErr] = useState(null);
  const [rejBusy, setRejBusy] = useState(false);
  const [rejSig, setRejSig] = useState("");
  const [yearsFrom, setYearsFrom] = useState(() => isoIl(saved?.years ?? 3));   // début de l'historique affiché (date)
  const [cible, setCible] = useState(() => isoDans(saved?.horizon ?? 60));     // date visée pour la fourchette
  const perso = true;                                                         // le rejeu part toujours de dates (modifiables)
  const [dDebut, setDDebut] = useState(saved?.dDebut || isoIl(saved?.duree ?? 5));
  const [dFin, setDFin] = useState(saved?.dFin ?? "");
  const [tab, setTab] = useState("rejeu");
  const [guide, setGuide] = useState(() => { try { return localStorage.getItem("brvm.sim.guide") !== "ferme"; } catch { return true; } });
  const toggleGuide = (open) => { setGuide(open); try { localStorage.setItem("brvm.sim.guide", open ? "ouvert" : "ferme"); } catch { /* stockage indisponible */ } };
  const [res, setRes] = useState(null);
  const [err, setErr] = useState(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => { api.sgi().then((d) => setSgis(d.sgis.filter((x) => x.conditions?.courtage_pct != null))).catch(() => {}); }, []);
  useEffect(() => {   // exemple de départ : quelques grands titres s'ils sont en base
    if (rows || !actions.length) return;
    const want = ["SNTS.SN", "SGBC.CI", "ORAC.CI"].filter((t) => actions.some((s) => s.ticker === t));
    setRows((want.length ? want : [actions[0].ticker]).map((ticker) => ({ ticker, amount: "1000000" })));
  }, [actions, rows]);
  useEffect(() => { if (preset) { setSgiRate(String(preset.rate)); setSgiName(preset.name); onPresetUsed?.(); } }, [preset]); // eslint-disable-line react-hooks/exhaustive-deps

  const list = rows || [];
  const total = list.reduce((a, r) => a + (Number(r.amount) || 0), 0);
  const valid = list.filter((r) => r.ticker && Number(r.amount) > 0 && actions.some((s) => s.ticker === r.ticker.toUpperCase()));
  const setRow = (i, patch) => setRows(list.map((r, k) => (k === i ? { ...r, ...patch } : r)));

  const run = async (over = {}) => {
    const h = over.horizon ?? horizon, y = over.years ?? years, hf = over.historyFrom ?? yearsFrom;
    if (!valid.length) { setErr(new Error("Ajoutez au moins un titre de la liste avec un montant.")); return; }
    setBusy(true); setErr(null);
    try {
      const r = await api.simulation({ positions: valid.map((x) => `${x.ticker.toUpperCase()}:${x.amount}`).join(","), horizon: h,
        sgiRate: Number(String(sgiRate).replace(",", ".")) || 0, taxRate: Number(String(tax).replace(",", ".")) || 0, years: y, historyFrom: hf || null });
      setRes(r);
      try { localStorage.setItem(KEY, JSON.stringify({ rows: list, horizon: h, years: y, sgiRate, tax, sgiName })); } catch { /* stockage indisponible */ }
    } catch (e) { setErr(e); setRes(null); } finally { setBusy(false); }
  };
  const seqRej = useRef(0);   // seule la dernière demande a le droit d'afficher son résultat (évite qu'une réponse lente écrase la bonne)
  const reglages = (over = {}) => JSON.stringify([valid.map((x) => `${x.ticker.toUpperCase()}:${x.amount}`), over.plan ?? plan, over.reinv ?? reinv, over.duree ?? duree,
    String(retenue), String(sgiRate), String(tax), over.perso ?? perso, dDebut, dFin]);
  const rejouer = async (over = {}) => {
    const p = over.plan ?? plan, ri = over.reinv ?? reinv, d = over.duree ?? duree, sig = reglages(over), n = ++seqRej.current;
    if (!valid.length) { setRejErr(new Error("Ajoutez au moins un titre de la liste avec un montant.")); return; }
    const pp = over.perso ?? perso;
    if (pp && !dDebut) { setRejErr(new Error("Choisissez la date de début.")); return; }
    if (pp && dFin && dFin <= dDebut) { setRejErr(new Error("La date de fin doit être après la date de début.")); return; }
    setRejBusy(true); setRejErr(null);
    try {
      const r = await api.rejeu({ positions: valid.map((x) => `${x.ticker.toUpperCase()}:${x.amount}`).join(","), plan: p, reinvestir: ri, annees: d, debut: pp ? dDebut : null, fin: pp && dFin ? dFin : null,
        retenue: Number(String(retenue).replace(",", ".")) || 0, sgiRate: Number(String(sgiRate).replace(",", ".")) || 0, taxRate: Number(String(tax).replace(",", ".")) || 0 });
      if (n !== seqRej.current) return;
      setRej(r); setRejSig(sig);
      try { localStorage.setItem(KEY, JSON.stringify({ rows: list, horizon, years, sgiRate, tax, sgiName, plan: p, reinv: ri, duree: d, retenue, perso: pp, dDebut, dFin })); } catch { /* stockage indisponible */ }
    } catch (e) { if (n === seqRej.current) { setRejErr(e); setRej(null); } } finally { if (n === seqRej.current) setRejBusy(false); }
  };
  const pick = (setter, key) => (v) => { setter(v); if (res) run({ [key]: v }); };

  const sgiSel = (
    <select value={sgiName} aria-label="SGI" onChange={(e) => { const s = sgis.find((x) => x.name === e.target.value); setSgiName(e.target.value); if (s) setSgiRate(String(s.conditions.courtage_pct)); }}>
      <option value="">Saisie libre</option>
      {sgis.map((s) => <option key={s.id} value={s.name}>{s.name} — {nf(s.conditions.courtage_pct, 2)} %</option>)}
    </select>);
  const choix = (valeur, options, onChange, label) => (
    <div className="sim-seg" role="radiogroup" aria-label={label}>
      {options.map(([v, l]) => <button key={String(v)} type="button" role="radio" aria-checked={valeur === v} className={valeur === v ? "on" : ""} onClick={() => onChange(v)}>{l}</button>)}
    </div>);
  const shown = tab === "projection" ? { res, err } : { res: rej, err: rejErr };

  return (
    <section className="page">
      <header className="page-head">
        <h2>Simulation d'investissement</h2>
        <p>Un simulateur pour comprendre ce que rapporte (ou coûte) un placement en actions de la BRVM, sans risquer d'argent.</p>
      </header>
      <details className="sim-guide" open={guide} onToggle={(e) => { if (e.currentTarget.open !== guide) toggleGuide(e.currentTarget.open); }}>
        <summary>Comment ça marche ?</summary>
        <ol>
          <li><b>Composez votre portefeuille (à gauche).</b> Choisissez des actions et indiquez combien vous mettez dans chacune. Pour « Et si j'avais investi ? » avec des versements mensuels ou annuels, ce montant est celui de chaque versement.</li>
          <li><b>Choisissez votre question (onglets à droite).</b>
            <ul>
              <li><i>« Et si j'avais investi ? »</i> : on rejoue le passé avec les vrais cours. Exemple : « avec 1 000 000 FCFA placés il y a 5 ans, combien aurais-je aujourd'hui ? »</li>
              <li><i>« Où pourrait aller mon portefeuille ? »</i> : on estime une fourchette probable pour sa valeur à venir, d'après la façon dont il a varié par le passé.</li>
            </ul></li>
          <li><b>Cliquez sur le bouton vert.</b> Le résultat s'affiche d'abord en une phrase, puis en détail.</li>
        </ol>
        <p className="muted small">Les frais de courtage (ce que prend votre société de bourse) sont pris en compte. Les résultats passés ne garantissent pas les résultats futurs : c'est un outil pour apprendre, pas un conseil d'investissement.</p>
      </details>

      <div className="sim-grid">
        <aside className="card sim-portfolio">
          <div className="sim-head"><h3>Portefeuille</h3><span className="muted small">{list.length} ligne{list.length > 1 ? "s" : ""}</span></div>
          <datalist id="sim-titles">{actions.map((s) => <option key={s.ticker} value={s.ticker}>{s.name}</option>)}</datalist>
          <div className="sim-cols" aria-hidden="true"><span>Titre</span><span>{tab === "rejeu" && plan !== "unique" ? `Montant ${plan === "mensuel" ? "par mois" : "par an"} (FCFA)` : "Montant (FCFA)"}</span><span /></div>
          {list.map((r, i) => {
            const known = actions.find((s) => s.ticker === r.ticker.toUpperCase());
            return (
              <div className="sim-line" key={i}>
                <div className="sim-cell">
                  <input list="sim-titles" value={r.ticker} placeholder="ex. SNTS.SN" aria-label="Titre" className={r.ticker && !known ? "bad" : ""} onChange={(e) => setRow(i, { ticker: e.target.value.toUpperCase() })} />
                  <small className={r.ticker && !known ? "err" : "muted"}>{known ? (known.name || "") : r.ticker ? "Titre inconnu" : "\u00a0"}</small>
                </div>
                <div className="sim-cell">
                  <input inputMode="numeric" className="r" value={r.amount ? nf(Number(r.amount)) : ""} placeholder="0" aria-label="Montant en FCFA" onChange={(e) => setRow(i, { amount: digits(e.target.value) })} />
                  <small className="muted r">{total > 0 && Number(r.amount) > 0 ? `${nf((100 * Number(r.amount)) / total, 1)} %` : "\u00a0"}</small>
                </div>
                <button className="x" aria-label="Retirer cette ligne" onClick={() => setRows(list.filter((_, k) => k !== i))}>×</button>
              </div>
            );
          })}
          <div className="sim-tools">
            <button className="ghost" onClick={() => setRows([...list, { ticker: "", amount: "" }])} disabled={list.length >= 15}>+ Ajouter un titre</button>
            {list.length > 1 && total > 0 && (
              <button className="ghost" onClick={() => { const each = String(Math.floor(total / list.length / 1000) * 1000); setRows(list.map((r) => ({ ...r, amount: each }))); }}>Répartir également</button>
            )}
          </div>
          <div className="sim-total"><span>{tab === "rejeu" && plan !== "unique" ? (plan === "mensuel" ? "Total chaque mois" : "Total chaque année") : "Total investi"}</span><strong>{fcfa(total)}</strong></div>

          <h4 className="sim-sub">Frais de courtage</h4>
          <p className="muted small sim-hint">Ce que prend votre société de bourse (SGI) à chaque achat et chaque vente. Choisissez la vôtre, ou saisissez ses taux.</p>
          <label className="sim-f"><span>Société de bourse</span>{sgiSel}</label>
          <div className="sim-two">
            <label className="sim-f"><span>Courtage (%)</span><input inputMode="decimal" value={sgiRate} onChange={(e) => { setSgiRate(e.target.value); setSgiName(""); }} /></label>
            <label className="sim-f"><span>Taxe sur le courtage (%)</span><input inputMode="decimal" value={tax} onChange={(e) => setTax(e.target.value)} /></label>
          </div>
          <p className="muted small sim-note">S'y ajoutent les commissions de la BRVM (0,2 %) et du dépositaire DC/BR (0,1 %), à l'achat comme à la vente.</p>
        </aside>

        <div className="results">
          <div className="sim-tabs" role="tablist" aria-label="Type de simulation">
            <button role="tab" aria-selected={tab === "rejeu"} className={tab === "rejeu" ? "on" : ""} onClick={() => setTab("rejeu")}>Et si j'avais investi ?</button>
            <button role="tab" aria-selected={tab === "projection"} className={tab === "projection" ? "on" : ""} onClick={() => setTab("projection")}>Où pourrait aller mon portefeuille ?</button>
          </div>

          {tab === "projection" ? (
            <div className="card sim-params">
              <p className="sim-q">Combien pourrait valoir mon portefeuille dans quelque temps ?</p>
              <p className="muted small">On regarde comment ce portefeuille a varié par le passé pour estimer une fourchette probable. C'est une zone d'incertitude, pas une prévision : on ne dit pas s'il montera ou baissera.</p>
              <div className="sim-bar">
                <div className="sim-f sim-wide"><span>Jusqu'à quelle date ?</span>
                  <DateFr value={cible} label="Date visée" anneeMin={ANNEE} anneeMax={ANNEE + 10}
                    onChange={(d) => { setCible(d); if (d) { const sc = seancesJusquau(d); if (sc >= 5) pick(setHorizon, "horizon")(Math.min(2500, sc)); } }} />
                  <small className="muted">{cible && seancesJusquau(cible) < 5 ? "Date trop proche : au moins une semaine." : `Soit environ ${fmtHorizon(horizon)} de bourse (de 1 semaine à 10 ans).`}</small>
                  <Raccourcis items={RACCOURCIS_HORIZON} label="Durées usuelles" onPick={(h) => { setCible(isoDans(h)); pick(setHorizon, "horizon")(h); }} />
                </div>
                <div className="sim-f sim-wide"><span>Historique montré sur le graphique : depuis le</span>
                  <DateFr value={yearsFrom} label="Début de l'historique" anneeMin={1998} anneeMax={ANNEE} onChange={(d) => { setYearsFrom(d); if (d && res) run({ historyFrom: d }); }} />
                  <Raccourcis items={[[1, "1 an"], [3, "3 ans"], [5, "5 ans"], [10, "10 ans"], [20, "20 ans"]]} label="Historiques usuels"
                    onPick={(n) => { setYears(n); setYearsFrom(isoIl(n)); if (res) run({ years: n, historyFrom: isoIl(n) }); }} />
                </div>
                <button className="primary" onClick={() => run()} disabled={busy}>{busy ? "Calcul…" : "Estimer la fourchette"}</button>
              </div>
            </div>
          ) : (
            <div className="card sim-params">
              <p className="sim-q">Si j'avais investi ce budget dans ces actions, combien aurais-je aujourd'hui ?</p>
              <p className="muted small">On rejoue l'histoire avec les vrais cours : achats, frais, dividendes reçus. Si vous choisissez « chaque mois » ou « chaque année », le montant saisi est celui de chaque versement.</p>
              <div className="sim-bar">
                <div className="sim-f"><span>Comment investir ?</span>
                  {choix(plan, PLANS.map(([k, l]) => [k, PLANS.find(([x]) => x === k)[1]]), (k) => { setPlan(k); if (rej) rejouer({ plan: k }); }, "Mode d'investissement")}</div>
                <div className="sim-f"><span>Les dividendes reçus sont…</span>
                  {choix(reinv, [[true, "Réinvestis en actions"], [false, "Gardés en espèces"]], (v) => { setReinv(v); if (rej) rejouer({ reinv: v }); }, "Dividendes")}</div>
                <div className="sim-f sim-wide"><span>Période du placement</span>
                  <div className="sim-ligne-date"><b>Du</b>
                    <DateFr value={dDebut} label="Date de début" anneeMin={1998} anneeMax={ANNEE} onChange={setDDebut} /></div>
                  <div className="sim-ligne-date"><b>Au</b>
                    <DateFr value={dFin} label="Date de fin" anneeMin={1998} anneeMax={ANNEE} facultatif onChange={setDFin} /></div>
                  <small className="muted">Choisissez le jour, le mois et l'année. Fin vide = jusqu'au dernier cours.</small>
                  <Raccourcis items={[[1, "il y a 1 an"], [3, "il y a 3 ans"], [5, "il y a 5 ans"], [10, "il y a 10 ans"], [15, "il y a 15 ans"], [20, "il y a 20 ans"]]} label="Débuts usuels"
                    onPick={(n) => { setDDebut(isoIl(n)); setDFin(""); }} />
                </div>
                <button className="primary" onClick={() => rejouer()} disabled={rejBusy}>{rejBusy ? "Calcul…" : "Voir le résultat"}</button>
              </div>
              <p className="sim-explique">{(() => {
                if (plan === "unique" || !total) return `Vous investissez ${fcfa(total)} en une seule fois, le premier jour${dDebut ? ` (${dDebut})` : ""}.`;
                // Dates choisies : le 1er versement a lieu le jour du début, puis chaque mois (ou année) jusqu'à la date de fin INCLUSE, comme le
                // calcul du rejeu (Aug 14 -> Dec 14 = 5 versements : 14/08, 14/09, 14/10, 14/11, 14/12). Sans dates : durée en années.
                const nbDates = () => {
                  const d0 = new Date(`${dDebut}T00:00:00`), f = new Date(dFin ? `${dFin}T00:00:00` : new Date());
                  let n = 0;
                  for (let k = 0; k < 1000; k++) {
                    const c = new Date(d0);
                    if (plan === "mensuel") c.setMonth(d0.getMonth() + k); else c.setFullYear(d0.getFullYear() + k);
                    if (c > f) break;
                    n++;
                  }
                  return n;
                };
                const nb = perso && dDebut ? Math.max(1, nbDates()) : Math.max(1, Math.round(duree * (plan === "mensuel" ? 12 : 1)));
                return `Vous versez ${fcfa(total)} ${plan === "mensuel" ? "chaque mois" : "chaque année"}, ${perso && dDebut ? `du ${dDebut} au ${dFin || "dernier cours"}` : `pendant ${duree} an${duree > 1 ? "s" : ""}`} : environ ${nb} versements, soit ${fcfa(total * nb)} au total.`;
              })()}{" "}{reinv ? "Chaque dividende reçu sert à racheter des actions du même titre." : "Les dividendes reçus restent en espèces, sans intérêt."}</p>
              <details className="sim-avance"><summary>Options avancées</summary>
                <label className="sim-f" title="Les dividendes de la base sont déjà nets de la retenue à la source.">
                  <span>Retenue supplémentaire sur les dividendes (%)</span><input inputMode="decimal" value={retenue} onChange={(e) => setRetenue(e.target.value)} /></label>
                <p className="muted small">Laissez 0 : les dividendes de la base sont déjà nets de l'impôt sur les dividendes (IRVM). Ne remplissez ce champ que pour une retenue en plus.</p>
              </details>
            </div>
          )}

          {shown.err && <div className="alert">{shown.err.message}</div>}
          {!shown.res && !shown.err && <div className="card empty"><h3>Le résultat apparaîtra ici</h3><p className="muted">À gauche, vérifiez vos actions et vos montants. Ici, réglez la question, puis cliquez sur le bouton vert.</p></div>}
          {tab === "projection" && res && <Result r={res} onOpen={onOpen} />}
          {tab === "rejeu" && rej && reglages() !== rejSig && !rejBusy && (
            <div className="alert">Vous avez modifié les réglages ou le portefeuille depuis ce résultat : il ne correspond plus à ce qui est affiché à gauche.{" "}
              <button className="ghost" onClick={() => rejouer()}>Mettre à jour</button></div>
          )}
          {tab === "rejeu" && rej && <Rejeu r={rej} />}
        </div>
      </div>
    </section>
  );
}

function Result({ r, onOpen }) {
  const lo = (r.lower / r.value_now - 1) * 100, up = (r.upper / r.value_now - 1) * 100;
  const hLabel = fmtHorizon(r.horizon);
  const kpis = [
    ["Valeur aujourd'hui", fcfa(r.value_now), `titres ${compact(r.invested)} · frais d'achat ${compact(r.fees_buy)} · reste ${nf(r.cash_left)}`],
    [`Fourchette probable dans ${hLabel}`, `${compact(r.lower)} – ${compact(r.upper)}`, `${pct(lo)} / ${pct(up)} · aujourd'hui ${compact(r.value_now)}`],
    ["Hausse pour couvrir les frais", pct(r.breakeven_pct), `il faut gagner au moins cela pour ne rien perdre en frais d'achat et de vente (${nf(r.fee_rate_pct, 2)} % par ordre)`],
    ["Agitation du portefeuille", r.annual_vol == null ? "—" : `${nf(r.annual_vol, 1)} % par an`, r.max_drawdown == null ? "" : `variation typique sur un an ; pire baisse subie sur la période affichée : ${pct(r.max_drawdown)}`],
  ];
  return (
    <>
      <div className="sim-verdict"><p>Dans <b>{hLabel}</b>, votre portefeuille, qui vaut aujourd'hui <b>{fcfa(Math.round(r.value_now))}</b>, devrait valoir <b>entre {fcfa(Math.round(r.lower))} et {fcfa(Math.round(r.upper))}</b> dans 9 cas sur 10,
        d'après la façon dont il a varié par le passé ({pct(lo)} à {pct(up)}).</p>
        <p className="muted small">Cela ne dit pas s'il va monter ou baisser : seulement l'ampleur probable des variations.</p></div>
      <div className="kpi-row">{kpis.map(([l, v, s]) => <div className="kpi big" key={l}><span className="muted">{l}</span><b>{v}</b><small className="muted">{s}</small></div>)}</div>
      {r.warnings.map((w) => <div className="alert" key={w}>{w}</div>)}
      <div className="card">
        <div className="card-head"><div><h3>Évolution du portefeuille</h3>
          <p className="muted small">À gauche, la valeur qu'aurait eue votre portefeuille d'aujourd'hui sur les cours passés. À droite, la zone bleutée est la fourchette probable (9 cas sur 10) ; le pointillé part de la valeur d'aujourd'hui, sans direction annoncée.</p></div></div>
        <ConeChart history={r.history} cone={r.cone} now={r.value_now} />
        <p className="legend inline"><span><i className="sw line" />Valeur passée</span><span><i className="sw band" />Fourchette probable (9 cas sur 10)</span><span><i className="sw dash" />Valeur d'aujourd'hui</span></p>
      </div>
      <div className="card read">
        <h3>Comment lire ce résultat</h3>
        <ul>
          <li>Sur le passé, 9 fois sur 10, un portefeuille comme le vôtre a varié entre <strong className="down">{pct(lo)}</strong> et <strong className="up">{pct(up)}</strong> sur {hLabel}
            {" "}({compact(r.lower)} à {compact(r.upper)} FCFA). Ce n'est pas une prévision de hausse ou de baisse.</li>
          <li>Si vous vendiez aujourd'hui, vous récupéreriez environ <strong>{fcfa(Math.round(r.net_if_sold))}</strong> après frais de vente : il faut une hausse de {nf(r.breakeven_pct, 1)} % pour être à l'équilibre.</li>
          {r.line_lower_pct != null && r.lines.length > 1 && <li>Prises séparément, vos lignes auraient une fourchette moyenne de {pct(r.line_lower_pct)} / {pct(r.line_upper_pct)} : la diversification {Math.abs(lo) < Math.abs(r.line_lower_pct) ? "réduit" : "ne réduit pas"} le risque de baisse.</li>}
          {r.coverage != null && <li className={r.coverage < 0.8 ? "warn" : ""}>Test de fiabilité : dans {Math.round(r.coverage * 100)} % des cas passés, la valeur réelle est bien tombée dans une fourchette calculée de la même façon (l'idéal est 90 %).</li>}
        </ul>
      </div>
      <div className="card flush">
        <div className="scroll bare">
          <table className="clean">
            <thead><tr><th>Titre</th><th>Secteur</th><th className="r">Quantité</th><th className="r">Cours</th><th className="r">Valeur</th><th className="r">Poids</th>
              <th className="r" title="Fourchette probable de cette ligne prise seule (9 cas sur 10)">Cas bas</th><th className="r">Cas haut</th></tr></thead>
            <tbody>
              {r.lines.map((l) => (
                <tr key={l.ticker} className="click" onClick={() => onOpen?.(l.ticker)}>
                  <td><span className="t-name">{l.name || l.ticker}</span> <span className="t-code">{l.ticker}</span></td><td className="muted">{l.sector || "—"}</td>
                  <td className="num">{nf(l.shares)}</td><td className="num">{nf(l.price, l.price < 100 ? 2 : 0)}</td><td className="num">{nf(l.value)}</td>
                  <td className="num">{nf(l.weight, 1)} %</td><td className="num down">{pct(l.lower_pct)}</td><td className="num up">{pct(l.upper_pct)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <p className="muted small foot">Hypothèses : ordres exécutés au dernier cours connu ({r.as_of}), dividendes non inclus, cours ajustés des fractionnements. Marge calculée sur {nf(r.n_samples)} variations passées de ce portefeuille
        ({nf(r.history_years_available, 1)} an(s) d'historique commun). Outil pédagogique : ce n'est pas un conseil en investissement.</p>
    </>
  );
}


/** Valeur du portefeuille (trait plein) contre les sommes versées (marches) : l'écart est le gain, ou la perte. */
function RejeuChart({ courbe }) {
  const W = 760, H = 270, P = { l: 64, r: 14, t: 14, b: 26 };
  const max = Math.max(...courbe.flatMap((p) => [p.valeur, p.verse]), 1);
  const t0 = Date.parse(courbe[0].date), t1 = Date.parse(courbe[courbe.length - 1].date) || t0 + 1;
  const x = (d) => P.l + ((Date.parse(d) - t0) / Math.max(t1 - t0, 1)) * (W - P.l - P.r);
  const y = (v) => P.t + (1 - v / max) * (H - P.t - P.b);
  const path = (k) => courbe.map((p, i) => `${i ? "L" : "M"}${x(p.date).toFixed(1)},${y(p[k]).toFixed(1)}`).join("");
  const annees = []; for (let a = new Date(t0).getUTCFullYear() + 1; a <= new Date(t1).getUTCFullYear(); a++) annees.push(a);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="chart" role="img" aria-label="Valeur du portefeuille et sommes versées">
      {[0, 0.5, 1].map((k) => <g key={k}><line x1={P.l} x2={W - P.r} y1={y(max * k)} y2={y(max * k)} className="grid" /><text x={P.l - 8} y={y(max * k) + 4} textAnchor="end" className="axis">{compact(max * k)}</text></g>)}
      {annees.map((a) => <text key={a} x={x(`${a}-01-01`)} y={H - 8} textAnchor="middle" className="axis">{a}</text>)}
      <path d={path("verse")} fill="none" stroke="#9aa6a0" strokeWidth="2" strokeDasharray="5 4" />
      <path d={path("valeur")} fill="none" stroke="#0B7A5A" strokeWidth="2.4" />
    </svg>
  );
}

function Rejeu({ r }) {
  const c = r.choisi, label = Object.fromEntries(PLANS.map(([k, l]) => [k, l]));
  const kpis = [
    ["Argent investi", fcfa(Math.round(c.investi)), c.nb_versements === 1 ? "en une seule fois" : `${c.nb_versements} versements d'environ ${compact(c.versement)}`],
    ["Ce que vous récupéreriez", fcfa(Math.round(c.net_apres_vente)), `après vente de tout et frais payés : actions ${compact(c.valeur_titres)} + espèces ${compact(c.especes)}`],
    ["Gain ou perte", pct(c.gain_pct), `par rapport à l'argent investi, du ${c.debut} au ${c.fin}`],
    ["Rendement par an", c.tri_pct == null ? "—" : pct(c.tri_pct), "moyenne annuelle, en tenant compte de la date de chaque versement"],
  ];
  return (
    <>
      <div className="sim-verdict">
        <p>En investissant <b>{fcfa(Math.round(c.investi))}</b> du <b>{c.debut}</b> au <b>{c.fin}</b> ({label[c.plan].toLowerCase()}, dividendes {c.reinvestir ? "réinvestis" : "gardés en espèces"}),
          vous récupéreriez aujourd'hui <b>{fcfa(Math.round(c.net_apres_vente))}</b> en vendant tout, frais de vente déduits : <b className={c.gain_pct >= 0 ? "up" : "down"}>{c.gain_pct >= 0 ? "un gain" : "une perte"} de {nf(Math.abs(c.gain_pct), 1)} %</b>
          {c.tri_pct != null && <>, soit environ <b>{nf(c.tri_pct, 1)} % par an</b></>}.</p>
        <p className="muted small">Dont {fcfa(Math.round(c.dividendes_recus))} de dividendes reçus. C'est ce qui se serait passé sur cette période précise : rien ne garantit que cela se reproduise.</p>
      </div>
      <div className="kpi-row">{kpis.map(([l, v, s]) => <div className="kpi big" key={l}><span className="muted">{l}</span><b>{v}</b><small className="muted">{s}</small></div>)}</div>
      {r.warnings.map((w) => <div className="alert" key={w}>{w}</div>)}
      <div className="card">
        <div className="card-head"><div><h3>Votre portefeuille jour après jour</h3>
          <p className="muted small">Trait plein : valeur de votre portefeuille ; pointillé : argent que vous aviez investi jusque-là. Quand le trait plein est au-dessus du pointillé, vous gagnez de l'argent. Dividendes reçus : {fcfa(Math.round(c.dividendes_recus))}, dont {fcfa(Math.round(c.dividendes_reinvestis))} réinvestis.</p></div></div>
        <RejeuChart courbe={c.courbe} />
      </div>
      <p className="muted small sim-hint">Comparaison à total égal : les autres façons d'investir reçoivent la même somme totale que votre choix ({fcfa(Math.round(c.investi))}).</p>
      <div className="card flush">
        <div className="scroll bare">
          <table className="clean">
            <thead><tr><th>Façon d'investir</th><th>Dividendes</th><th className="r">Investi</th><th className="r">Récupéré</th><th className="r">Gain ou perte</th><th className="r">Par an</th></tr></thead>
            <tbody>
              {r.comparaison.map((x) => {
                const sel = x.plan === c.plan && x.reinvestir === c.reinvestir;
                return (
                  <tr key={`${x.plan}-${x.reinvestir}`} className={sel ? "sel" : ""}>
                    <td>{label[x.plan]}</td><td>{x.reinvestir ? "réinvestis" : "en espèces"}</td><td className="num">{nf(Math.round(x.investi))}</td>
                    <td className="num">{nf(Math.round(x.net_apres_vente))}</td><td className={`num ${x.gain_pct >= 0 ? "up" : "down"}`}>{pct(x.gain_pct)}</td><td className="num">{x.tri_pct == null ? "—" : pct(x.tri_pct)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>
      <div className="card read">
        <h3>Comment lire ce résultat</h3>
        <ul>
          <li>Le résultat dépend de la période choisie : c'est le passé de CE portefeuille, pas une promesse pour l'avenir. Une autre durée peut inverser le classement des modes.</li>
          <li>Étaler les achats évite d'acheter tout au pire moment, mais laisse une partie du budget non investie plus longtemps : sur un marché qui monte, « en une fois » gagne souvent ; sur un marché qui baisse ou oscille, le progressif protège.</li>
          <li>Les dividendes réinvestis augmentent le nombre de titres : l'effet est d'autant plus fort que le rendement est élevé et que la durée est longue.</li>
        </ul>
      </div>
      <p className="muted small foot">Hypothèses : {r.hypotheses.join(" ")} Frais par ordre : {nf(r.frais_pct, 2)} %. Outil pédagogique : ce n'est pas un conseil en investissement.</p>
    </>
  );
}
