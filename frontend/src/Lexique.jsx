import React, { useMemo, useState } from "react";
import { GLOSSARY } from "./glossary.js";
import { Sommaire, Encadre } from "./Sommaire.jsx";

// Une entrée = [terme, définition]. Les indicateurs du graphique viennent de glossary.js (mêmes textes que les infobulles).
const MANUELS = {
  "Marché et bourse": [
    ["BRVM", "Bourse Régionale des Valeurs Mobilières : le marché boursier commun aux huit pays de l'UEMOA, dont le siège est à Abidjan."],
    ["UEMOA", "Union Économique et Monétaire Ouest-Africaine : huit pays qui partagent le franc CFA (FCFA) et la BRVM."],
    ["Action", "Part du capital d'une entreprise. L'acheter, c'est en devenir actionnaire : on peut gagner si le cours monte et recevoir des dividendes, ou perdre si le cours baisse."],
    ["Obligation", "Prêt consenti à un État ou à une entreprise. En échange, l'émetteur verse des intérêts (le coupon) et rembourse le capital à l'échéance."],
    ["Titre", "Mot général pour une action ou une obligation."],
    ["Ticker (code)", "Abréviation d'un titre, par exemple SNTS pour Sonatel ou SGBC pour la Société Générale Côte d'Ivoire. Le suffixe (.SN, .CI…) indique le pays."],
    ["Cours", "Prix d'une action à un instant donné, en FCFA."],
    ["Séance", "Une journée de cotation. La BRVM cote du lundi au vendredi, hors jours fériés."],
    ["Ouverture, plus haut, plus bas, clôture", "Les quatre prix d'une séance : le premier cours, le plus élevé, le plus bas et le dernier. La clôture est le prix de référence de la journée."],
    ["Clôture", "Dernier cours d'une séance. C'est lui qui sert à calculer les variations et les performances."],
    ["Variation", "Écart du cours par rapport à la séance précédente du titre, en pourcentage. Positive (▲, en vert) : le cours a monté ; négative (▼, en rouge) : il a baissé."],
    ["Limite de variation journalière", "Sur la BRVM, un cours ne peut pas bouger au-delà d'un certain pourcentage en une séance. Une variation bien supérieure dans les données est donc suspecte."],
    ["Séance en cours / direct", "Pendant la séance (de 09:00 à 15:30, heure d'Abidjan), la plateforme relève les cours toutes les 30 secondes. Les valeurs qui changent clignotent. Le dernier cours devient la clôture du jour, confirmée ensuite par la collecte du soir."],
    ["Évolution en séance", "Courbe du cours d'un titre au fil de la journée, à partir des relevés toutes les 30 secondes."],
    ["Titre en hausse, en baisse, constant", "Selon que la clôture est au-dessus, au-dessous ou égale à celle de la séance précédente."],
    ["Non coté (séance)", "Titre sans transaction à une séance : il n'a pas de nouveau cours ce jour-là."],
    ["Top 5 / Flop 5", "Les cinq plus fortes hausses et les cinq plus fortes baisses de la dernière séance."],
    ["Indice", "Un chiffre unique qui résume l'évolution d'un ensemble de titres. Il se lit en points et non en FCFA."],
    ["BRVM Composite", "Indice qui regroupe toutes les actions cotées. C'est le thermomètre général du marché."],
    ["BRVM 30", "Indice des 30 sociétés les plus importantes et les plus échangées."],
    ["BRVM Prestige", "Indice d'un sous-ensemble de grandes sociétés sélectionnées sur des critères de taille et de liquidité."],
    ["Indices sectoriels", "Indices par secteur d'activité (finance, télécommunications, énergie, consommation, industrie, services publics, etc.)."],
    ["Capitalisation boursière", "Valeur de toute une société en bourse : cours × nombre d'actions. Sur la plateforme, c'est une estimation, car le nombre d'actions est déduit (résultat net ÷ BNPA)."],
    ["Valeur des transactions", "Montant échangé pendant une séance. Ici : volume × cours de clôture (estimation, sans les opérations de blocs)."],
    ["Liquidité", "Facilité à acheter ou vendre un titre rapidement sans faire bouger son prix. Un titre peu échangé est peu liquide."],
    ["Fractionnement (split)", "Division d'une action en plusieurs : le cours est divisé et le nombre d'actions multiplié, sans changer la valeur de la société. Les anciens cours sont ajustés pour que les comparaisons restent justes."],
    ["Cours ajusté", "Cours passés corrigés des fractionnements, pour comparer des cours de périodes différentes."],
    ["Assemblée générale (AG)", "Réunion des actionnaires d'une société. Elle approuve les comptes et vote le dividende."],
    ["SGI", "Société de Gestion et d'Intermédiation : l'intermédiaire agréé par qui l'on passe pour acheter ou vendre des titres à la BRVM."],
    ["Courtage", "Commission prise par la SGI sur chaque ordre. Elle varie d'une SGI à l'autre, en plus des frais communs à tout le marché."],
    ["Frais communs", "Frais d'un ordre de bourse fixés pour tout le marché (barème de la BRVM), qui s'ajoutent au courtage de la SGI. À confirmer par écrit auprès de la SGI."],
    ["Banque teneur de compte", "Banque qui conserve les titres d'un investisseur et tient son compte-titres."],
    ["Société de gestion", "Société qui gère des fonds ou des portefeuilles pour le compte de clients."],
    ["Agence de notation", "Organisme qui évalue la capacité d'un émetteur (État, entreprise) à rembourser ses dettes."],
    ["CREPMF", "Conseil Régional de l'Épargne Publique et des Marchés Financiers : le régulateur du marché financier de l'UEMOA."],
    ["Émetteur", "Société ou État qui émet des actions ou des obligations."],
  ],
  "Chiffres des sociétés (fondamentaux)": [
    ["Exercice", "Année comptable d'une société. Le dividende « 2024 » est celui de l'exercice 2024, souvent versé en 2025."],
    ["Chiffre d'affaires", "Total des ventes d'une société sur l'exercice."],
    ["PNB (produit net bancaire)", "Pour une banque, l'équivalent du chiffre d'affaires : ce que rapporte l'activité bancaire après les intérêts payés."],
    ["Résultat net", "Bénéfice (ou perte) de l'exercice une fois tout payé : charges, intérêts, impôts. Affiché en millions ou milliards de FCFA."],
    ["Marge nette", "Résultat net ÷ chiffre d'affaires, en %. Part du chiffre d'affaires qui reste en bénéfice."],
    ["BNPA (bénéfice par action)", "Résultat net ÷ nombre d'actions : le bénéfice revenant à une seule action, en FCFA."],
    ["BNPA estimé", "Avant 2021, le BNPA n'est pas publié. Quand c'est fiable (nombre d'actions stable, aucun fractionnement, résultats concordants), il est estimé : résultat net du bilan ÷ nombre d'actions actuel. Il est repéré par des points creux en pointillés et n'est jamais utilisé pour d'autres calculs."],
    ["Dividende", "Part du bénéfice reversée aux actionnaires, en FCFA par action. Il est décidé par l'assemblée générale."],
    ["Rendement du dividende", "Dividende par action ÷ cours, en %. Il indique ce que rapporte le dividende par rapport au prix payé."],
    ["Payout (taux de distribution)", "Dividende ÷ BNPA, en %. Part du bénéfice distribuée. Au-dessus de 100 %, la société distribue plus qu'elle ne gagne."],
    ["Croissance", "Évolution d'un chiffre par rapport à l'exercice précédent, en %."],
    ["TCAC (CAGR)", "Taux de croissance annuel moyen sur plusieurs années : la croissance « lissée » d'un chiffre."],
    ["PER (price/earnings ratio)", "Cours ÷ BNPA. Il indique en combien d'années de bénéfices on « rembourse » le prix de l'action. Un PER bas peut signaler un titre peu cher, un PER élevé un titre cher ou à forte croissance attendue."],
    ["PER historique (médiane)", "Valeur médiane du PER du titre sur son passé. Elle sert à situer le PER actuel par rapport à ce que le titre a connu."],
    ["Rang du PER", "Part des séances passées où le PER était plus bas que le PER actuel."],
    ["Bilan", "Photographie de ce que possède une société (actif) et de ce qu'elle doit (dettes et capitaux propres) à la fin d'un exercice."],
    ["Total de l'actif", "Tout ce que possède la société : trésorerie, immeubles, stocks, créances, etc."],
    ["Capitaux propres", "Ce qui appartient aux actionnaires : capital, réserves et bénéfices mis de côté."],
    ["ROE (rentabilité des capitaux propres)", "Résultat net ÷ capitaux propres (moyens quand l'exercice précédent est connu), en %. Mesure le bénéfice généré par l'argent des actionnaires."],
    ["ROA (rentabilité de l'actif)", "Résultat net ÷ total de l'actif, en %. Mesure le bénéfice généré par l'ensemble des moyens de la société."],
    ["Autonomie financière", "Capitaux propres ÷ total de l'actif, en %. Plus il est élevé, moins la société dépend de ses dettes."],
    ["Endettement financier", "Dettes financières (emprunts) de la société."],
    ["Dette nette", "Dettes financières moins la trésorerie disponible."],
    ["Levier", "Total de l'actif ÷ capitaux propres. Plus il est grand, plus la société s'appuie sur la dette."],
    ["Bilan PDF / Sika Finance / documents", "Origine d'un chiffre : état financier lu dans un PDF publié par la BRVM, fiche chiffrée de Sika Finance, ou document officiel (calendrier de paiement, communiqué). La source est indiquée pour chaque exercice."],
  ],
  "Obligations": [
    ["Emprunt obligataire", "Opération par laquelle un État ou une entreprise emprunte de l'argent à de nombreux investisseurs en émettant des obligations."],
    ["Coupon", "Intérêt versé périodiquement par l'obligation, en FCFA."],
    ["Périodicité", "Fréquence de paiement du coupon : annuelle, semestrielle, trimestrielle."],
    ["Échéance", "Date à laquelle l'emprunt arrive à terme et le capital est remboursé."],
    ["Années restantes", "Temps qui sépare aujourd'hui de l'échéance."],
    ["Rendement courant", "Coupon annuel ÷ cours de l'obligation, en %. Il n'est affiché que s'il est calculable et plausible, sinon « — »."],
    ["Emprunt d'État / emprunt privé", "Obligation émise par un État (ou un organisme public) ou par une entreprise. Les emprunts d'État sont en général considérés comme moins risqués."],
  ],
  "Prévisions et statistiques": [
    ["Intervalle de prévision à 90 %", "Fourchette dans laquelle le cours devrait se trouver neuf fois sur dix selon le modèle. Ce n'est ni une promesse ni une direction : la plateforme n'annonce jamais « ça monte » ou « ça baisse »."],
    ["Marge élargie", "Fourchette plus large que d'habitude pour un titre qui vient de publier un document : les variations qui suivent sont en moyenne 20 % plus amples."],
    ["Horizon", "Durée visée par une prévision ou un signal, en séances (5 séances ≈ une semaine de bourse)."],
    ["Volatilité", "Mesure de l'agitation d'un cours : plus elle est élevée, plus le cours varie fort et vite, à la hausse comme à la baisse."],
    ["Volatilité annualisée", "Volatilité ramenée à une année pour comparer les titres. Affichée sur les 20 et 60 dernières séances."],
    ["Écart-type (σ)", "Unité de mesure de la dispersion. Être à « + 2 σ » de la tendance veut dire être très au-dessus de ce qui est habituel."],
    ["Zone actuelle", "Position du cours par rapport à la droite de tendance, exprimée en écarts-types (σ) : sur la tendance, au-dessus, nettement au-dessus, etc."],
    ["Retour vers la droite (demi-vie)", "Temps moyen que met un écart à la tendance à se réduire de moitié, en séances."],
    ["Au-delà de ± 2 σ", "Part des séances où le cours s'est éloigné de plus de deux écarts-types de la tendance, comparée à ce qu'une loi normale donnerait."],
    ["Loi normale", "Courbe en cloche de référence en statistique. On la cite pour comparer : les cours réels s'en écartent souvent."],
    ["Saisonnalité", "Régularités selon le moment de l'année (mois, trimestre) observées dans le passé : part de séances en hausse, pire et meilleur cas."],
    ["Séances indépendantes", "Les observations voisines se ressemblent : le nombre de cas réellement indépendants est plus petit que le nombre brut. Il est indiqué entre parenthèses (« ≈ n indép. »)."],
    ["Percentile / rang", "Position dans un classement : « rang 20 % » signifie que 20 % des cas passés étaient plus bas."],
    ["Signal de retournement", "Changement de sens d'un indicateur technique (par exemple le RSI) qui a parfois précédé un changement de direction du cours. Ce n'est pas une prédiction."],
    ["Bilan d'un signal", "Combien de fois un type de signal a été suivi d'une hausse (ou d'une baisse) dans le passé de la BRVM. Il permet de juger de sa fiabilité avant d'y croire."],
    ["Signal haussier / baissier", "Signal qui, dans le passé, a plutôt précédé une hausse (haussier) ou une baisse (baissier)."],
    ["Test sur le passé (backtest)", "Mesure de ce qu'aurait donné un modèle ou un signal sur des périodes déjà connues, pour savoir s'il fait mieux qu'une règle simple."],
    ["Règle simple de référence", "Méthode sans modèle (par exemple « le cours reste le même ») à laquelle on compare les modèles : un modèle n'est utile que s'il la bat."],
    ["Tendance (droite) de long terme", "Trajectoire moyenne du cours sur tout son historique, tracée en échelle logarithmique."],
    ["Échelle logarithmique", "Échelle où un même écart en % occupe la même hauteur : un cours qui double paraît monter pareil, qu'il passe de 100 à 200 ou de 1 000 à 2 000."],
  ],
  "Actualités et sentiment": [
    ["Sentiment (tonalité)", "Ton d'une publication ou d'un article : positif, neutre ou négatif. Il est évalué automatiquement par lecture du texte et peut se tromper."],
    ["Communiqué", "Information publiée officiellement par une société ou la BRVM."],
    ["Avis / convocation", "Annonce officielle, par exemple la convocation des actionnaires à une assemblée générale."],
    ["Rattachement à un titre", "Association d'une publication à la bonne société, faite automatiquement d'après les noms cités."],
  ],
  "Simulation d'investissement": [
    ["Simulation", "Calcul « et si j'avais investi ? » avec les vrais cours, les frais et les dividendes, ou « et demain ? » avec une fourchette pour la valeur future d'un portefeuille."],
    ["Portefeuille", "Ensemble de titres détenus, avec un montant investi dans chacun."],
    ["Valeur du portefeuille", "Ce que vaudrait l'ensemble des titres à une date, frais déduits et dividendes inclus."],
    ["Fourchette à 90 %", "Valeur possible du portefeuille neuf fois sur dix, d'après la volatilité passée. Plus l'horizon est long, plus elle est large."],
    ["Coût d'un ordre", "Frais communs du marché + courtage de la SGI choisie, appliqués à chaque achat ou vente."],
  ],
  "Mots de la plateforme": [
    ["« — » (tiret)", "Donnée absente ou non vérifiable. La plateforme ne devine jamais un chiffre : un chiffre faux est pire qu'un chiffre absent."],
    ["Avertissement orange", "Message signalant une limite : donnée ancienne, calcul approximatif, source partielle."],
    ["Repères (sur le graphique)", "Marqueurs d'événements placés sur la courbe : assemblées générales, publications de dividendes, fractionnements."],
    ["Dernière séance", "Date du cours le plus récent affiché. Pendant la séance, il s'agit du jour en cours, avec des cours en direct."],
  ],
};

// une couleur par rubrique : repère visuel (barre à gauche, terme et survol)
const COULEURS = ["#0B7A5A", "#2b5fa8", "#E0912B", "#7c3aed", "#c0392b", "#0e8a9a", "#8a6d1d", "#5b6b66", "#b4478c"];
const ordre = (a, b) => a[0].localeCompare(b[0], "fr", { sensitivity: "base" });
const sansAccent = (t) => t.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();

export default function Lexique({ onNavigate }) {
  const [q, setQ] = useState("");
  const [cat, setCat] = useState("Toutes");
  const groupes = useMemo(() => {
    const tech = Object.values(GLOSSARY).map((g) => [g.title, `${g.what} ${g.read}`]);
    return { ...MANUELS, "Analyse technique (graphique)": tech };
  }, []);
  const cats = ["Toutes", ...Object.keys(groupes)];
  const n = sansAccent(q.trim());
  const filtres = Object.entries(groupes)
    .filter(([c]) => cat === "Toutes" || cat === c)
    .map(([c, items]) => [c, items.filter(([t, d]) => !n || sansAccent(`${t} ${d}`).includes(n))
      .sort((x, y) => (n ? Number(!sansAccent(x[0]).includes(n)) - Number(!sansAccent(y[0]).includes(n)) : 0) || ordre(x, y))])   // le terme cherché d'abord
    .filter(([, items]) => items.length);
  const total = filtres.reduce((s, [, i]) => s + i.length, 0);
  return (
    <section className="page ap lx article">
      <header className="page-head">
        <h2>Lexique</h2>
        <p>Tous les termes utilisés sur la plateforme, expliqués simplement. Cherchez un mot ou parcourez une rubrique.</p>
      </header>
      <div className="card">
        <label className="search-box"><input type="search" placeholder="Chercher un terme (ex. PER, dividende, coupon…)" aria-label="Chercher un terme" value={q} onChange={(e) => setQ(e.target.value)} /></label>
        <div className="seg-soft wrap" role="group" aria-label="Rubrique" style={{ marginTop: 10 }}>
          {cats.map((c) => <button key={c} className={cat === c ? "on" : ""} onClick={() => setCat(c)}>{c}</button>)}
        </div>
        <p className="muted small" style={{ margin: "10px 0 0" }}>{total} terme{total > 1 ? "s" : ""}</p>
      </div>
      {cat === "Toutes" && !n && <Sommaire titre="Sommaire des rubriques" entrees={Object.keys(groupes).map((c, i) => [`lx-${i}`, `${c} (${groupes[c].length})`])} />}
      {!total && <p className="muted">Aucun terme ne correspond à « {q} ».</p>}
      {filtres.map(([c, items]) => (
        <div className="card lx-card" key={c} id={`lx-${Object.keys(groupes).indexOf(c)}`} style={{ "--lx": COULEURS[Object.keys(groupes).indexOf(c) % COULEURS.length] }}>
          <h3>{Object.keys(groupes).indexOf(c) + 1}. {c}</h3>
          <dl className="lx-list">
            {items.map(([t, d]) => <div className="lx-row" key={t}><dt>{t}</dt><dd>{d}</dd></div>)}
          </dl>
        </div>
      ))}

      <Encadre titre="Un terme manque ?" actions={onNavigate && <button className="btn" onClick={() => onNavigate("marche")}>Retourner au marché</button>}>
        Les termes techniques du graphique ont aussi une infobulle sur chaque page. Écrivez-nous (page À propos) pour proposer un mot à ajouter.
      </Encadre>
      <p className="muted small">Ce lexique est pédagogique et ne constitue pas un conseil en investissement.</p>
    </section>
  );
}
