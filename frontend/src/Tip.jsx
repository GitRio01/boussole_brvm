import React from "react";
import { GLOSSARY } from "./glossary.js";

/** Contenu de l'infobulle d'un indicateur. */
export function TipBody({ id }) {
  const g = GLOSSARY[id];
  if (!g) return null;
  return (
    <span className="tip-bubble" role="tooltip">
      <b>{g.title}</b>
      <span>{g.what}</span>
      <span><i>Lecture.</i> {g.read}</span>
    </span>
  );
}

/** Petit « i » cliquable (clavier compris) qui affiche l'explication d'un indicateur. `align` : left | right. */
export default function Tip({ id, align = "left" }) {
  if (!GLOSSARY[id]) return null;
  return (
    <span className={`tip ${align === "right" ? "tip-right" : ""}`}>
      <button type="button" className="tip-i" aria-label={`Explication : ${GLOSSARY[id].title}`}>i</button>
      <TipBody id={id} />
    </span>
  );
}
