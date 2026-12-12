import React, { useMemo } from "react";
import { api } from "./api.js";
import { useLoad } from "./useLoad.js";
import { nf } from "./format.js";

/** Zone d'une action dans son canal de régression (droite log-linéaire de tout l'historique, σ = écart-type des résidus) et temps que le titre y passe.
 *  La COULEUR ne dépend pas du niveau d'écart-type : elle dépend de la part des séances que CE titre a passées dans la zone où il est aujourd'hui.
 *  Plus il y séjourne d'habitude, plus il est probable qu'il y reste (vert) ; une zone rarement fréquentée est rouge. */
export const NOMS = ["< −2σ", "−2σ à −1σ", "−1σ à 0", "0 à +1σ", "+1σ à +2σ", "> +2σ"];
const BORNES = [-2, -1, 0, 1, 2];
const SEUIL_HABITUELLE = 20;      // % de séances : au-delà, la zone est « habituelle » pour ce titre
const RECENT = 5;                 // « vient d'atteindre » : dans la zone depuis 5 séances au plus

export const NIVEAUX = [
  { classe: "zc-v2", min: 40, nom: "Zone dominante", court: "≥ 40 %", aide: "le titre y passe au moins 40 % de son temps : il y reste très souvent" },
  { classe: "zc-v1", min: SEUIL_HABITUELLE, nom: "Zone habituelle", court: "20–40 %", aide: "le titre y passe 20 à 40 % de son temps" },
  { classe: "zc-n", min: 8, nom: "Zone occasionnelle", court: "8–20 %", aide: "le titre n'y passe que 8 à 20 % de son temps" },
  { classe: "zc-r", min: 0, nom: "Zone rare", court: "< 8 %", aide: "le titre y passe moins de 8 % de son temps : il en repart en général vite" },
];
const niveau = (p) => NIVEAUX.find((n) => p >= n.min);
const indiceZone = (z) => BORNES.filter((b) => z >= b).length;

/** Calcule la zone d'une ligne de marché ; avec un cours en direct, z est recalculé : ln(cours / droite) / σ. */
export function zoneLigne(info, cours) {
  if (!info) return null;
  const z = cours > 0 && info.droite > 0 ? Math.log(cours / info.droite) / info.sigma : info.z;
  const k = indiceZone(z), part = info.parts[k], depuis = k === info.zone ? info.depuis : 1;
  return { z, k, part, reste: info.reste[k], depuis, pente: info.pente_pct_an, niveau: niveau(part),
    nouveau: part >= SEUIL_HABITUELLE && depuis <= RECENT };
}

/** Charge les zones une fois, et ajoute `zc` (objet) et `zcz` (part de temps dans la zone, pour le tri) à chaque ligne de marché. */
export function useZones(rows) {
  const { data } = useLoad(() => api.marketCanal().catch(() => []), []);
  const par = useMemo(() => Object.fromEntries((data || []).map((d) => [d.ticker, d])), [data]);
  return useMemo(() => (rows || []).map((r) => {
    const zc = r.instrument_type === "action" ? zoneLigne(par[r.ticker], r.last_close) : null;
    return { ...r, zc, zcz: zc ? zc.part : null };
  }), [rows, par]);
}

export function Pastille({ zc }) {
  if (!zc) return <span className="muted">—</span>;
  const txt = `Zone actuelle : ${NOMS[zc.k]} (${zc.z > 0 ? "+" : ""}${nf(zc.z, 1)} σ de la droite de régression). Ce titre a passé ${nf(zc.part, 0)} % de ses séances dans cette zone : ${zc.niveau.aide}.`
    + (zc.reste != null ? ` Historiquement, ${nf(zc.reste, 0)} % des fois où il y était, il y était encore 5 séances plus tard.` : "")
    + ` Dans la zone depuis ${zc.depuis} séance${zc.depuis > 1 ? "s" : ""}.`;
  return (
    <span className="zc-cell" title={txt}>
      <span className={`zc ${zc.niveau.classe}`}>{nf(zc.part, 0)} %</span>
      <small className="zc-nom">{NOMS[zc.k]}</small>
      {zc.nouveau && <span className="zc-flag zc-new" aria-label="Vient d'atteindre une zone habituelle">⚑ {zc.depuis} j</span>}
    </span>
  );
}

export function LegendeZones({ rows, onOpen }) {
  const nouveaux = (rows || []).filter((r) => r.zc?.nouveau).sort((a, b) => b.zc.part - a.zc.part);
  return (
    <div className="zc-legende noprint">
      <strong>Temps passé dans la zone actuelle :</strong>
      {NIVEAUX.map((n) => <span key={n.classe} className="zc-item"><i className={`zc ${n.classe}`}>{n.court}</i>{n.nom.toLowerCase()}</span>)}
      <span className="zc-item"><span className="zc-flag zc-new">⚑ 2 j</span>vient d'atteindre une zone habituelle (il y a 2 séances)</span>
      {nouveaux.length > 0 && (
        <div className="zc-alertes">
          <p className="chips"><strong>⚑ Viennent d'atteindre une zone où ils séjournent souvent ({nouveaux.length}) :</strong>
            {nouveaux.map((r) => (
              <button key={r.ticker} className="chip" onClick={() => onOpen?.(r.ticker)}>{r.ticker} <span className={`zc ${r.zc.niveau.classe}`}>{nf(r.zc.part, 0)} %</span></button>))}
          </p>
        </div>)}
      <small className="muted">Le pourcentage est la part des séances que ce titre a passées, depuis le début de son historique, dans la zone où il se trouve aujourd'hui
        (zones définies par l'écart à la droite de régression, en σ). La couleur ne dépend que de ce temps passé, pas du niveau d'écart-type. Cela décrit une habitude passée, pas une prévision :
        la page Analyse du titre donne le détail et les limites.</small>
    </div>
  );
}
