const BASE = import.meta.env.VITE_API_URL || "http://127.0.0.1:8000";

async function get(path) {
  const r = await fetch(`${BASE}${path}`);
  if (!r.ok) {
    let detail = r.statusText;
    try { detail = (await r.json()).detail || detail; } catch { /* corps non JSON */ }
    const err = new Error(detail);
    err.status = r.status;
    throw err;
  }
  return r.json();
}

export const api = {
  stocks: () => get("/stocks"),
  history: (t, limit = 5000) => get(`/stocks/${encodeURIComponent(t)}/history?limit=${limit}`),
  predict: (t, horizon = 5) => get(`/predict/${encodeURIComponent(t)}?horizon=${horizon}`),
  alerts: (days = 7, ticker) => get(`/alerts?days=${days}${ticker ? `&ticker=${encodeURIComponent(ticker)}` : ""}`),
  latestNews: (limit = 200) => get(`/news?limit=${limit}`),
  news: (t) => get(`/news/${encodeURIComponent(t)}`),
  scenario: (t, horizon = 20) => get(`/scenario/${encodeURIComponent(t)}?horizon=${horizon}`),
  statistiques: (t) => get(`/statistiques/${encodeURIComponent(t)}`),
  canal: (t, scenario = false) => get(`/canal/${encodeURIComponent(t)}?scenario=${scenario}`),
  market: () => get("/market"),
  marketCanal: () => get("/market/canal"),
  dividendes: () => get("/dividendes"),
  dividendesCalendrier: () => get("/dividendes/calendrier"),
  dividendesTitre: (t) => get(`/dividendes/${encodeURIComponent(t)}`),
  live: () => get("/live"),
  intraday: (t) => get(`/stocks/${encodeURIComponent(t)}/intraday`),
  signaux: (fenetre = 5) => get(`/signaux?fenetre=${fenetre}`),
  analyse: (t) => get(`/analyse/${encodeURIComponent(t)}`),
  obligations: () => get("/obligations"),
  marketResume: () => get("/market/resume"),
  events: (t, days = 400) => get(`/events/${encodeURIComponent(t)}?days=${days}`),
  fundamentals: (t) => get(`/fundamentals/${encodeURIComponent(t)}`),
  fundamentalsAll: () => get("/fundamentals"),
  sectors: () => get("/sectors"),
  sgi: () => get("/sgi"),
  simulation: ({ positions, horizon, sgiRate, taxRate, years, historyFrom }) =>
    get(`/simulation?positions=${encodeURIComponent(positions)}&horizon=${horizon}&sgi_rate=${sgiRate}&tax_rate=${taxRate}&history_years=${years}${historyFrom ? `&history_from=${historyFrom}` : ""}`),
  rejeu: ({ positions, plan, reinvestir, annees, debut, fin, retenue, sgiRate, taxRate }) =>
    get(`/simulation/rejeu?positions=${encodeURIComponent(positions)}&plan=${plan}&reinvestir=${reinvestir}&annees=${annees}${debut ? `&debut=${debut}` : ""}${fin ? `&fin=${fin}` : ""}&retenue=${retenue}&sgi_rate=${sgiRate}&tax_rate=${taxRate}`),
  evaluation: (horizon = 5) => get(`/evaluation?horizon=${horizon}`),
};
