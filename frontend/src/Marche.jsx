import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import { compact, nf, tone } from "./format.js";

const MENU = [["resume", "Résumé"], ["actions", "Actions"], ["indices", "Indices"], ["capi", "Capitalisations"], ["volumes", "Volumes / Valeurs"]];

const Fleche = ({ v }) => (v == null ? null : <span className={`fl ${tone(v)}`} aria-hidden="true">{v > 0 ? "▲" : v < 0 ? "▼" : "■"}</span>);
const Var = ({ v }) => (v == null ? <span className="muted">—</span> : <span className={`num ${tone(v)}`}>{v > 0 ? "+" : ""}{nf(v, 2)} % <Fleche v={v} /></span>);

/** Bandeau de tableau façon BRVM : titre en ambre sur fond sombre, intitulés de colonnes à droite. */
function Bandeau({ titre, cols = [] }) {
  return (
    <div className="bandeau">
      <span className="bt">{titre}</span>
      {cols.map((c) => <span key={c} className="bc">{c}</span>)}
    </div>
  );
}

function Top5({ titre, lignes, colonne, onOpen }) {
  return (
    <div className="mk-bloc">
      <Bandeau titre={titre} cols={[colonne.titre, "Variation"]} />
      {lignes.length === 0 ? <p className="muted pad">Aucun titre.</p> : lignes.map((t) => (
        <div key={t.ticker} className="mk-ligne click" onClick={() => onOpen(t.ticker)}>
          <button className="link">{t.code}</button>
          <span className="num">{colonne.valeur(t)}</span>
          <Var v={t.variation} />
        </div>
      ))}
    </div>
  );
}

function Resume({ d, onOpen }) {
  const actions = d.titres;
  const trie = (f, dir = -1) => [...actions].filter((t) => f(t) != null).sort((a, b) => dir * (f(a) - f(b))).slice(0, 5);
  const hausses = trie((t) => t.variation).filter((t) => t.variation > 0);
  const baisses = trie((t) => t.variation, 1).filter((t) => t.variation < 0);
  const cap = d.capitalisation_actions;
  return (
    <>
      <h2 className="mk-titre">Résumé</h2>
      <div className="mk-bloc">
        <Bandeau titre="Activités du marché" />
        <div className="mk-ligne"><strong>Valeur des transactions <small className="muted">(estimée)</small></strong><span /><span className="num nowrap">{nf(d.valeur_transactions)} FCFA</span></div>
        <div className="mk-ligne"><strong>Capitalisation actions <small className="muted">(estimée, {cap.nb_societes} sociétés sur {cap.nb_total})</small></strong><span />
          <span className="num nowrap">{cap.montant ? `${nf(cap.montant)} FCFA` : "—"}</span></div>
        {d.indices.slice(0, 3).map((i) => (
          <div key={i.ticker} className="mk-ligne"><strong>{i.nom || i.code}</strong><span className="num">{nf(i.valeur, 2)}</span><Var v={i.variation} /></div>
        ))}
      </div>
      <Top5 titre="Top 5 hausses" lignes={hausses} colonne={{ titre: "Cours", valeur: (t) => nf(t.cours, 0) }} onOpen={onOpen} />
      <Top5 titre="Top 5 baisses" lignes={baisses} colonne={{ titre: "Cours", valeur: (t) => nf(t.cours, 0) }} onOpen={onOpen} />
      <Top5 titre="Top 5 volumes" lignes={trie((t) => (t.volume > 0 ? t.volume : null))} colonne={{ titre: "Volume", valeur: (t) => nf(t.volume) }} onOpen={onOpen} />
      <Top5 titre="Top 5 valeurs échangées" lignes={trie((t) => (t.valeur > 0 ? t.valeur : null))} colonne={{ titre: "Valeur (FCFA)", valeur: (t) => compact(t.valeur) }} onOpen={onOpen} />
      <p className="muted">{d.note}</p>
    </>
  );
}

function Liste({ titre, lignes, colonnes, onOpen }) {
  return (
    <>
      <h2 className="mk-titre">{titre}</h2>
      <div className="mk-bloc scroll">
        <table>
          <thead><tr><th>Titre</th>{colonnes.map((c) => <th key={c.k} className="r">{c.t}</th>)}</tr></thead>
          <tbody>{lignes.map((t) => (
            <tr key={t.ticker} className="click" onClick={() => onOpen?.(t.ticker)}>
              <td><button className="link">{t.code}</button> <small className="muted">{t.nom}</small></td>
              {colonnes.map((c) => <td key={c.k} className="num">{c.f(t)}</td>)}
            </tr>))}
          </tbody>
        </table>
      </div>
    </>
  );
}

export default function MarcheBRVM({ onOpen, analyse }) {
  const [vue, setVue] = useState("resume");
  const { data: d, loading, error } = useLoad(() => api.marketResume(), []);
  const parCap = useMemo(() => [...(d?.titres || [])].filter((t) => t.capitalisation).sort((a, b) => b.capitalisation - a.capitalisation), [d]);
  let contenu;
  if (vue === "actions") contenu = analyse;
  else if (loading) contenu = <p className="muted">Chargement…</p>;
  else if (error) contenu = <p className="muted">Marché indisponible : {error.message}</p>;
  else if (!d?.date) contenu = <p className="muted">Aucune cotation en base.</p>;
  else if (vue === "indices") {
    contenu = (
      <>
        <Liste titre={`Indices (${d.indices.length})`} lignes={d.indices} onOpen={onOpen}
          colonnes={[{ k: "v", t: "Valeur", f: (i) => nf(i.valeur, 2) }, { k: "var", t: "Variation", f: (i) => <Var v={i.variation} /> }]} />
        {d.indices_arretes?.length > 0 && (
          <>
            <Liste titre={`Anciens indices, arrêtés (${d.indices_arretes.length})`} lignes={d.indices_arretes} onOpen={onOpen}
              colonnes={[{ k: "v", t: "Dernière valeur", f: (i) => nf(i.valeur, 2) }, { k: "d", t: "Dernière séance", f: (i) => i.derniere_seance.split("-").reverse().join("/") }]} />
            <p className="muted small">Ces indices ne sont plus publiés : leur historique s'arrête à la date indiquée.</p>
          </>
        )}
      </>
    );
  } else if (vue === "capi") {
    contenu = (
      <>
        <Liste titre="Capitalisations (estimées)" lignes={parCap} onOpen={onOpen}
          colonnes={[{ k: "c", t: "Cours", f: (t) => nf(t.cours, 0) }, { k: "cap", t: "Capitalisation (FCFA)", f: (t) => compact(t.capitalisation) },
            { k: "p", t: "Part", f: (t) => `${nf((100 * t.capitalisation) / d.capitalisation_actions.montant, 1)} %` }]} />
        <p className="muted">{d.note}</p>
      </>
    );
  } else if (vue === "volumes") {
    contenu = <Liste titre="Volumes / Valeurs" lignes={[...d.titres].sort((a, b) => b.valeur - a.valeur)} onOpen={onOpen}
      colonnes={[{ k: "c", t: "Cours", f: (t) => nf(t.cours, 0) }, { k: "var", t: "Variation", f: (t) => <Var v={t.variation} /> },
        { k: "vol", t: "Volume", f: (t) => nf(t.volume) }, { k: "val", t: "Valeur (FCFA)", f: (t) => nf(t.valeur) }]} />;
  } else contenu = <Resume d={d} onOpen={onOpen} />;
  return (
    <div className="mk">
      <nav className="mk-menu" aria-label="Rubriques du marché">
        {MENU.map(([k, l]) => (
          <button key={k} className={vue === k ? "on" : ""} aria-current={vue === k ? "page" : undefined} onClick={() => setVue(k)}>
            {l}{vue === k && <span aria-hidden="true">›</span>}
          </button>
        ))}
        {d?.date && <small className="muted mk-date">Séance du {new Date(`${d.date}T00:00:00`).toLocaleDateString("fr-FR")}</small>}
      </nav>
      <div className="mk-contenu">{contenu}</div>
    </div>
  );
}
