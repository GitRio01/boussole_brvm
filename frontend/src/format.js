/** Formats français partagés par les nouvelles pages. */
export const nf = (v, d = 0) => (v == null || Number.isNaN(v) ? "—" : new Intl.NumberFormat("fr-FR", { maximumFractionDigits: d }).format(v));
export const pct = (v, d = 1) => (v == null || Number.isNaN(v) ? "—" : `${v > 0 ? "+" : ""}${nf(v, d)} %`);
export const pctPlain = (v, d = 1) => (v == null || Number.isNaN(v) ? "—" : `${nf(v, d)} %`);
export const fcfa = (v) => (v == null ? "—" : `${nf(v)} FCFA`);
/** 1 250 000 -> « 1,25 M » ; 3 400 000 000 -> « 3,4 Md ». */
export const compact = (v, d = 2) => (v == null ? "—" : Math.abs(v) >= 1e9 ? `${nf(v / 1e9, d)} Md` : Math.abs(v) >= 1e6 ? `${nf(v / 1e6, d)} M` : nf(v));
export const tone = (v) => (v > 0 ? "up" : v < 0 ? "down" : "");
