import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import { nf } from "./format.js";

const CATS = [["toutes", "Toutes"], ["etat", "États"], ["prive", "Privées"], ["regional", "Régionales"]];
const LIBELLE = { etat: "État", prive: "Privée", regional: "Régionale" };
const ECHEANCES = [[null, "Toutes échéances"], [3, "Dans 3 ans ou moins"], [5, "Dans 5 ans ou moins"], [10, "Dans 10 ans ou moins"]];
const COLS = { rendement_courant: "Rendement courant", taux_nominal: "Taux nominal", echeance: "Échéance", cours: "Cours" };

export default function Obligations() {
  const { data, loading, error } = useLoad(() => api.obligations(), []);
  const [cat, setCat] = useState("toutes");
  const [maxAns, setMaxAns] = useState(null);
  const [q, setQ] = useState("");
  const [sans, setSans] = useState(false);
  const [sort, setSort] = useState({ key: "rendement_courant", dir: -1 });

  const items = data?.items || [];
  const list = useMemo(() => items
    .filter((x) => !x.echue && (cat === "toutes" || x.categorie === cat) && (maxAns == null || (x.annees_restantes != null && x.annees_restantes <= maxAns))
      && (sans || x.rendement_courant != null) && `${x.code} ${x.nom}`.toLowerCase().includes(q.toLowerCase()))
    .sort((a, b) => {
      const va = a[sort.key], vb = b[sort.key];
      if (va == null && vb == null) return a.code.localeCompare(b.code);
      if (va == null) return 1;
      if (vb == null) return -1;
      return (va - vb) * sort.dir || a.code.localeCompare(b.code);
    }), [items, cat, maxAns, q, sans, sort]);
  const best = Math.max(...list.map((x) => x.rendement_courant || 0), 1);
  const sansRend = items.filter((x) => !x.echue && x.rendement_courant == null);
  const raisons = useMemo(() => {
    const c = {}; sansRend.forEach((x) => { c[x.raison_sans_rendement] = (c[x.raison_sans_rendement] || 0) + 1; }); return Object.entries(c).sort((a, b) => b[1] - a[1]);
  }, [sansRend]);

  if (loading) return <p className="muted">Chargement…</p>;
  if (error) return <p className="muted">Obligations indisponibles : {error.message}</p>;
  if (!items.length) return <section><h2>Obligations</h2><p className="muted">{data?.note || "Aucune obligation en base."}</p></section>;

  const th = (key, label) => (
    <th className="r" aria-sort={sort.key === key ? (sort.dir > 0 ? "ascending" : "descending") : "none"}>
      <button className="th" onClick={() => setSort((s) => ({ key, dir: s.key === key ? -s.dir : -1 }))}>{label}{sort.key === key ? (sort.dir > 0 ? " ▲" : " ▼") : ""}</button>
    </th>);
  return (
    <section>
      <h2>Obligations</h2>
      <p className="muted">Quelles obligations rapportent le plus ? Classement par rendement courant (coupon annuel / cours) au {new Date(`${data.date}T00:00:00`).toLocaleDateString("fr-FR")}.</p>
      <div className="ob-cards">
        {[["tous", "Toutes catégories"], ["etat", "États"], ["prive", "Privées"], ["regional", "Régionales"]].map(([k, l]) => {
          const r = data.resume[k];
          return (
            <div className="ob-card" key={k}>
              <span className="muted">{l}</span>
              <b>{r?.meilleur ? `${nf(r.meilleur.rendement, 2)} %` : "—"}</b>
              <small>{r?.meilleur ? <>meilleur : <button className="link" onClick={() => { setCat(k === "tous" ? "toutes" : k); setQ(r.meilleur.code); }}>{r.meilleur.code}</button></> : "aucun rendement lisible"}</small>
              <small className="muted">médiane {r?.mediane != null ? `${nf(r.mediane, 2)} %` : "—"} · {r?.nb_avec_rendement ?? 0}/{r?.nb ?? 0} emprunts</small>
            </div>
          );
        })}
      </div>
      <div className="controls">
        <div className="seg" role="group" aria-label="Catégorie">{CATS.map(([k, l]) => <button key={k} className={cat === k ? "on" : ""} onClick={() => setCat(k)}>{l}</button>)}</div>
        <select aria-label="Échéance" value={maxAns ?? ""} onChange={(e) => setMaxAns(e.target.value === "" ? null : Number(e.target.value))}>
          {ECHEANCES.map(([v, l]) => <option key={String(v)} value={v ?? ""}>{l}</option>)}
        </select>
        <input className="ob-search" type="search" placeholder="Rechercher un emprunt (ex. TPCI)" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Rechercher un emprunt" />
        <label className="check"><input type="checkbox" checked={sans} onChange={(e) => setSans(e.target.checked)} /> Afficher aussi les emprunts sans rendement</label>
      </div>
      <div className="scroll">
        <table className="mk-table">
          <thead><tr><th className="r">#</th><th>Emprunt</th><th>Catégorie</th>{th("taux_nominal", COLS.taux_nominal)}{th("echeance", COLS.echeance)}{th("cours", COLS.cours)}
            <th className="r">Dernier coupon</th>{th("rendement_courant", COLS.rendement_courant)}</tr></thead>
          <tbody>
            {list.map((x, i) => (
              <tr key={x.code}>
                <td className="num muted">{i + 1}</td>
                <td><strong>{x.code}</strong><br /><small className="muted">{x.nom}</small></td>
                <td>{LIBELLE[x.categorie] || "—"}</td>
                <td className="num">{x.taux_nominal == null ? "—" : `${nf(x.taux_nominal, 2)} %`}</td>
                <td className="num">{x.echeance ?? "—"}{x.annees_restantes != null && <small className="muted"> ({x.annees_restantes} an{x.annees_restantes > 1 ? "s" : ""})</small>}</td>
                <td className="num">{x.cours == null ? "—" : nf(x.cours, 0)}</td>
                <td className="num">{x.dernier_coupon == null ? "—" : nf(x.dernier_coupon, 0)}{x.periodicite && <small className="muted"> /{x.periodicite.slice(0, 4)}.</small>}</td>
                <td className="ob-rend">
                  {x.rendement_courant == null ? <small className="muted" title={x.raison_sans_rendement}>—</small>
                    : <><span className="ob-bar" style={{ width: `${(100 * x.rendement_courant) / best}%` }} /><strong>{nf(x.rendement_courant, 2)} %</strong></>}
                </td>
              </tr>
            ))}
            {!list.length && <tr><td colSpan={8} className="muted">Aucun emprunt ne correspond à ces filtres.</td></tr>}
          </tbody>
        </table>
      </div>
      {sansRend.length > 0 && <p className="muted small">{sansRend.length} emprunt(s) sans rendement affiché : {raisons.map(([r, n]) => `${r} (${n})`).join(", ")}.</p>}
      <p className="muted small">{data.note}</p>
    </section>
  );
}
