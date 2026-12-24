/* Seydam AI — logique pure de la voix (sans DOM ni micro), partagée par la dictée et le mode conversation.
   Chargé avant voice.js dans le navigateur ; testé tel quel sous Node (tests/test_voice.py). */
(function (root) {
  'use strict';

  // Fins de phrase qui annoncent une suite : conjonctions, prépositions, articles et hésitations (« euh »).
  // Après l'un de ces mots, Seydam attend plus longtemps avant de répondre : l'utilisateur réfléchit.
  const TAIL_WORDS = {
    fr: "et ou mais donc car or ni puis alors parce que qui dont où quand si comme avec pour sans dans sur sous chez vers de du des le la les un une au aux mon ma mes ton ta ses son notre votre leur cette ce ces est euh heu hum bah ben enfin genre bref voilà quoi c'est j'ai je tu il elle on nous vous ils elles",
    en: 'and or but so because then that which who when if as with for without in on at to of from the a an my your his her our their this these is are was um uh er erm hmm like well i you he she we they',
    de: 'und oder aber denn weil dass wenn als mit für ohne in auf an zu von der die das ein eine mein dein ist äh ähm hm also ich du er sie wir',
    es: 'y o pero porque que cuando si como con para sin en de del el la los las un una mi tu es eh este pues bueno yo',
    it: 'e o ma perché che quando se come con per senza in su di del il lo la gli le un una mio tuo è ehm cioè io',
    pt: 'e ou mas porque que quando se como com para sem em de do da o a os as um uma meu teu é hum tipo eu',
  };
  const TAIL = new Set(Object.values(TAIL_WORDS).join(' ').split(' '));
  // Par langue : « e » (italien, portugais) ou « a » ne doivent pas allonger l'attente d'une phrase française
  const TAIL_BY = Object.fromEntries(Object.entries(TAIL_WORDS).map(([k, v]) => [k, new Set(v.split(' '))]));
  // Mots courts qui terminent souvent une vraie phrase : jamais « inachevés » (« merci », « c'est tout »)
  const DONE = new Set(['oui', 'non', 'merci', 'ok', 'yes', 'no', 'thanks', 'ja', 'nein', 'danke', 'sí', 'gracias', 'grazie', 'obrigado', 'tout', 'quoi']);

  /** Le texte semble-t-il coupé en plein milieu (« … et », « euh », virgule finale, points de suspension) ?
      lang : langue parlée (mots de liaison de cette langue seulement) ; inconnue : toutes les langues. */
  function seemsUnfinished(text, lang) {
    const t = String(text || '').trim();
    if (!t) return false;
    if (/(,|;|:|-|–|…|\.\.\.)$/.test(t)) return true;
    // « est-il », « peut-être » : un seul mot (le pronom final n'annonce pas de suite)
    const words = (t.toLowerCase().match(/[\p{L}'][\p{L}'-]*/gu) || []).map((w) => w.replace(/-+$/, ''));
    const last = words.at(-1);
    if (!last || words.length < 2 && !/^(euh|heu|hum|um|uh|er|erm|äh|ähm|ehm|eh)$/.test(last)) return false;
    if (DONE.has(last) && words.length > 1) return false;
    // Une phrase qui finit par « ? » ou « ! » est conclue, même si le dernier mot est un article (« c'est quoi ? »)
    if (/[?!]$/.test(t)) return false;
    return (TAIL_BY[lang] || TAIL).has(last);
  }

  // Durées de silence qui terminent un tour (secondes) : courte après une phrase brève, plus patiente après une longue,
  // et nettement plus longue quand la phrase semble inachevée.
  const END = { min: 0.9, max: 1.8, unfinished: 4, short: 1.2, long: 6 };
  // Temps de réflexion laissé à la personne (réglage) : multiplie ces durées
  const PATIENCE = { court: 0.6, normal: 1, long: 2 };

  /** Silence (s) à attendre avant de considérer que l'utilisateur a fini de parler. speech : durée de voix (s). */
  function endSilence(speech, text, cfg, lang, patience) {
    const c = Object.assign({}, END, cfg || {});
    const s = speech <= c.short ? c.min : speech >= c.long ? c.max : c.min + (c.max - c.min) * (speech - c.short) / (c.long - c.short);
    return (seemsUnfinished(text, lang) ? Math.max(s, c.unfinished) : s) * (PATIENCE[patience] || 1);
  }

  /** Fin de dictée : le réglage (6 s par défaut, le temps de chercher ses mots), allongé de moitié si la phrase semble inachevée. */
  function dictEndSilence(setting, text, lang) {
    const s = Math.min(20, Math.max(1, +setting || 6));
    return seemsUnfinished(text, lang) ? Math.min(20, s * 1.5) : s;
  }

  /** Texte de la zone de saisie pendant la dictée : ce qui était déjà écrit + texte définitif + aperçu provisoire. */
  function joinDictation(base, text, interim) {
    const said = [text, interim].map((x) => String(x || '').trim()).filter(Boolean).join(' ');
    const b = String(base || '');
    if (!said) return b;
    return b && !/\s$/.test(b) ? b + ' ' + said : b + said;
  }

  /** Contexte donné à whisper : la fin des derniers échanges (vocabulaire, noms propres), au plus `max` caractères. */
  function asrContext(items, max) {
    const m = max || 600;
    const t = (items || []).map((x) => String((x && x.text) || x || '').replace(/\s+/g, ' ').trim()).filter(Boolean).join(' ');
    if (t.length <= m) return t;
    const cut = t.slice(-m), sp = cut.indexOf(' ');
    return sp > 0 && sp < 40 ? cut.slice(sp + 1) : cut;
  }

  /** Langues parlées par défaut : celle de l'interface, l'anglais, puis celles du navigateur (au plus 4). */
  function defaultSpoken(ui, navLangs, known) {
    const out = [];
    for (const l of [ui, 'en', ...(navLangs || []).map((x) => String(x || '').slice(0, 2).toLowerCase())]) {
      if (l && !out.includes(l) && (!known || known[l])) out.push(l);
    }
    return out.slice(0, 4);
  }

  /** Médiane d'une liste de nombres (latences) ; null si vide. */
  function median(xs) {
    const v = (xs || []).filter((x) => typeof x === 'number' && isFinite(x)).sort((a, b) => a - b);
    if (!v.length) return null;
    const k = v.length >> 1;
    return v.length % 2 ? v[k] : (v[k - 1] + v[k]) / 2;
  }

  // Réponse dite à une question de confirmation : true, false, ou null si ce n'est pas clairement l'un des deux.
  // « Oui mais demain » ou « oui, non attends » ne valident rien.
  const OUI = "oui ouais ok okay d'accord vas-y confirme yes yeah yep sure sí vale claro adelante ja klar sì si certo sim evet tak да 是 はい نعم أجل موافق".split(' ');
  const NON = "non annule laisse arrête no nope cancel stop cancela nein abbrechen annulla não nee hayır nie нет 不 いいえ لا إلغاء".split(' ');
  const RESERVE = /(^|\s)(mais|sauf|plutôt|attends|but|except|wait|instead|pero|aber|però|mas|لكن)(\s|$)/;
  function ouiNon(phrase) {
    const p = String(phrase || '').toLowerCase().replace(/’/g, "'").replace(/[.,!?…;:«»"¡¿。、，！？]/g, ' ').trim().replace(/\s+/g, ' ');
    const mots = p.split(' ');
    if (!p) return null;
    if (mots.some((m) => NON.includes(m))) return mots.length <= 6 ? false : null;
    return OUI.includes(mots[0]) && mots.length <= 5 && !RESERVE.test(p) ? true : null;
  }

  const api = { seemsUnfinished, endSilence, dictEndSilence, joinDictation, ouiNon, asrContext, defaultSpoken, median, END };
  root.VoiceLogic = api;
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
})(typeof globalThis !== 'undefined' ? globalThis : this);
