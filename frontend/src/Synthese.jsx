import React from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import { nf, pct, tone } from "./format.js";
import { NIVEAU, phrasePreuve } from "./preuve.js";

const TENDANCE = { haussière: "ok", baissière: "bad", mixte: "neu", indéterminée: "low" };
const DOT = { attention: "warn", positif: "ok", info: "neu" };

function Tuile({ titre, valeur, detail, cls }) {
  return (
    <div className="sy-tuile">
      <span className="muted">{titre}</span>
      <b className={cls ? `sy-${cls}` : ""}>{valeur}</b>
      <small className="muted">{detail}</small>
    </div>
  );
}

export default function Synthese({ ticker }) {
  const { data: a, loading, error } = useLoad(() => api.analyse(ticker), [ticker]);
  if (loading) return <p className="muted">Analyse en cours…</p>;
  if (error) return <p className="muted">Synthèse indisponible : {error.message}</p>;
  if (!a.disponible) return <p className="muted">{a.raison}</p>;
  const { prix, tendance, elan, liquidite, fondamentaux: f, volatilite } = a;
  const zone = elan.rsi == null ? "—" : elan.rsi < 30 ? "survente" : elan.rsi > 70 ? "surachat" : "neutre";
  return (
    <div className="sy">
      <div className="sy-tuiles">
        <Tuile titre="Tendance" valeur={tendance.etat} cls={TENDANCE[tendance.etat]}
               detail={tendance.ecart_mm200_pct != null ? `${pct(tendance.ecart_mm200_pct)} vs moyenne 200 j` : tendance.detail} />
        <Tuile titre="Élan (RSI 14)" valeur={elan.rsi == null ? "—" : nf(elan.rsi, 0)} cls={zone === "surachat" ? "warn" : zone === "survente" ? "neu" : ""} detail={`zone ${zone}`} />
        <Tuile titre="Valorisation (PER)" valeur={f?.per == null ? "—" : nf(f.per, 1)} detail={f?.per_median ? `médiane des sociétés : ${nf(f.per_median, 1)}` : "non évaluée"} />
        <Tuile titre="Liquidité" valeur={liquidite.seances_sans_echange_pct == null ? "—" : `${nf(liquidite.seances_sans_echange_pct, 0)} %`}
               cls={liquidite.seances_sans_echange_pct >= 40 ? "warn" : ""} detail="de séances sans échange (60 j)" />
      </div>

      <div className="sy-perf">
        {[["1 jour", prix.variation_1j], ["1 mois", prix.perf_1m], ["3 mois", prix.perf_3m], ["6 mois", prix.perf_6m], ["1 an", prix.perf_1a]].map(([l, v]) => (
          <div key={l}><span className="muted">{l}</span><b className={tone(v)}>{v == null ? "—" : pct(v)}</b></div>
        ))}
        <div><span className="muted">Plus haut / bas 52 s</span><b>{nf(prix.plus_haut_52s)} / {nf(prix.plus_bas_52s)}</b></div>
        <div><span className="muted">Volatilité annuelle</span><b>{volatilite.annuelle_60j == null ? "—" : `${nf(volatilite.annuelle_60j, 0)} %`}</b>
          {volatilite.mediane_marche != null && <small className="muted">médiane {nf(volatilite.mediane_marche, 0)} %</small>}</div>
      </div>

      <h3>Lecture rapide</h3>
      <ul className="sy-points">
        {a.points.map((p, i) => <li key={i}><i className={`dot ${DOT[p.niveau]}`} aria-label={p.niveau} />{p.texte}</li>)}
      </ul>

      <h3>Signaux de retournement <small className="muted">(10 dernières séances)</small></h3>
      {a.signaux.length === 0 ? <p className="muted">Aucun signal récent.</p> : (
        <div className="sy-signaux">
          {a.signaux.map((s) => {
            const n = NIVEAU[s.stats_marche.niveau];
            return (
              <div key={s.id} className="sy-signal">
                <div><span className={`sens ${s.sens}`}>{s.sens === "haussier" ? "▲ Haussier" : "▼ Baissier"}</span> <strong>{s.libelle}</strong>
                  <span className="muted"> · il y a {s.il_y_a} séance{s.il_y_a > 1 ? "s" : ""}</span></div>
                <div><span className={`chip-n ${n.cls}`}>{n.label}</span> <small className="muted">{phrasePreuve(s.stats_marche, s.sens)}</small></div>
              </div>
            );
          })}
        </div>
      )}

      {f && (
        <>
          <h3>Fondamentaux <small className="muted">(exercice {f.exercice})</small></h3>
          <div className="sy-fond">
            {[["PER", f.per, nf(f.per, 1), f.per_median && `méd. ${nf(f.per_median, 1)}`], ["Rendement du dividende", f.rendement, `${nf(f.rendement, 1)} %`, f.rendement_median && `méd. ${nf(f.rendement_median, 1)} %`],
              ["ROE", f.roe, `${nf(f.roe, 1)} %`, f.roe_median && `méd. ${nf(f.roe_median, 1)} %`], ["Taux de distribution", f.payout, `${nf(f.payout, 0)} %`, null],
              ["Marge nette", f.marge_nette, `${nf(f.marge_nette, 1)} %`, null], ["Croissance du résultat", f.croissance_resultat, pct(f.croissance_resultat, 0), null],
              ["Dette / capitaux propres", f.dette_cp, `×${nf(f.dette_cp, 2)}`, null]].map(([l, raw, txt, ref]) => (
              <div key={l}><span className="muted">{l}</span><b>{raw == null ? "—" : txt}</b>{ref && raw != null && <small className="muted">{ref}</small>}</div>
            ))}
          </div>
        </>
      )}

      {a.publications.length > 0 && (
        <>
          <h3>Publications de la société <small className="muted">(30 jours)</small></h3>
          <ul className="list">{a.publications.map((d) => <li key={d.url}><span className="muted">{d.date}</span> <a href={d.url} target="_blank" rel="noreferrer">{d.titre}</a></li>)}</ul>
        </>
      )}
      <p className="muted small">{a.avertissement}</p>
    </div>
  );
}
