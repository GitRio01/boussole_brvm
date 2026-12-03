import React from "react";
import pkg from "../package.json";
import { Sommaire, Encadre } from "./Sommaire.jsx";

// À compléter si vous le souhaitez : la section « Qui est derrière ce projet ? » n'apparaît que si au moins un champ est renseigné.
const CREDITS = { auteur: "KOUAME KOMOE FERDINAND", etablissement: "", encadrement: "", telephone: "0778081652", whatsapp: "0778081652", email: "ferdinandkomoe@gmail.com" };
const indicatifCI = (n) => `225${n.replace(/\D/g, "")}`;   // numéros ivoiriens à 10 chiffres

const GROUPES = [
  ["Suivre le marché", [
    ["Tableau de bord", "Le résumé de la séance : les indices (BRVM Composite, BRVM 30, Prestige et tous les indices sectoriels), le Top 5 et le Flop 5, le nombre de titres en hausse, en baisse et constants, le sentiment des actualités et les obligations encore disponibles à l'achat. Pendant la séance, cours et indices se mettent à jour d'eux-mêmes toutes les 30 secondes ; les valeurs qui changent clignotent brièvement."],
    ["Marché · Actions", "Toutes les actions cotées dans un seul tableau : dernier cours, variation du jour, fourchette de variation attendue à 5 séances (intervalle à 90 %), PER et rendement du dividende. Un titre qui vient de publier un document est signalé : sa marge est élargie."],
    ["Marché · Obligations", "Les emprunts obligataires classés par rendement courant, avec filtres par catégorie et par échéance, médiane par catégorie et recherche. Le rendement n'est affiché que s'il est calculable et plausible, sinon « — » avec la raison."],
    ["Secteurs", "La performance de chaque grand secteur de la BRVM, comparée, et les titres qui le composent."],
    ["Acteurs du marché", "L'annuaire : sociétés cotées, émetteurs d'obligations, sociétés de gestion, banques teneurs de compte, agences de notation, avec filtres par catégorie et par pays."],
  ]],
  ["Comprendre un titre (page du titre)", [
    ["Graphique des cours", "Historique complet, bougies ou ligne, zoom à la molette, moyennes mobiles et autres indicateurs. Chaque indicateur a une infobulle qui explique ce qu'il mesure et comment le lire. Les repères (assemblées générales, dividendes, fractionnements) sont placés sur la courbe."],
    ["Évolution en séance", "Pendant la séance : le parcours du cours dans la journée, relevé toutes les 30 secondes. À la clôture, le dernier cours est conservé comme cours du jour."],
    ["Prévisions", "Une fourchette probable à 90 % à 5 séances et au-delà, avec des scénarios au choix. La plateforme n'annonce jamais « ça va monter » ou « ça va baisser »."],
    ["Canal de tendance", "L'historique complet en échelle logarithmique, la droite de tendance, les bandes à ± 1 et 2 écarts-types et le cône de prévision à 80 % : on voit si le cours est au-dessus ou en dessous de sa tendance de long terme."],
    ["Lecture rapide", "Un résumé en quelques lignes : où en est le cours, les signaux récents, les fondamentaux et les dernières publications de la société."],
    ["Analyse", "Au-delà de la tendance : zones où le cours passe son temps, volatilité sur 20 et 60 séances, saisonnalité (part de séances en hausse, pire et meilleur cas), temps de retour vers la tendance, et valorisation par le PER comparé à son propre historique."],
    ["Fondamentaux", "Chiffre d'affaires, résultat net, bénéfice par action (BNPA), dividende par action et payout, exercice par exercice, sur tout l'historique disponible (jusqu'à 2002 pour certains titres). Bilan et rentabilité : ROE, ROA, autonomie financière, endettement. La source de chaque année est indiquée."],
    ["Export", "L'historique et la prévision d'un titre s'exportent en fichier CSV (qui s'ouvre directement dans Excel) ; la page s'imprime ou s'enregistre en PDF."],
  ]],
  ["Repérer et s'informer", [
    ["Alertes", "Les titres dont un indicateur vient de changer de sens (possible retournement). Chaque signal est accompagné de son bilan réel : combien de fois il a fonctionné dans le passé de la BRVM, avant d'y accorder de la confiance."],
    ["Actualités & sentiment", "Les publications récentes (communiqués, avis, convocations, presse) rattachées au bon titre, avec leur tonalité (positive, neutre, négative), recherche et filtres."],
  ]],
  ["Tester et agir", [
    ["Simulation", "« Et si j'avais investi ? » avec les vrais cours, les frais de la SGI choisie et les dividendes perçus ; ou « et demain ? » avec une fourchette à 90 % pour la valeur future d'un portefeuille de plusieurs titres."],
    ["SGI", "L'annuaire des sociétés de bourse par pays, leurs frais de courtage quand ils sont publiés, et le coût réel d'un ordre (barème commun de la BRVM + courtage)."],
  ]],
  ["Vérifier et comprendre", [
    ["Lexique", "Tous les mots utilisés sur la plateforme (PER, BNPA, coupon, volatilité, signal, SGI…), définis simplement, avec recherche et rubriques."],
    ["Bilan des modèles", "La note des modèles de prévision sur le passé : font-ils mieux qu'une règle simple ? Les résultats sont montrés tels quels, y compris quand ils sont décevants."],
  ]],
];


const PRINCIPES = [
  ["Aucun conseil d'achat ou de vente", "La plateforme décrit et mesure ; elle ne dit jamais « achetez » ou « vendez »."],
  ["Un chiffre faux est pire qu'un chiffre absent", "Quand une donnée n'est pas vérifiable, elle est écartée ou signalée (« — », avertissement orange), jamais devinée."],
  ["L'incertitude est affichée", "Les prévisions sont des fourchettes (9 cas sur 10), avec un test de fiabilité quand l'historique le permet."],
  ["Chaque affirmation a sa preuve", "Les alertes, dividendes et frais renvoient à leur source ou à l'extrait du document d'origine."],
];

const SOURCES = [
  ["Cours des actions", "Séances de la BRVM depuis 1998, fusion de Sika Finance et Richbourse, ajustées des fractionnements d'actions pour que les comparaisons dans le temps soient justes. Les erreurs isolées (cours aberrant d'une seule séance, séances fantômes des jours fériés) sont repérées et retirées. En séance, les cours sont relevés toutes les 30 secondes ; le dernier cours devient la clôture du jour, confirmée ensuite par la collecte du soir."],
  ["Documents officiels", "Avis, convocations d'assemblées générales, communiqués, calendriers de paiement des dividendes et états financiers publiés sur brvm.org."],
  ["Chiffres des sociétés", "Chiffre d'affaires, résultat net, bénéfice par action et dividendes par exercice (Sika Finance), complétés par la lecture des bilans PDF (résultat net, capitaux propres, dette, jusqu'à 2002 pour certains titres) et des documents officiels (dividendes versés et leurs dates)."],
  ["Obligations", "Cotations et paiements des emprunts. Le rendement courant n'est affiché que s'il est calculable et plausible."],
  ["Frais des SGI", "Barème commun de la BRVM (0,2 % + 0,1 %) et conditions des SGI quand elles sont publiées ; à confirmer par écrit auprès de la SGI."],
];

const LIMITES = [
  "Pour certains titres, les dividendes anciens ne sont pas connus : sur de longues périodes, le résultat d'une simulation est alors sous-estimé, et la page le dit.",
  "Le bénéfice par action n'est publié qu'à partir de 2021. Avant, il peut être estimé (résultat net du bilan ÷ nombre d'actions actuel) quand le nombre d'actions est resté stable : ces points sont marqués « estimé » (pointillés) et ne servent à aucun autre calcul. Sinon, il reste « — ».",
  "Pendant la séance, les cours affichés sont ceux relevés toutes les 30 secondes sur Sika Finance, sans heure précise ; ils peuvent avoir quelques secondes de retard. Hors séance, c'est la dernière clôture.",
  "Les prévisions à long terme (plusieurs années) reposent sur peu de périodes comparables : elles sont plus approximatives que celles à un an ou moins.",
  "Les alertes sont des régularités statistiques observées dans le passé ; elles ne garantissent rien pour l'avenir.",
  "Les frais des SGI sont indicatifs. Taxes, tenue de compte et conditions peuvent varier selon la SGI et le pays.",
  "Une donnée peut être en retard ou incomplète si une source n'était pas disponible lors de la dernière collecte.",
];

const ENTREES = [["s-but", "À quoi sert cette plateforme ?"], ["s-contenu", "Ce que vous trouverez"], ["s-principes", "Nos principes"], ["s-donnees", "D'où viennent les données ?"], ["s-limites", "Limites à connaître"], ["s-avertissement", "Avertissement"], ["s-contact", "Qui est derrière ce projet ?"]];

export default function Apropos({ onNavigate }) {
  const credits = Object.values(CREDITS).some(Boolean);
  return (
    <section className="page ap article">
      <header className="page-head">
        <h2>À propos de Boussole BRVM</h2>
        <p>Un outil pour comprendre le marché des actions et des obligations de la BRVM : lire les chiffres, mesurer l'incertitude et tester une idée sans risquer d'argent.</p>
      </header>

      <Sommaire entrees={ENTREES} />

      <div className="card ap-hero" id="s-but">
        <h3>1. À quoi sert cette plateforme ?</h3>
        <p>La BRVM est le marché boursier commun de huit pays de l'UEMOA. L'information y est dispersée : cours chez un site, avis et dividendes dans des PDF, tarifs des sociétés de bourse ailleurs.
          Boussole BRVM rassemble ces sources au même endroit, vérifie ce qui peut l'être et présente le résultat de façon lisible, avec ses limites.</p>
        <p className="muted small">L'objectif est d'aider à prendre une décision éclairée, pas de la prendre à la place de l'utilisateur.</p>
      </div>

      <div className="card" id="s-contenu">
        <h3>2. Ce que vous trouverez</h3>
        <p className="muted small">Chaque page se lit sans connaissance préalable : les termes techniques ont une infobulle.</p>
      </div>
      {GROUPES.map(([titre, items], i) => (
        <div className="card" key={titre}>
          <h3>2.{i + 1} {titre}</h3>
          <dl className="ap-liste">
            {items.map(([t, d]) => <React.Fragment key={t}><dt>{t}</dt><dd>{d}</dd></React.Fragment>)}
          </dl>
        </div>
      ))}

      <div className="card" id="s-principes">
        <h3>3. Nos principes</h3>
        <div className="ap-grid">
          {PRINCIPES.map(([t, d]) => <div className="ap-item" key={t}><b>{t}</b><p className="muted small">{d}</p></div>)}
        </div>
      </div>

      <div className="card" id="s-donnees">
        <h3>4. D'où viennent les données ?</h3>
        <dl className="ap-liste">
          {SOURCES.map(([t, d]) => <React.Fragment key={t}><dt>{t}</dt><dd>{d}</dd></React.Fragment>)}
        </dl>
        <p className="muted small">Les données sont collectées régulièrement, de façon automatique. La date de la dernière séance disponible est rappelée dans le menu de gauche.</p>
      </div>

      <div className="card" id="s-limites">
        <h3>5. Limites à connaître</h3>
        <ul className="ap-limites">{LIMITES.map((l) => <li key={l}>{l}</li>)}</ul>
      </div>

      <div className="card ap-legal" id="s-avertissement">
        <h3>6. Avertissement</h3>
        <p>Boussole BRVM est un projet personnel. Il n'est affilié ni à la BRVM, ni au CREPMF, ni à une société de bourse. Les informations sont fournies à titre indicatif et pédagogique ;
          elles ne constituent ni un conseil en investissement ni une recommandation personnalisée. Les performances passées ne préjugent pas des performances futures, et tout placement en bourse
          peut entraîner une perte en capital. Avant d'investir, adressez-vous à une société de gestion et d'intermédiation agréée.</p>
      </div>

      {credits && (
        <div className="card" id="s-contact">
          <h3>7. Qui est derrière ce projet ?</h3>
          <dl className="ap-liste">
            {CREDITS.auteur && <><dt>Réalisation</dt><dd>{CREDITS.auteur}</dd></>}
            {CREDITS.etablissement && <><dt>Établissement</dt><dd>{CREDITS.etablissement}</dd></>}
            {CREDITS.encadrement && <><dt>Encadrement</dt><dd>{CREDITS.encadrement}</dd></>}
            {CREDITS.telephone && <><dt>Téléphone</dt><dd><a href={`tel:+${indicatifCI(CREDITS.telephone)}`}>{CREDITS.telephone}</a></dd></>}
            {CREDITS.whatsapp && <><dt>WhatsApp</dt><dd><a href={`https://wa.me/${indicatifCI(CREDITS.whatsapp)}`} target="_blank" rel="noopener noreferrer">{CREDITS.whatsapp}</a></dd></>}
            {CREDITS.email && <><dt>E-mail</dt><dd><a href={`mailto:${CREDITS.email}`}>{CREDITS.email}</a></dd></>}
          </dl>
        </div>
      )}

      <Encadre titre="Prêt à explorer ?" actions={onNavigate && <>
        <button className="btn" onClick={() => onNavigate("marche")}>Ouvrir le marché</button>
        <button className="btn ghost" onClick={() => onNavigate("lexique")}>Consulter le lexique</button></>}>
        Commencez par le tableau de bord, puis ouvrez un titre pour voir ses prévisions, ses fondamentaux et son analyse. Un mot vous échappe ? Le lexique l'explique simplement.
      </Encadre>

      <details className="card ap-tech">
        <summary>Sous le capot</summary>
        <p className="muted small">Interface : React et Vite, graphiques avec lightweight-charts. Données et calculs : Python (FastAPI), base SQL, modèles statistiques et d'apprentissage automatique, lecture automatique des documents PDF.
          Version de l'interface : {pkg.version}.</p>
      </details>
    </section>
  );
}
