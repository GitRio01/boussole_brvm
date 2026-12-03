import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import { nf, pct, tone } from "./format.js";
import { NIVEAU, phrasePreuve } from "./preuve.js";

const FENETRES = Array.from({ length: 20 }, (_, i) => [i + 1, i === 0 ? "Dernière séance" : `${i + 1} dernières séances`]);
const SENS = [["tous", "Tous"], ["haussier", "Haussiers"], ["baissier", "Baissiers"]];

export default function Alertes({ onOpen }) {
  const [fenetre, setFenetre] = useState(5);
  const [sens, setSens] = useState("tous");
  const [fiables, setFiables] = useState(false);
  const { data, loading, error } = useLoad(() => api.signaux(fenetre), [fenetre]);

  const items = useMemo(() => (data?.items || []).map((t) => ({
    ...t, signaux: t.signaux.filter((s) => (sens === "tous" || s.sens === sens) && (!fiables || s.stats_marche.niveau === "significatif")),
  })).filter((t) => t.signaux.length), [data, sens, fiables]);
  const nbH = items.filter((t) => t.signaux.some((s) => s.sens === "haussier")).length;
  const nbB = items.filter((t) => t.signaux.some((s) => s.sens === "baissier")).length;

  return (
    <section>
      <h2>Alertes de retournement</h2>
      <p className="muted">Les titres dont un indicateur vient de changer de sens. Chaque signal est accompagné de son bilan réel sur l'historique de la BRVM :
        un signal qui n'a pas fait mieux que le hasard est signalé comme tel. Ce ne sont pas des recommandations.</p>
      <div className="controls">
        <label className="fen-select">Période <select aria-label="Période (en séances)" value={fenetre} onChange={(e) => setFenetre(Number(e.target.value))}>{FENETRES.map(([v, l]) => <option key={v} value={v}>{l}</option>)}</select></label>
        <div className="seg" role="group" aria-label="Sens">{SENS.map(([v, l]) => <button key={v} className={sens === v ? "on" : ""} onClick={() => setSens(v)}>{l}</button>)}</div>
        <label className="check"><input type="checkbox" checked={fiables} onChange={(e) => setFiables(e.target.checked)} /> Seulement les signaux à efficacité démontrée</label>
      </div>
      {loading && <p className="muted">Analyse du marché en cours (la première fois, quelques secondes)…</p>}
      {error && <p className="muted">Alertes indisponibles : {error.message}</p>}
      {data && (
        <>
          <div className="ob-cards">
            <div className="ob-card"><span className="muted">Titres avec un signal</span><b>{items.length}</b><small className="muted">sur {data.nb_titres_analyses} actions analysées</small></div>
            <div className="ob-card"><span className="muted">Avec signal haussier</span><b className="up">{nbH}</b></div>
            <div className="ob-card"><span className="muted">Avec signal baissier</span><b className="down">{nbB}</b></div>
          </div>
          {items.length === 0 ? <p className="muted">Aucun signal ne correspond à ces filtres.</p> : (
            <div className="al-liste">
              {items.map((t) => (
                <article key={t.ticker} className="al-carte">
                  <header>
                    <button className="link al-nom" onClick={() => onOpen(t.ticker)}>{t.ticker}</button>
                    <span className="muted">{t.nom}</span>
                    <span className="al-cours">{nf(t.cours, t.cours < 100 ? 2 : 0)} <small className={tone(t.variation_1j)}>{t.variation_1j == null ? "" : pct(t.variation_1j, 2)}</small></span>
                    <span className={`chip-n ${t.tendance === "haussière" ? "ok" : t.tendance === "baissière" ? "bad" : "neu"}`}>Tendance {t.tendance}</span>
                  </header>
                  {t.signaux.map((s) => {
                    const n = NIVEAU[s.stats_marche.niveau];
                    return (
                      <div className="sy-signal" key={s.id}>
                        <div><span className={`sens ${s.sens}`}>{s.sens === "haussier" ? "▲ Haussier" : "▼ Baissier"}</span> <strong>{s.libelle}</strong>
                          <span className="muted"> · {s.il_y_a === 0 ? "dernière séance" : `il y a ${s.il_y_a} séance${s.il_y_a > 1 ? "s" : ""}`}</span></div>
                        <div><span className={`chip-n ${n.cls}`}>{n.label}</span> <small className="muted">{phrasePreuve(s.stats_marche, s.sens, data.horizon)}</small></div>
                      </div>
                    );
                  })}
                </article>
              ))}
            </div>
          )}
          <h3>Que valent ces signaux ?</h3>
          <p className="muted small">Bilan sur toutes les actions et tout l'historique : après chaque occurrence (espacées d'au moins 10 séances), le cours a-t-il évolué dans le sens annoncé à {data.horizon} séances,
            plus souvent que la fréquence habituelle ?</p>
          <div className="scroll">
            <table>
              <thead><tr><th>Signal</th><th className="r">Cas</th><th className="r">Succès</th><th className="r">Au hasard</th><th className="r">Rendement médian</th><th>Verdict</th></tr></thead>
              <tbody>{data.bilan.map((b) => (
                <tr key={b.id}>
                  <td><span className={`sens ${b.sens}`}>{b.sens === "haussier" ? "▲" : "▼"}</span> {b.libelle}</td>
                  <td className="num">{nf(b.n)}</td><td className="num">{b.taux == null ? "—" : `${nf(100 * b.taux, 0)} %`}</td><td className="num">{b.base == null ? "—" : `${nf(100 * b.base, 0)} %`}</td>
                  <td className={`num ${tone(b.rend_median)}`}>{b.rend_median == null ? "—" : pct(100 * b.rend_median, 1)}</td>
                  <td><span className={`chip-n ${NIVEAU[b.niveau].cls}`}>{NIVEAU[b.niveau].label}</span></td>
                </tr>))}</tbody>
            </table>
          </div>
          <p className="muted small">{data.avertissement}</p>
        </>
      )}
    </section>
  );
}
