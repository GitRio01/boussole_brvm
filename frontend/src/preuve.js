import { nf } from "./format.js";

export const NIVEAU = {
  significatif: { label: "Efficacité démontrée", cls: "ok" },
  "non démontré": { label: "Non démontré", cls: "neu" },
  contraire: { label: "Plutôt le contraire", cls: "bad" },
  insuffisant: { label: "Trop peu de cas", cls: "low" },
};

/** « 58 % de hausses à 20 séances contre 52 % au hasard (210 cas) ». */
export function phrasePreuve(m, sens, horizon = 20) {
  if (!m || m.taux == null) return `Trop peu de cas passés pour juger (${m?.n ?? 0}).`;
  const mot = sens === "haussier" ? "hausses" : "baisses";
  return `${nf(100 * m.taux, 0)} % de ${mot} à ${horizon} séances après ce signal, contre ${nf(100 * m.base, 0)} % en moyenne (${nf(m.n)} cas).`;
}
