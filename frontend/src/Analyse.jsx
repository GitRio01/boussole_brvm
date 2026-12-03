import React, { useState } from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import Canal from "./Canal.jsx";

const f = (v, d = 0) => (v == null ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
const pc = (v, d = 1) => (v == null ? "—" : `${v > 0 ? "+" : ""}${f(v, d)} %`);
const SOUS = [["canal", "Canal"], ["zones", "Zones et volatilité"], ["saison", "Saisonnalité"], ["probas", "Probabilités"], ["per", "Valorisation (PER)"], ["trading", "Trading rapide"]];

function Note({ children }) { return <p className="muted small">{children}</p>; }
function Barre({ part, normale }) {
  return (
    <span className="barre" title={`observé ${f(part, 1)} % · loi normale ${normale} %`}>
      <i style={{ width: `${Math.min(100, part || 0)}%` }} /><b style={{ left: `${Math.min(100, normale)}%` }} />
    </span>
  );
}

function Niveaux({ d }) {
  return (
    <>
      <p className="muted">Niveaux repérés : où se situe le cours ({f(d.cours, 0)} FCFA au {d.date}) par rapport aux repères de son historique.</p>
      <div className="scroll"><table>
        <thead><tr><th>Repère</th><th className="r">Niveau (FCFA)</th><th className="r">Écart au cours</th></tr></thead>
        <tbody>
          {d.niveaux.map((n) => <tr key={n.nom} className={`niv-${n.type}`}><td>{n.nom}</td><td className="r">{f(n.valeur, 0)}</td>
            <td className="r">{pc(n.ecart_pct)}</td></tr>)}
        </tbody></table></div>
      <Note>{d.note}</Note>
    </>
  );
}

function Zones({ d }) {
  const dev = d.p_jarque_bera != null && d.p_jarque_bera < 0.05;
  return (
    <>
      <div className="kpis">
        <div className="kpi"><span className="muted">Zone actuelle</span><b>{d.zone_actuelle}</b><small className="muted">écart à la droite : {d.z_actuel > 0 ? "+" : ""}{f(d.z_actuel, 2)} σ (σ ≈ {f(d.sigma_pct, 0)} %)</small></div>
        <div className="kpi"><span className="muted">Volatilité annualisée</span><b>{f(d.vol_20)} % · {f(d.vol_60)} %</b><small className="muted">20 · 60 dernières séances (historique : {f(d.vol_historique)} %)</small></div>
        <div className="kpi"><span className="muted">Au-delà de ±2σ</span><b>{f(d.part_hors_2s, 1)} %</b><small className="muted">des séances (loi normale : {d.part_hors_2s_normale} %)</small></div>
        <div className="kpi"><span className="muted">Retour vers la droite</span><b>{d.demi_vie_seances == null ? "—" : `≈ ${f(d.demi_vie_seances)} séances`}</b><small className="muted">demi-vie de l'écart (autocorrélation {f(d.autocorrelation, 3)})</small></div>
      </div>
      <h4>Temps passé dans chaque zone du canal</h4>
      <div className="scroll"><table>
        <thead><tr><th>Zone</th><th className="r">Séances</th><th className="r">Observé</th><th>Observé vs loi normale</th><th className="r">Volatilité quotidienne</th></tr></thead>
        <tbody>{d.zones.map((z) => <tr key={z.zone} className={z.zone === d.zone_actuelle ? "ligne-actuelle" : undefined}>
          <td>{z.zone}{z.zone === d.zone_actuelle && " ◂"}</td><td className="r">{f(z.n)}</td><td className="r">{f(z.part, 1)} % <small className="muted">(normale {z.normale} %)</small></td>
          <td><Barre part={z.part} normale={z.normale} /></td><td className="r">{z.vol_quotidienne == null ? "—" : `${f(z.vol_quotidienne, 2)} %`}</td></tr>)}</tbody></table></div>
      <Note>
        Forme des écarts : asymétrie {f(d.asymetrie, 2)}, kurtosis en excès {f(d.kurtosis_exces, 2)}
        {dev ? " : les écarts ne suivent pas une loi normale, les événements extrêmes sont plus fréquents que ne le suggère σ." : " : pas d'écart net à la loi normale."}
        {" "}Le cours a passé {f(d.part_au_dessus_droite, 0)} % des séances au-dessus de sa droite et l'a croisée {f(d.croisements_droite)} fois ; {f(d.part_seances_sans_variation, 0)} % des séances sont sans variation (titre peu liquide).
      </Note>
      <h4>Par année</h4>
      <div className="scroll"><table>
        <thead><tr><th>Année</th><th className="r">Séances</th><th className="r">Volatilité annualisée</th><th className="r">Écart moyen (σ)</th><th className="r">Séances hors ±2σ</th></tr></thead>
        <tbody>{d.par_annee.map((a) => <tr key={a.annee}><td>{a.annee}</td><td className="r">{a.seances}</td><td className="r">{f(a.vol_annuelle)} %</td>
          <td className="r">{a.z_moyen > 0 ? "+" : ""}{f(a.z_moyen, 2)}</td><td className="r">{a.jours_hors_2s}</td></tr>)}</tbody></table></div>
    </>
  );
}

function Saison({ d }) {
  return (
    <>
      <div className="scroll"><table>
        <thead><tr><th>Mois</th><th className="r">Années</th><th className="r">Moyenne</th><th className="r">Médiane</th><th className="r">Hausse</th><th className="r">Pire</th><th className="r">Meilleur</th><th className="r">Moyenne sans extrêmes</th><th /></tr></thead>
        <tbody>{d.mois.map((m) => <tr key={m.mois}><td>{m.nom}</td><td className="r">{m.n}</td><td className="r">{pc(m.moyenne)}</td><td className="r">{pc(m.mediane)}</td>
          <td className="r">{f(m.part_hausse)} %</td><td className="r">{pc(m.pire)} <small className="muted">({m.pire_annee})</small></td><td className="r">{pc(m.meilleur)} <small className="muted">({m.meilleur_annee})</small></td>
          <td className="r">{pc(m.moyenne_sans_extremes)}</td><td>{m.fragile && <span className="pill-warn">fragile</span>}</td></tr>)}</tbody></table></div>
      <Note>{d.avertissement}</Note>
    </>
  );
}

function Probas({ d }) {
  const [i, setI] = useState(1);
  const h = d.horizons[Math.min(i, d.horizons.length - 1)];
  if (!h) return <p className="muted">Historique insuffisant.</p>;
  const ligne = (nom, s) => s && <tr key={nom}><td>{nom}</td><td className="r">{f(s.n)} <small className="muted">(≈{f(s.n_indep)} indép.)</small></td>
    <td className="r">{f(s.p_hausse)} %</td><td className="r">{f(s.p_plus10)} %</td><td className="r">{f(s.p_moins10)} %</td><td className="r">{pc(s.mediane)}</td><td className="r">{pc(s.p10, 0)} à {pc(s.p90, 0)}</td></tr>;
  return (
    <>
      <aside className="limits"><strong>Fréquences passées, pas des prévisions.</strong> {d.avertissement}</aside>
      <span className="seg noprint">{d.horizons.map((x, k) => <button key={x.h} className={x === h ? "on" : ""} onClick={() => setI(k)}>{x.nom}</button>)}</span>
      <div className="scroll"><table>
        <thead><tr><th>Situation de départ</th><th className="r">Observations</th><th className="r">Hausse</th><th className="r">&gt; +10 %</th><th className="r">&lt; −10 %</th><th className="r">Médiane</th><th className="r">10 % – 90 %</th></tr></thead>
        <tbody>
          {ligne("Toutes séances", h.toutes)}
          {ligne(`Zone actuelle (${d.zone_actuelle})`, h.zone_actuelle)}
          {h.par_zone.filter((z) => z.n > 0).map((z) => ligne(z.zone, z))}
        </tbody></table></div>
      <Note>Lecture : sur {h.nom}, partant de « {d.zone_actuelle} », le cours a monté dans {f(h.zone_actuelle?.p_hausse)} % des cas, mais cela ne représente qu'environ {f(h.zone_actuelle?.n_indep)} épisodes indépendants.</Note>
    </>
  );
}

function Per({ d }) {
  if (!d.disponible) return <p className="muted">Valorisation par le PER indisponible : {d.raison}</p>;
  const dc = d.decomposition;
  return (
    <>
      <div className="kpis">
        <div className="kpi"><span className="muted">PER actuel</span><b>{f(d.per_actuel, 1)}</b><small className="muted">BNPA {d.exercice} : {f(d.bnpa, 1)} FCFA</small></div>
        <div className="kpi"><span className="muted">PER historique (médiane)</span><b>{f(d.per_median, 1)}</b><small className="muted">intervalle central {f(d.per_q1, 1)} à {f(d.per_q3, 1)} · depuis {d.depuis}</small></div>
        <div className="kpi"><span className="muted">Rang du PER actuel</span><b>{f(d.rang_pct)} %</b><small className="muted">des séances passées avaient un PER plus bas</small></div>
        <div className="kpi"><span className="muted">Couverture</span><b>{f(d.couverture_pct)} %</b><small className="muted">des séances avec un PER exploitable</small></div>
      </div>
      {d.cours_equivalents && (
        <><h4>Cours équivalent si le PER revenait à son niveau passé</h4>
          <div className="scroll"><table><thead><tr><th>PER de référence</th><th className="r">Cours équivalent (FCFA)</th></tr></thead><tbody>
            {[["Bas de fourchette (25 %)", d.per_q1, d.cours_equivalents.q1], ["Médiane", d.per_median, d.cours_equivalents.mediane], ["Haut de fourchette (75 %)", d.per_q3, d.cours_equivalents.q3]]
              .map(([n, p, c]) => <tr key={n}><td>{n} · PER {f(p, 1)}</td><td className="r">{f(c)}</td></tr>)}</tbody></table></div></>
      )}
      {dc && (
        <><h4>D'où vient l'évolution du cours depuis {dc.debut}</h4>
          <p className="muted">Cours {pc(dc.variation_cours_pct, 0)} = bénéfice par action {pc(dc.variation_bnpa_pct, 0)} ({f(dc.bnpa_debut, 1)} → {f(dc.bnpa_fin, 1)} FCFA) et PER {pc(dc.variation_per_pct, 0)} ({f(dc.per_debut, 1)} → {f(dc.per_fin, 1)}).</p></>
      )}
      {d.par_annee.length > 0 && <div className="scroll"><table><thead><tr><th>Année</th><th className="r">PER médian</th></tr></thead>
        <tbody>{d.par_annee.map((a) => <tr key={a.annee}><td>{a.annee}</td><td className="r">{f(a.per_median, 1)}</td></tr>)}</tbody></table></div>}
      <Note>{d.note}{d.scission ? ` Une scission a eu lieu le ${d.scission} : l'historique de PER commence après.` : ""}</Note>
    </>
  );
}

/** Page « Analyse » : toutes les lectures chiffrées d'un titre au même endroit (canal, zones, saisonnalité, probabilités, valorisation, niveaux). */
export default function Analyse({ ticker, name }) {
  const [s, setS] = useState("canal");
  const stat = useLoad(() => (ticker ? api.statistiques(ticker) : Promise.resolve(null)), [ticker]);
  const canal = useLoad(() => (ticker ? api.canal(ticker, true) : Promise.resolve(null)), [ticker]);
  if (!ticker) return <p className="muted">Sélectionner un titre.</p>;
  const d = stat.data;
  const attente = (r, quoi) => (r.loading && !r.data ? <p className="muted">Calcul {quoi}…</p> : <p className="muted">Indisponible{r.error ? ` : ${r.error.message}` : ""}.</p>);
  return (
    <section className="page analyse">
      <header className="page-head">
        <h2>Analyse · {name || ticker}{name && <span className="tk"> {ticker}</span>}</h2>
        <p>Lectures descriptives de l'historique du titre. Elles situent le cours et comptent ce qui s'est passé ; elles ne prédisent rien et ne donnent aucun ordre.</p>
      </header>
      <div className="seg-row noprint"><span className="seg">{SOUS.map(([k, l]) => <button key={k} className={s === k ? "on" : ""} onClick={() => setS(k)}>{l}</button>)}</span></div>
      {s === "canal" && (canal.data ? <Canal canal={canal} /> : attente(canal, "du canal et de sa fiabilité"))}
      {s !== "canal" && !d && attente(stat, "des statistiques")}
      {d && s === "zones" && <Zones d={d.zones} />}
      {d && s === "saison" && <Saison d={d.saison} />}
      {d && s === "probas" && <Probas d={d.probas} />}
      {d && s === "per" && <Per d={d.per} />}
      {d && s === "trading" && <Niveaux d={d.niveaux} />}
    </section>
  );
}
