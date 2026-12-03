import React, { useEffect, useMemo, useState } from "react";

/* Logos et drapeaux. Les logos viennent de public/logos/index.json (généré par `python -m scripts.collect_logos`) ;
   sans index ou sans logo pour un acteur, on affiche ses initiales : l'interface ne casse jamais. */
let promesse = null;
const charger = () => (promesse ||= fetch("/logos/index.json").then((r) => (r.ok ? r.json() : null)).catch(() => null));

/** Index des logos : { ready, entites, byId, tickers, sgi } (ready=false tant qu'il charge ; entites=[] s'il n'existe pas). */
const VILLES = [["abidjan", "CI"], ["cocody", "CI"], ["yamoussoukro", "CI"], ["cotonou", "BJ"], ["porto-novo", "BJ"], ["ouagadougou", "BF"], ["dakar", "SN"],
  ["bamako", "ML"], ["niamey", "NE"], ["lomé", "TG"], ["lome", "TG"], ["bissau", "GW"]];
/** Pays d'une fiche sans drapeau : déduit de la ville citée dans l'adresse (null si on ne peut pas savoir). */
const paysDepuisAdresse = (a) => { const t = (a || "").toLowerCase(); return VILLES.find(([v]) => new RegExp(`(^|[^a-zà-ÿ])${v}([^a-zà-ÿ]|$)`).test(t))?.[1] || null; };

export function useLogos() {
  const [raw, setRaw] = useState(undefined);
  useEffect(() => { let live = true; charger().then((d) => live && setRaw(d)); return () => { live = false; }; }, []);
  return useMemo(() => {
    const entites = (raw?.entites || []).map((e) => (e.pays_code ? e : (() => { const c = paysDepuisAdresse(e.adresse); return c ? { ...e, pays_code: c, pays: PAYS[c] } : e; })()));
    return { ready: raw !== undefined, entites, byId: Object.fromEntries(entites.map((e) => [e.id, e])), tickers: raw?.tickers || {}, sgi: raw?.sgi || {} };
  }, [raw]);
}

const initiales = (nom) => {
  const mots = (nom || "?").replace(/\(.*?\)/g, " ").split(/[\s\-/&']+/).filter((m) => /^[A-Za-zÀ-ÿ0-9]/.test(m) && m.length > 1);
  const i = mots.length > 1 ? mots.slice(0, 2).map((m) => m[0]).join("") : (mots[0] || nom || "?").slice(0, 2);
  return i.toUpperCase();
};
const teinte = (nom) => { let h = 0; for (const c of nom || "") h = (h * 31 + c.charCodeAt(0)) % 360; return h; };

export const PAYS = { BJ: "Bénin", BF: "Burkina Faso", CI: "Côte d'Ivoire", GW: "Guinée-Bissau", ML: "Mali", NE: "Niger", SN: "Sénégal", TG: "Togo" };

export function Flag({ code, size = 18 }) {
  const c = (code || "").toUpperCase();
  if (!PAYS[c]) return null;
  return <img className="flag" src={`/flags/${c.toLowerCase()}.svg`} width={size} height={Math.round(size * 0.75)} alt={PAYS[c]} title={PAYS[c]} />;
}

/** Logo (ou initiales si absent / illisible) dans une pastille blanche de `size` pixels. */
export function Logo({ src, name, size = 40 }) {
  const [ko, setKo] = useState(false);
  useEffect(() => setKo(false), [src]);
  if (src && !ko) return <span className="logo" style={{ width: size, height: size }}><img src={src} alt={`Logo de ${name || ""}`} loading="lazy" onError={() => setKo(true)} /></span>;
  return <span className="logo mono" style={{ width: size, height: size, fontSize: Math.round(size * 0.38), background: `hsl(${teinte(name)} 35% 90%)`, color: `hsl(${teinte(name)} 45% 28%)` }} aria-hidden="true">{initiales(name)}</span>;
}

/** Logo d'un titre coté (rapprochement ticker -> annuaire). */
export function TickerLogo({ ticker, name, size = 32 }) {
  const { byId, tickers } = useLogos();
  return <Logo src={byId[tickers[ticker]]?.logo} name={name || ticker} size={size} />;
}
