import React, { useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { Flag, Logo, PAYS, useLogos } from "./Logo.jsx";

const CATEGORIES = [["societes-cotees", "Sociétés cotées"], ["emetteurs-obligations", "Émetteurs d'obligations"], ["sgi", "SGI"], ["sgo", "Gestion d'OPCVM"],
  ["conseils", "Conseils en investissement"], ["sgp", "Gestion de patrimoine"], ["conservateurs", "Banques teneurs de compte"], ["apporteurs", "Apporteurs d'affaires"],
  ["garants", "Garants"], ["notation", "Agences de notation"]];
const site = (w) => (/^https?:\/\//.test(w) ? w : `https://${w}`);

export default function Acteurs() {
  const { ready, entites: annuaire, tickers } = useLogos();
  const [titres, setTitres] = useState([]);
  useEffect(() => { api.stocks().then((l) => setTitres(l.filter((x) => x.instrument_type === "action"))).catch(() => {}); }, []);
  // L'annuaire de brvm.org ne publie pas toutes les sociétés cotées : celles que suit la plateforme et qui n'y figurent pas sont ajoutées
  // (nom et pays de la base ; ni logo, ni adresse, qu'on n'invente pas).
  const uniques = useMemo(() => annuaire.filter((e, i) => annuaire.findIndex((x) => x.categorie === e.categorie && x.nom.trim().toLowerCase() === e.nom.trim().toLowerCase()) === i), [annuaire]);
  const entites = useMemo(() => uniques.concat(titres.filter((t) => !tickers[t.ticker])
    .map((t) => ({ id: `cote/${t.ticker}`, categorie: "societes-cotees", nom: t.name || t.ticker, pays_code: t.country || null, pays: PAYS[t.country] || null, ajoute: true }))), [uniques, titres, tickers]);
  const [cat, setCat] = useState("societes-cotees");
  const [pays, setPays] = useState("");
  const [q, setQ] = useState("");
  const compte = useMemo(() => entites.reduce((a, e) => ({ ...a, [e.categorie]: (a[e.categorie] || 0) + 1 }), {}), [entites]);
  const liste = useMemo(() => entites.filter((e) => e.categorie === cat && (!pays || (pays === "?" ? !e.pays_code : e.pays_code === pays)) && e.nom.toLowerCase().includes(q.toLowerCase())), [entites, cat, pays, q]);
  const parPays = useMemo(() => entites.filter((e) => e.categorie === cat).reduce((a, e) => ({ ...a, [e.pays_code || "?"]: (a[e.pays_code || "?"] || 0) + 1 }), {}), [entites, cat]);
  const sansLogo = liste.filter((e) => !e.logo).length;
  return (
    <section className="page">
      <header className="page-head">
        <h1>Acteurs du marché</h1>
        <p>Les sociétés cotées, les SGI et les autres intervenants de la BRVM, avec leur pays et leur logo quand le site de la BRVM en publie un (source : annuaires officiels de brvm.org).</p>
      </header>
      {ready && !entites.length ? (
        <div className="card"><p>L'annuaire n'a pas encore été collecté. Dans un terminal, depuis <code>platform_brvm_ia</code> :</p>
          <pre className="cmd">..\.venv\Scripts\python.exe -m scripts.collect_logos</pre><p className="muted small">Puis recharger cette page.</p></div>
      ) : (
        <>
          <div className="seg-soft wrap" role="group" aria-label="Catégorie">
            {CATEGORIES.map(([k, l]) => <button key={k} className={cat === k ? "on" : ""} aria-pressed={cat === k} onClick={() => { setCat(k); setPays(""); }}>{l}{compte[k] ? <small> {compte[k]}</small> : null}</button>)}
          </div>
          <div className="card">
            <div className="card-head">
              <div><div className="card-title">{liste.length} acteur(s){pays && ` — ${PAYS[pays] || "pays non précisé"}`}</div>
                {sansLogo > 0 && <div className="muted small">{sansLogo} sans logo publié : les initiales sont affichées.</div>}</div>
              <div className="controls-inline">
                <div className="flag-filter" role="group" aria-label="Pays">
                  <button className={!pays ? "on" : ""} aria-pressed={!pays} onClick={() => setPays("")}>Tous</button>
                  {Object.keys(PAYS).map((c) => <button key={c} className={pays === c ? "on" : ""} aria-pressed={pays === c} title={`${PAYS[c]} : ${parPays[c] || 0}`} disabled={!parPays[c]} onClick={() => setPays(pays === c ? "" : c)}><Flag code={c} size={22} /><small> {parPays[c] || 0}</small><span className="sr">{PAYS[c]}</span></button>)}
                  {parPays["?"] > 0 && <button className={pays === "?" ? "on" : ""} aria-pressed={pays === "?"} onClick={() => setPays(pays === "?" ? "" : "?")}>Pays non précisé <small>{parPays["?"]}</small></button>}
                </div>
                <label className="search-box"><input type="search" placeholder="Chercher un nom" aria-label="Chercher un nom" value={q} onChange={(e) => setQ(e.target.value)} /></label>
              </div>
            </div>
            <div className="acteurs-grid">
              {liste.map((e) => (
                <article key={e.id} className="acteur">
                  <Logo src={e.logo} name={e.nom} size={64} />
                  <div className="acteur-body">
                    <h3>{e.nom}</h3>
                    <div className="muted small acteur-pays">{e.pays_code && <Flag code={e.pays_code} size={16} />} {e.pays || "Pays non précisé"}</div>
                    {e.adresse && <div className="small">{e.adresse}</div>}
                    {e.telephone && <div className="small muted">{e.telephone}</div>}
                    <div className="small acteur-liens">
                      {e.ajoute && <span className="muted">Titre suivi par la plateforme (absent de l'annuaire BRVM)</span>}
                      {e.site && <a href={site(e.site)} target="_blank" rel="noreferrer">{e.site.replace(/^https?:\/\//, "")}</a>}
                      {e.page && <a href={e.page} target="_blank" rel="noreferrer">Fiche BRVM</a>}
                    </div>
                  </div>
                </article>
              ))}
              {!liste.length && <p className="muted">Aucun acteur.</p>}
            </div>
          </div>
        </>
      )}
    </section>
  );
}
