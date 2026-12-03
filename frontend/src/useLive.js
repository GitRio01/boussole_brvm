import { useEffect, useState } from "react";
import { api } from "./api.js";

/** Dernier instantané de chaque action en séance ({date, quotes}) : relu toutes les `ms` ms (plus lentement si l'onglet est caché). */
export function useLive(ms = 30000) {
  const [live, set] = useState(null);
  useEffect(() => {
    let on = true, timer;
    const tick = () => api.live().then((d) => on && set(d)).catch(() => {}).finally(() => {
      if (on) timer = setTimeout(tick, document.hidden ? ms * 4 : ms);
    });
    tick();
    return () => { on = false; clearTimeout(timer); };
  }, [ms]);
  return live;
}

/** Remplace, pour la séance en cours, les cours du jour par les derniers instantanés (une fois la clôture écrite en base, la clôture prime). */
export function overlayLive(rows, live) {
  if (!rows || !live?.date) return rows;
  return rows.map((r) => {
    const q = live.quotes?.[r.ticker];
    if (!q || !["action", "indice"].includes(r.instrument_type) || live.date < r.last_date) return r;
    const memeJour = live.date === r.last_date;          // la base garde déjà la ligne du jour (dernière valeur écrite à chaque relevé)
    if (memeJour && !live.en_cours) return r;             // séance terminée : la base (confirmée à 17 h) fait foi
    return { ...r, last_date: live.date, last_close: q.last, variation: q.variation ?? r.variation,
      open: q.open ?? r.open, high: q.high ?? r.high, low: q.low ?? r.low, volume: q.volume ?? r.volume,
      ...(memeJour ? {} : { previous_close: r.last_close, previous_date: r.last_date }), en_seance: true };
  });
}

/** Historique + bougie du jour : en séance, la dernière bougie suit le direct (remplacée si la date existe déjà, sinon ajoutée). */
export function withLiveBar(history, stock) {
  if (!history?.length || !stock?.en_seance || !stock.last_date || stock.last_close == null) return history;
  const last = history[history.length - 1];
  if (stock.last_date < last.session_date) return history;
  const c = stock.last_close, o = stock.open ?? c;
  const bar = { ...(stock.last_date === last.session_date ? last : {}), session_date: stock.last_date, open: o, close: c,
    high: Math.max(stock.high ?? c, o, c), low: Math.min(stock.low ?? c, o, c), volume: stock.volume ?? last.volume ?? 0 };
  return stock.last_date === last.session_date ? [...history.slice(0, -1), bar] : [...history, bar];
}
