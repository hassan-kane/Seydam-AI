// Seydam AI — Aide à la prononciation (seydam/kits/prononciation.py) : lire une phrase, voir les sons à revoir, comparer à l'oreille. Aucune note.
(() => {
  const X = { lang: 'en', phrase: '', phrases: [], i: 0, info: null, r: null, wav: null, etat: '', lent: false, mic: null, chunks: [], cours: null, n: null };
  const DEPART = {
    en: ['I think this is the third thing.', 'We live in a big house.', 'The weather is very nice today.', 'She sells red shoes.'], fr: ['La rue est très calme.', 'Je voudrais un bon pain.', 'Il pleut un peu ce soir.', 'Le chat rouge dort.'],
    es: ['El perro corre muy rápido.', 'Mi hijo come jamón.', 'La niña quiere un zumo.'], de: ['Ich möchte zwei Bücher.', 'Das Wetter ist heute schön.', 'Wir gehen nach Hause.'],
    it: ['La famiglia mangia gli gnocchi.', 'Ciao, come stai oggi?', 'Il gelato è buono.'], pt: ['O meu filho gosta de vinho.', 'Hoje faz muito calor.', 'A chuva já parou.'] };
  // comment former un son : une phrase simple, seulement quand elle aide
  const GESTES = [
    [/^[θð]$/, nt('Mets le bout de la langue entre les dents et souffle.')], [/^h$/, nt('Souffle de l\'air, sans voix, juste avant la voyelle.')], [/^ɹ$/, nt('Recule la langue sans toucher le palais, lèvres un peu arrondies.')],
    [/^r$/, nt('Fais vibrer le bout de la langue derrière les dents du haut.')], [/^ɾ$/, nt('Un seul petit coup de langue derrière les dents du haut.')], [/^ʁ$/, nt('Le son vient de la gorge, la pointe de la langue reste en bas.')],
    [/^[yʏ]ː?$/, nt('Place ta langue comme pour « i », puis arrondis les lèvres.')], [/^[øœ]ː?$/, nt('Place ta langue comme pour « é », puis arrondis les lèvres.')], [/^(ɛ̃|ɑ̃|ɔ̃|œ̃)$/, nt('Laisse l\'air passer aussi par le nez, sans prononcer de « n » à la fin.')],
    [/^[xç]$/, nt('Rapproche la langue du palais et laisse l\'air frotter.')], [/^ŋ$/, nt('Ferme avec le fond de la langue : l\'air passe par le nez, sans « g » à la fin.')], [/^[ɪʊ]$/, nt('Son court et relâché : ne tends pas les lèvres.')],
    [/^ɲ$/, nt('Colle le milieu de la langue au palais, l\'air passe par le nez.')], [/^ʎ$/, nt('Colle le milieu de la langue au palais, l\'air passe sur les côtés.')], [/^[vzʒbdɡ]$/, nt('Fais vibrer la voix : pose la main sur ta gorge, tu dois la sentir.')], [/ː$/, nt('Tiens ce son un peu plus longtemps.')]];
  const geste = (p) => (p.entendu === '' ? tr('Ce son ne s\'entend pas : prononce-le jusqu\'au bout.') + ' ' : '') + (GESTES.find(([re]) => re.test(p.attendu)) ? tr(GESTES.find(([re]) => re.test(p.attendu))[1]) : '');
  const son = (s, ex) => `<b dir="ltr" class="pr-son">/${esc(s)}/</b>${ex ? ` <span dir="ltr">(${esc(ex)})</span>` : ''}`;
  const boite = () => $('#prDialog');

  async function ouvrir({ lang, phrase, cours, n } = {}) {
    let d = boite();
    if (!d) { d = document.createElement('dialog'); d.id = 'prDialog'; d.className = 'pr-dialog'; document.body.append(d); d.addEventListener('click', clic); d.addEventListener('close', () => { micro(false); Player.stop(); X.wav = null; }); }
    Object.assign(X, { lang: lang || (DEPART[VPREF.learnLang] ? VPREF.learnLang : 'en'), cours: cours || null, n: n || null, phrases: [], i: 0, r: null, wav: null, etat: '', info: null });
    X.voulue = phrase || ''; if (!d.open) d.showModal(); await charger();
  }
  async function charger() {
    dessiner();
    const q = new URLSearchParams({ lang: X.lang, ...(X.cours ? { cours_id: X.cours, n: X.n } : {}) });
    try { X.info = await api('/api/voice/prononciation?' + q); } catch (e) { X.info = null; boite().innerHTML = tete() + `<p>${esc(e.message)}</p>`; return; }
    X.phrases = [...new Set([X.voulue, ...X.info.phrases, ...(X.cours && X.info.phrases.length > 2 ? [] : DEPART[X.lang] || [])].filter(Boolean))]; X.i = 0; X.phrase = X.phrases[0] || ''; X.r = null; dessiner();
  }
  const tete = () => `<header><span class="ex-ic">${icon('mic')}</span><h2>${tr('Prononciation')}</h2><button type="button" class="icon-btn" data-p="fermer" aria-label="${tr('Fermer')}">${icon('x')}</button></header>`;
  function dessiner() {
    const d = boite(), I = X.info; if (!d) return;
    if (!I) { d.innerHTML = tete() + `<p class="sub"><span class="spin"></span> ${tr('Chargement…')}</p>`; return; }
    if (!I.pret) {
      const j = jobFor('prononciation');
      d.innerHTML = tete() + `<p>${tr('Seydam a besoin d\'un modèle qui reconnaît les sons. Il se télécharge une fois, puis tout se passe sur ta machine.')}</p>${j ? jobBar(j) : `<footer><button type="button" class="btn primary big" data-p="installer">${tr('Installer')} · ${I18N.size(I.mo * 1e6)}</button></footer>`}`;
      if (j) { clearTimeout(X.suivi); X.suivi = setTimeout(async () => { if (!d.open) return; if (!jobFor('prononciation')) await charger(); else dessiner(); }, 1200); }
      return;
    }
    const r = X.r, rec = X.etat === 'rec';
    d.innerHTML = tete() + `<div class="pr-haut"><select data-p-lang aria-label="${tr('Langue à pratiquer')}">${Object.keys(DEPART).map((l) => `<option value="${l}" ${l === X.lang ? 'selected' : ''}>${VOICE_LANGS[l]}</option>`).join('')}</select>
        <span class="fine">${X.phrases.length ? `${X.i + 1}/${X.phrases.length}` : ''}</span><button type="button" class="btn sm" data-p="suivante">${tr('Autre phrase')}</button></div>
      <div class="pr-phrase" dir="ltr" lang="${X.lang}">${r?.etat === 'ok' ? r.mots.map((m) => `<span class="${m.doute ? 'doute' : ''}">${esc(m.mot)}</span>`).join(' ') : esc(X.phrase)}</div>
      <details class="pr-mienne"><summary>${tr('Écrire ma phrase')}</summary><form><input type="text" maxlength="200" dir="ltr" lang="${X.lang}" data-sans-voix aria-label="${tr('Ma phrase')}"><button class="btn sm">${tr('Utiliser')}</button></form></details>
      <div class="pr-actions"><button type="button" class="btn" data-p="modele" ${rec ? 'disabled' : ''}>${icon('volume')} ${tr('Écouter le modèle')}</button>
        <button type="button" class="btn primary big ${rec ? 'rec' : ''}" data-p="micro" ${X.etat === 'calcul' ? 'disabled' : ''}>${icon('mic')} ${rec ? tr('J\'ai fini') : X.etat === 'calcul' ? tr('Seydam écoute…') : r ? tr('Recommencer') : tr('Lire la phrase')}</button>
        ${X.wav ? `<button type="button" class="btn" data-p="moi">${icon('volume')} ${tr('M\'écouter')}</button>` : ''}</div>
      <label class="im-coche"><input type="checkbox" data-p-lent ${X.lent ? 'checked' : ''}> <span>${tr('Modèle plus lent')}</span></label>
      <div role="status" class="pr-res">${r ? resultat(r) : ''}</div>
      <p class="fine">${tr('L\'enregistrement est analysé sur ta machine et n\'est pas gardé.')} ${X.lang === 'en' ? '' : tr('Hors anglais, l\'analyse n\'a pas été vérifiée avec de vrais apprenants : fie-toi surtout à ton oreille.')}</p>`;
    $('form', d).onsubmit = (e) => { e.preventDefault(); const v = $('input', e.target).value.trim(); if (v) { X.phrases.splice(X.i, 0, v); X.phrase = v; X.r = X.wav = null; dessiner(); } };
    $('[data-p-lang]', d).onchange = (e) => { X.lang = e.target.value; X.cours = null; X.voulue = ''; X.wav = null; charger(); };
    $('[data-p-lent]', d).onchange = (e) => { X.lent = e.target.checked; };
  }
  function resultat(r) {
    if (r.erreur) return `<p class="ex-alerte">${esc(r.erreur)}</p>`;
    if (r.etat === 'silence') return `<p class="ex-alerte">${tr('Je n\'ai rien entendu. Vérifie ton micro et rapproche-toi.')}</p>`;
    if (r.etat === 'autre') return `<p class="ex-alerte">${tr('Je n\'ai pas reconnu cette phrase. Écoute le modèle, puis lis-la lentement.')}</p>`;
    if (!r.pistes.length) return `<p class="pr-bien">${icon('check')} ${tr('Rien à signaler : cette phrase se comprend bien.')}</p>`;
    return `<h3>${tr('À vérifier à l\'oreille')}</h3><ul>${r.pistes.map((p) => `<li><b dir="ltr">${esc(p.mot)}</b><p>${p.entendu ? tr('On attend {a}, j\'ai plutôt entendu {b}.', { a: son(p.attendu, p.exemple), b: son(p.entendu, p.exempleEntendu) }) : tr('On attend {a}.', { a: son(p.attendu, p.exemple) })} ${geste(p)}</p><button type="button" class="btn sm" data-p="mot" data-m="${esc(p.mot)}">${icon('volume')} ${tr('Écouter le mot')}</button></li>`).join('')}</ul>
      <p class="fine">${tr('Ce sont des pistes, pas une note : je peux me tromper. Avoir un accent n\'est pas une faute.')}</p>`;
  }
  async function dire(t) { Player.stop(); Player.audio(); const v = VPREF.speed; VPREF.speed = X.lent ? 0.7 : 0.95; try { Player.enqueue(t, X.lang); } finally { VPREF.speed = v; } }
  async function micro(on) {
    if (!on) { const m = X.mic; X.mic = null; clearTimeout(X.fin); if (m) { m.proc.onaudioprocess = null; m.proc.disconnect(); m.stream.getTracks().forEach((t) => t.stop()); m.rate = m.ac.sampleRate; m.ac.close(); } if (X.etat === 'rec') X.etat = ''; return m; }
    if (DICT.on) dictClose(); Player.stop();
    const stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: true } });   // sans filtre : il abîme les s, f, th
    if (!boite().open) return stream.getTracks().forEach((t) => t.stop());
    const ac = new AudioContext(); X.chunks = [];
    X.mic = { stream, ac, proc: micGraph(ac, ac.createMediaStreamSource(stream), (brut) => X.chunks.push(new Float32Array(brut))) };
    X.etat = 'rec'; X.fin = setTimeout(terminer, 19000); dessiner();
  }
  async function terminer() {
    const m = await micro(false); if (!m) return;
    const wav = encodeWav(X.chunks, m.rate); X.chunks = [];
    if (!wav) { X.r = { etat: 'silence' }; return dessiner(); }
    await analyser(wav);
  }
  async function analyser(wav) {
    X.wav = wav; X.etat = 'calcul'; X.r = null; dessiner(); const dite = X.phrase;
    try {
      const q = await fetch('/api/voice/prononciation?lang=' + X.lang, { method: 'POST', headers: { 'Content-Type': 'audio/wav', 'X-Phrase': encodeURIComponent(dite) }, body: wav }), j = await q.json();
      X.r = q.ok ? j : { erreur: I18N.err(j.code, j.vars, j.detail) || j.detail };
    } catch (e) { X.r = { erreur: e.message }; }
    X.etat = ''; if (dite !== X.phrase) X.r = null; if (boite()?.open) dessiner();
  }
  async function clic(e) {
    const b = e.target.closest('[data-p]'); if (!b) return; const a = b.dataset.p;
    if (a === 'fermer') return boite().close();
    if (a === 'installer') { b.disabled = true; try { await api('/api/voice/prononciation/installer', { json: {} }); await refreshStatus(); setTimeout(dessiner, 700); } catch (x) { b.disabled = false; toast(x.message, { error: true }); } return; }
    if (a === 'suivante') { await micro(false); X.i = (X.i + 1) % Math.max(1, X.phrases.length); X.phrase = X.phrases[X.i] || ''; X.r = X.wav = null; return dessiner(); }
    if (a === 'modele') return dire(X.phrase);
    if (a === 'mot') return dire(b.dataset.m);
    if (a === 'moi') { Player.stop(); const u = URL.createObjectURL(new Blob([X.wav], { type: 'audio/wav' })), s = new Audio(u); s.onended = () => URL.revokeObjectURL(u); return s.play(); }
    if (a === 'micro') { if (X.etat === 'rec') return terminer(); try { await micro(true); } catch (x) { toast(tr('Micro inaccessible : {error}', { error: x.message }), { error: true }); } }
  }
  window.Prononciation = { ouvrir, analyser, X };
})();
