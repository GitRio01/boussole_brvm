import React, { useEffect, useMemo, useState } from "react";
import { api } from "./api.js";
import { nf } from "./format.js";
import { Flag, Logo, useLogos } from "./Logo.jsx";

const EXCHANGE = 0.3;   // commission BRVM 0,2 % + DC/BR 0,1 %
const tel = (s) => (s || "").split(";").map((x) => x.trim()).filter(Boolean);
const url = (w) => (/^https?:\/\//.test(w) ? w : `https://${w}`);

function Card({ s, onSimulate }) {
  const { byId, sgi } = useLogos();
  const c = s.conditions;
  const total = c?.courtage_pct != null ? c.courtage_pct + EXCHANGE : null;
  return (
    <article className="card sgi">
      <header><Logo src={byId[sgi[s.id]]?.logo} name={s.name} size={52} /><h3>{s.name}</h3><span className="tag"><Flag code={s.country} size={16} /> {s.country_name}</span></header>
      {c ? (
        <div className="cond">
          <div className="cond-main">
            <div><span className="muted small">Courtage {c.courtage_kind === "max" ? "(maximum)" : ""}</span><b>{c.courtage_pct != null ? `${nf(c.courtage_pct, 2)} %` : "—"}</b></div>
            <div><span className="muted small">Dépôt minimum</span><b>{c.depot_min != null ? `≈ ${nf(c.depot_min)} FCFA` : "à demander"}</b></div>
            {total != null && <div><span className="muted small">Ordre de 1 M FCFA</span><b>≈ {nf((1e6 * total) / 100)} FCFA</b></div>}
          </div>
          {c.details.length > 0 && (
            <details><summary>Autres frais</summary>
              <dl>{c.details.map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{v}</dd></React.Fragment>)}</dl></details>
          )}
          <p className="src small muted">Source : <a href={c.source_url} target="_blank" rel="noreferrer">{c.source_label}</a></p>
          {c.courtage_pct != null && <button className="ghost" onClick={() => onSimulate({ name: s.name, rate: c.courtage_pct })}>Simuler avec ces frais</button>}
        </div>
      ) : <p className="muted small nocond">Tarifs non publiés : à demander à la SGI (courtage, dépôt minimum, tenue de compte).</p>}
      <ul className="contact">
        {s.address && <li>{s.address}</li>}
        {tel(s.phone).map((p) => <li key={p}>{p}</li>)}
        {s.email && <li><a href={`mailto:${s.email}`}>{s.email}</a></li>}
        {s.website && <li><a href={url(s.website)} target="_blank" rel="noreferrer">{s.website.replace(/^https?:\/\//, "")}</a></li>}
      </ul>
    </article>
  );
}

export default function Sgi({ onSimulate }) {
  const [s, setS] = useState({ data: null, error: null });
  const [country, setCountry] = useState("Tous");
  const [q, setQ] = useState("");
  const [onlyKnown, setOnlyKnown] = useState(false);
  useEffect(() => { api.sgi().then((data) => setS({ data, error: null })).catch((error) => setS({ data: null, error })); }, []);
  const d = s.data;
  const countries = useMemo(() => (d ? ["Tous", ...[...new Set(d.sgis.map((x) => x.country_name))].sort((a, b) => a.localeCompare(b))] : []), [d]);
  const list = useMemo(() => (d?.sgis || []).filter((x) => (country === "Tous" || x.country_name === country) && (!onlyKnown || x.conditions)
    && x.name.toLowerCase().includes(q.toLowerCase())), [d, country, q, onlyKnown]);
  if (s.error) return <section className="page"><p className="muted">Annuaire indisponible : {s.error.message}</p></section>;
  if (!d) return <section className="page"><p className="muted">Chargement…</p></section>;
  const known = d.sgis.filter((x) => x.conditions).length;

  return (
    <section className="page">
      <header className="page-head">
        <h2>Les SGI</h2>
        <p>Pour acheter ou vendre des actions de la BRVM, il faut passer par une société de gestion et d'intermédiation. Voici l'annuaire et leurs conditions quand elles sont publiées.</p>
      </header>

      <div className="card">
        <h3>Ce que coûte un ordre de bourse</h3>
        <div className="fees">
          {d.common_fees.map((f) => <div key={f.label}><b>{nf(f.rate_pct, 1)} %</b><span>{f.label.split(" (")[0]}</span><small className="muted">identique pour toutes les SGI</small></div>)}
          <div className="plus"><b>≈ 0,5 – 1,5 %</b><span>Courtage de la SGI</span><small className="muted">libre, propre à chaque SGI</small></div>
        </div>
        <p className="muted small">{d.courtage_note} {d.opening_note}</p>
      </div>

      <div className="controls filters">
        <div className="seg scrollx" role="group" aria-label="Pays">{countries.map((c) => <button key={c} className={country === c ? "on" : ""} onClick={() => setCountry(c)}>{c}</button>)}</div>
        <input type="search" placeholder="Chercher une SGI" aria-label="Chercher une SGI" value={q} onChange={(e) => setQ(e.target.value)} />
        <label className="check"><input type="checkbox" checked={onlyKnown} onChange={(e) => setOnlyKnown(e.target.checked)} /> Tarifs publiés ({known})</label>
      </div>
      <p className="muted small">{list.length} SGI</p>
      <div className="sgi-grid">{list.map((x) => <Card key={x.id} s={x} onSimulate={onSimulate} />)}</div>
      {!list.length && <p className="muted">Aucune SGI ne correspond.</p>}

      <p className="muted small foot">Annuaire mis à jour le {d.updated}. Les tarifs peuvent changer : confirmez-les par écrit auprès de la SGI avant d'ouvrir un compte, et vérifiez son agrément auprès de l'AMF-UMOA.
        Sources : {d.sources.map((x, i) => <React.Fragment key={x.url}>{i > 0 && " · "}<a href={x.url} target="_blank" rel="noreferrer">{x.label}</a></React.Fragment>)}.</p>
    </section>
  );
}
