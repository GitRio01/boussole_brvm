/** Export côté navigateur : CSV (historique + prévision) et PDF via l'impression du navigateur. */
const csvCell = (v) => (v == null ? "" : /[;"\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : String(v));

export function downloadCsv(filename, rows) {
  // Séparateur « ; » et BOM : s'ouvre directement dans Excel en français.
  const text = "﻿" + rows.map((r) => r.map(csvCell).join(";")).join("\r\n");
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function stockCsv(ticker, history, f, events) {
  const rows = [["Titre", ticker], []];
  if (f) {
    rows.push(["Prévision", `${f.horizon} séances`, "date cible", f.target_date],
      ["Dernier cours", f.last_close, "date", f.last_date],
      ["Valeur centrale", f.predicted_close], ["Borne basse 90 %", f.lower_90], ["Borne haute 90 %", f.upper_90],
      ["Fiabilité mesurée de l'intervalle", f.interval_coverage ?? ""],
      ["Intervalle élargi (publication récente)", f.interval_widened ? "oui" : "non"], []);
  }
  rows.push(["Date", "Clôture", "Volume", "Variation %"]);
  (history || []).forEach((p) => rows.push([p.session_date, p.close, p.volume, p.variation]));
  if (events?.length) rows.push([], ["Repères"], ["Date", "Type", "Libellé"], ...events.map((e) => [e.date, e.kind, e.label]));
  downloadCsv(`${ticker}_previsions.csv`, rows);
}

export const printPage = () => window.print();
