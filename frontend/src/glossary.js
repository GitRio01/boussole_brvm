/** Explications courtes des indicateurs (infobulles). `what` = ce que c'est, `read` = comment le lire. */
export const GLOSSARY = {
  candle: { title: "Bougies", what: "Une bougie résume une séance : ouverture, plus haut, plus bas, clôture.",
    read: "Verte : clôture au-dessus de l'ouverture. Rouge : en dessous. Corps long = séance à sens unique ; corps fin et longues mèches = hésitation." },
  sma20: { title: "Moyenne mobile 20", what: "Cours moyen des 20 dernières séances (environ 1 mois). Elle lisse le bruit et montre la tendance courte.",
    read: "Cours au-dessus : tendance haussière à court terme ; en dessous : baissière. Elle sert aussi de support ou de résistance." },
  sma50: { title: "Moyenne mobile 50", what: "Cours moyen des 50 dernières séances (environ 2,5 mois) : la tendance moyenne.",
    read: "MM 20 au-dessus de la MM 50 : élan haussier ; croisement vers le bas : affaiblissement." },
  sma200: { title: "Moyenne mobile 200", what: "Cours moyen des 200 dernières séances (environ 10 mois) : la tendance de fond.",
    read: "Cours au-dessus : tendance de fond haussière. MM 50 qui passe au-dessus de la MM 200 : « croix d'or » ; en dessous : « croix de la mort »." },
  ema: { title: "Moyenne mobile exponentielle (EMA)", what: "Comme une moyenne mobile, mais les séances récentes pèsent plus. EMA 12 et EMA 26 servent à calculer le MACD.",
    read: "Elle réagit plus vite que la MM, mais donne aussi plus de fausses alertes." },
  bb: { title: "Bandes de Bollinger (20, 2)", what: "La MM 20 entourée de deux bandes à ± 2 écarts-types : elles mesurent la volatilité.",
    read: "Bandes larges : titre agité ; bandes serrées : calme, souvent avant un mouvement. Un cours collé à une bande indique une tendance forte, pas forcément un retournement. Environ 95 % des séances restent dans les bandes." },
  volume: { title: "Volume", what: "Nombre de titres échangés à chaque séance.",
    read: "Il confirme les mouvements : une hausse sur gros volume est plus crédible qu'une hausse sur faible volume. Un pic au sommet ou au creux marque souvent un tournant." },
  rsi: { title: "RSI (14 séances)", what: "Force des dernières hausses par rapport aux baisses, de 0 à 100.",
    read: "Au-dessus de 70 : suracheté, une pause est probable. En dessous de 30 : survendu, un rebond est possible. Entre 40 et 60 : neutre." },
  macd: { title: "MACD (12, 26, 9)", what: "Écart entre l'EMA 12 et l'EMA 26, avec sa ligne de signal (moyenne 9 jours) et un histogramme (MACD moins signal).",
    read: "Au-dessus de zéro : élan haussier. Croisement de la ligne de signal vers le haut : signal d'achat classique ; vers le bas : signal de vente. Histogramme qui se réduit : essoufflement." },
  events: { title: "Repères", what: "Publications autour du titre : convocation et résolutions d'AG, avis de dividende, fractionnement, autres documents.",
    read: "Passer la souris sur une séance marquée pour lire l'intitulé. Ces dates expliquent souvent un mouvement de cours ou un volume inhabituel." },
  canal: { title: "Canal de tendance", what: "Droite de régression du cours sur tout l'historique (échelle log) et bandes à ±1 et ±2 écarts-types.",
    read: "Il décrit où le cours se situe par rapport à sa tendance passée. Testé hors échantillon, il ne prédit pas la suite : ne pas l'utiliser comme signal d'achat ou de vente." },
  cone: { title: "Cône d'incertitude à 80 %", what: "Fourchette dans laquelle le cours devrait se trouver à 20, 60, 120 et 250 séances, d'après les variations passées du titre ramenées à sa volatilité du moment.",
    read: "Trait plein : la couverture mesurée hors échantillon est correcte (70–90 %). Pointillé : peu fiable pour ce titre. Aucune direction n'est annoncée." },
  scen: { title: "Scénario de tendance", what: "Prolongation de la droite du canal sur 12 mois.",
    read: "Hypothèse « la tendance passée continue », sans valeur prédictive démontrée sur la BRVM (elle fait moins bien que « le cours ne bouge pas »)." },
  forecast: { title: "Prévision", what: "Valeur centrale = dernier cours, avec un intervalle à 90 % qui s'élargit quand une publication récente de la société existe.",
    read: "Ce n'est pas une prédiction de hausse ou de baisse : l'intervalle indique l'amplitude de variation plausible." },
  roc: { title: "Variation sur 20 séances", what: "Évolution du cours en 20 séances (environ 1 mois).", read: "Positive : le titre a monté sur le mois ; négative : il a baissé." },
  bbwidth: { title: "Largeur des bandes", what: "Écart entre bande haute et bande basse, rapporté à la MM 20.", read: "Plus elle est grande, plus le titre est agité." },
  vol: { title: "Écart-type quotidien", what: "Variation quotidienne typique du titre, en pourcentage (20 jours et 60 jours).", read: "Une valeur de 1,5 % signifie qu'une séance ordinaire varie d'environ 1,5 % ; une valeur à 20 jours bien au-dessus de celle à 60 jours indique une agitation récente." },
  levels: { title: "Plus-haut / plus-bas", what: "Extrêmes du cours sur 3 mois et sur 52 semaines.", read: "Proche du plus-haut : zone de résistance possible ; proche du plus-bas : zone de support possible." },
};

/** Nom d'une ligne de l'onglet « Analyse technique » -> entrée du glossaire. */
export function glossaryKeyForRow(name) {
  if (name.startsWith("Moyenne mobile 200")) return "sma200";
  if (name.startsWith("Moyenne mobile 50")) return "sma50";
  if (name.startsWith("Moyenne mobile")) return "sma20";
  if (name.startsWith("MM 20 vs")) return "sma50";
  if (name.startsWith("RSI")) return "rsi";
  if (name.startsWith("MACD")) return "macd";
  if (name.startsWith("Variation sur 20")) return "roc";
  if (name.startsWith("Bandes de Bollinger")) return "bb";
  if (name.startsWith("Largeur")) return "bbwidth";
  if (name.startsWith("Écart-type")) return "vol";
  if (name.startsWith("Volume")) return "volume";
  if (name.startsWith("Plus-haut")) return "levels";
  return null;
}
