/** Points journaliers (jours ouvrés) entre deux niveaux, interpolés en log : sans eux l'axe du temps écrase la partie future. */
export function interpole(depart, cibles) {
  const pts = [depart, ...cibles], out = [depart];
  for (let k = 1; k < pts.length; k++) {
    const a = pts[k - 1], b = pts[k], t0 = Date.parse(`${a.time}T00:00:00Z`), t1 = Date.parse(`${b.time}T00:00:00Z`);
    for (let t = t0 + 864e5; t <= t1; t += 864e5) {
      const dt = new Date(t), j = dt.getUTCDay();
      if (j === 0 || j === 6) continue;
      const w = t === t1 ? 1 : (t - t0) / (t1 - t0);
      out.push({ time: dt.toISOString().slice(0, 10), value: Math.exp(Math.log(a.value) * (1 - w) + Math.log(b.value) * w) });
    }
  }
  return out;
}
