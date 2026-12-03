/** Aligne, dans TOUS les tableaux, chaque colonne sur son en-tête : un chiffre se place sous son titre (à droite si le titre est à droite,
 *  centré si le titre est centré). Les lignes à cellules fusionnées (colSpan, « aucune valeur ») sont laissées telles quelles. */
function aligner(root = document) {
  root.querySelectorAll("table").forEach((table) => {
    const head = table.tHead?.rows?.[table.tHead.rows.length - 1];
    if (!head) return;
    const ths = [...head.cells];
    if (ths.some((th) => th.colSpan > 1)) return;
    const al = ths.map((th) => {
      const a = getComputedStyle(th).textAlign;
      return a === "right" || a === "end" ? "right" : a === "center" ? "center" : "left";
    });
    // en-tête à gauche alors que toutes les cellules de la colonne sont déjà à droite (td.num) : c'est l'en-tête qu'on aligne
    const lignes = [...table.tBodies].flatMap((b) => [...b.rows]).filter((r) => r.cells.length === ths.length && ![...r.cells].some((c) => c.colSpan > 1));
    ths.forEach((th, i) => {
      if (al[i] !== "left" || !lignes.length) return;
      if (lignes.every((r) => getComputedStyle(r.cells[i]).textAlign === "right" || getComputedStyle(r.cells[i]).textAlign === "end")) { al[i] = "right"; th.style.textAlign = "right"; }
    });
    for (const body of table.tBodies) {
      for (const row of body.rows) {
        if (row.cells.length !== ths.length || [...row.cells].some((c) => c.colSpan > 1)) continue;
        [...row.cells].forEach((c, i) => { if (c.tagName === "TD" && al[i] !== "left" && c.style.textAlign !== al[i]) c.style.textAlign = al[i]; });
      }
    }
  });
}

export function alignerTableaux() {
  let prevu = false;
  const planifier = () => {
    if (prevu) return;
    prevu = true;
    requestAnimationFrame(() => { prevu = false; aligner(); });
  };
  new MutationObserver(planifier).observe(document.body, { childList: true, subtree: true });
  planifier();
}
