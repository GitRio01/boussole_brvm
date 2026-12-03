import React, { useMemo, useState } from "react";
import { api } from "./api.js";
import { LABEL, classe, repartition } from "./sentiment.js";
import { useLoad } from "./useLoad.js";

export default function News({ onOpen }) {
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState("tous");
  const { data, error, loading } = useLoad(() => api.latestNews(200), []);
  const list = useMemo(() => (data || []).filter((a) => (filter === "tous" || classe(a.sentiment) === filter)
    && `${a.title} ${a.ticker || ""}`.toLowerCase().includes(q.toLowerCase())), [data, q, filter]);
  const rep = repartition(data || []);
  return (
    <section className="page">
      <header className="page-head">
        <h1>Actualités &amp; sentiment</h1>
        <p>Les derniers articles collectés (Sika Finance, Richbourse, BRVM.org) avec leur score de sentiment. Le score vient d'un lexique financier français : c'est un indicateur approximatif, pas un avis.</p>
      </header>
      {loading ? <p className="muted">Chargement…</p> : error ? <p className="muted">Actualités indisponibles : {error.message}</p> : (
        <div className="card">
          <div className="card-head">
            <div>
              <div className="card-title">{list.length} article(s)</div>
              {rep && <div className="muted small">Sur l'ensemble : {rep.pos} % positifs, {rep.neu} % neutres, {rep.neg} % négatifs</div>}
            </div>
            <div className="controls-inline">
              <div className="seg-soft" role="group" aria-label="Sentiment">
                {[["tous", "Tous"], ["pos", "Positif"], ["neu", "Neutre"], ["neg", "Négatif"]].map(([k, l]) => (
                  <button key={k} className={filter === k ? "on" : ""} aria-pressed={filter === k} onClick={() => setFilter(k)}>{l}</button>
                ))}
              </div>
              <label className="search-box"><input type="search" placeholder="Chercher dans les titres" aria-label="Chercher dans les titres" value={q} onChange={(e) => setQ(e.target.value)} /></label>
            </div>
          </div>
          <ul className="news-list">
            {list.map((a) => {
              const c = classe(a.sentiment);
              return (
                <li key={a.id}>
                  <div>
                    <a href={a.url} target="_blank" rel="noreferrer" className="news-t">{a.title}</a>
                    <div className="muted small">{a.source}{a.published_at ? ` · ${a.published_at.slice(0, 10)}` : ""}
                      {a.ticker && <> · <button className="link" onClick={() => onOpen(a.ticker)}>{a.ticker}</button></>}</div>
                  </div>
                  {c ? <span className={`pill-s ${c}`}>{LABEL[c]}</span> : <span className="muted small">non noté</span>}
                </li>
              );
            })}
            {!list.length && <li className="muted">Aucun article.</li>}
          </ul>
        </div>
      )}
    </section>
  );
}
