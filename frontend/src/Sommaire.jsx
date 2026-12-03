import React from "react";

// Disposition « article » : sommaire numéroté cliquable. Les liens défilent vers la section sans toucher à l'adresse (#/page).
export const aller = (id) => document.getElementById(id)?.scrollIntoView({ behavior: "smooth", block: "start" });

export function Sommaire({ titre = "Sommaire", entrees }) {
  return (
    <nav className="card art-toc" aria-label={titre}>
      <h3>{titre}</h3>
      <ol>
        {entrees.map(([id, libelle]) => (
          <li key={id}><button type="button" onClick={() => aller(id)}>{libelle}</button></li>
        ))}
      </ol>
    </nav>
  );
}

// Encadré d'appel à l'action en fin de page.
export function Encadre({ titre, children, actions }) {
  return (
    <aside className="card art-cta">
      <h3>{titre}</h3>
      <p>{children}</p>
      {actions && <div className="art-cta-actions">{actions}</div>}
    </aside>
  );
}
