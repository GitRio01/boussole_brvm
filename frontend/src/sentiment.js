/** Classement d'un score de sentiment [-1, +1] (voir app/nlp/sentiment.py) en trois catégories lisibles. */
export const SEUIL = 0.1;
export const classe = (s) => (s == null ? null : s > SEUIL ? "pos" : s < -SEUIL ? "neg" : "neu");
export const LABEL = { pos: "Positif", neu: "Neutre", neg: "Négatif" };

/** Répartition en % des trois classes (articles sans score ignorés). null si aucun article noté. */
export function repartition(articles) {
  const n = { pos: 0, neu: 0, neg: 0 };
  for (const a of articles) { const c = classe(a.sentiment); if (c) n[c] += 1; }
  const total = n.pos + n.neu + n.neg;
  if (!total) return null;
  const p = { pos: Math.round((100 * n.pos) / total), neg: Math.round((100 * n.neg) / total) };
  return { total, pos: p.pos, neg: p.neg, neu: 100 - p.pos - p.neg };
}

/** Sentiment moyen par ticker -> classe. */
export function parTicker(articles) {
  const acc = {};
  for (const a of articles) {
    if (!a.ticker || a.sentiment == null) continue;
    (acc[a.ticker] ||= []).push(a.sentiment);
  }
  return Object.fromEntries(Object.entries(acc).map(([t, v]) => [t, classe(v.reduce((x, y) => x + y, 0) / v.length)]));
}
