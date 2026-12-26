/* Seydam AI — voix : dictée (whisper.cpp local), lecture (voix neuronales locales Piper, repli : voix du système),
   mode conversation mains libres et mode « Apprendre une langue ».

   Chaîne d'un tour : micro → détecteur de parole (énergie adaptative sur la bande de la voix) → fin de parole →
   /api/voice/turn (Silero VAD + whisper, langue détectée) → /api/chat (réponse orale courte dans la langue du tour) →
   découpage en phrases au fil du flux → /api/voice/speak (une phrase = un WAV, voix de la langue de la phrase) → Web Audio.
   Pendant la réponse, le micro reste ouvert : si l'utilisateur parle, la lecture s'arrête et Seydam écoute (interruption).
   Accroches utilisées par app.js : VM, vmFeed, vmState, speak, startVoiceMode, stopVoiceMode, encodeWav, Voice.* */

const VOICE_LANGS = { fr: 'Français', en: 'English', es: 'Español', de: 'Deutsch', it: 'Italiano', pt: 'Português', ar: 'العربية' };
const LEARN_LANGS = ['en', 'es', 'de', 'it', 'pt', 'fr', 'ar'];
const LEVELS = ['A0', 'A1', 'A2', 'B1', 'B2', 'C1', 'C2'];
// langMode : 'auto' (par défaut : Seydam reconnaît à chaque tour la langue parlée, parmi « spoken ») ou 'fixed' (langue forcée : lang)
// spoken : langues que l'utilisateur parle (défaut : interface, anglais, langues du navigateur)
// dictPause : silence (s) qui termine la dictée ; patience : temps de réflexion laissé en conversation (court, normal, long) ; dictSend : envoyer le message à la fin ; debug : afficher les latences
const VPREF = Object.assign({ langMode: 'auto', lang: '', spoken: null, speed: 1, barge: true, sounds: true, learnLang: 'en', level: 'A2', dictPause: 6, patience: 'normal', dictSend: false, debug: false },
  (() => { try { return JSON.parse(localStorage.getItem('seydam.voice') || '{}'); } catch { return {}; } })());
// Anciens réglages : la langue choisie à la main devait l'être à chaque changement ; tout le monde passe en automatique
if (VPREF.langMode !== 'fixed') { VPREF.langMode = 'auto'; if (VPREF.lang === 'auto') VPREF.lang = ''; }
const vmFixed = () => VPREF.langMode === 'fixed' && !!VOICE_LANGS[VPREF.lang];
const saveVPref = () => localStorage.setItem('seydam.voice', JSON.stringify(VPREF));
/** Langue verrouillée de départ : la langue cible en apprentissage, sinon la langue forcée, sinon celle de l'interface
    (en automatique, le premier tour la corrige dès que la détection est confiante) */
const vmBaseLang = () => (VM.learn ? VM.learn.lang : vmFixed() ? VPREF.lang : I18N.lang);
/** Langues parlées par défaut : interface, anglais et langues du navigateur (un francophone avec l'interface en anglais est compris) */
const defaultSpoken = () => VoiceLogic.defaultSpoken(I18N.lang, navigator.languages, VOICE_LANGS);
/** Langues reconnues : en automatique, celles de l'interface, du navigateur, l'anglais ET les langues cochées (jamais une
    seule : un réglage ancien où seul le français était coché forçait le français et traduisait l'anglais) ;
    en apprentissage, maternelle + cible ; langue forcée : elle seule (aucune détection) */
const spokenLangs = () => [...new Set([I18N.lang, ...defaultSpoken(), ...(VPREF.spoken || [])])].filter((l) => VOICE_LANGS[l]);
const vmAllowed = () => (VM.learn ? [...new Set([VM.learn.native, VM.learn.lang])] : vmFixed() ? [VPREF.lang] : spokenLangs());
const LANG_NAME = { fr: nt('français'), en: nt('anglais'), es: nt('espagnol'), de: nt('allemand'), it: nt('italien'), pt: nt('portugais'), ar: nt('arabe') };
const sec = (ms) => (ms == null ? '—' : I18N.number(Math.round(ms / 100) / 10) + ' s');

// ── Langue d'une phrase (mots courants + lettres propres) : choisit la voix qui a le bon accent ──
const LANG_WORDS = {
  fr: "le la les des est et une un que qui pour pas vous je tu du au avec ce cette dans sur mais très tout être fait comme ont sont nous il elle c'est j'ai bonjour salut merci oui non comment aujourd'hui pourquoi",
  en: "the and is are you to of in that it for what with this have be your do did we can was how about would like my me there they will i'm it's hello hi thanks yes today why",
  es: 'el los las es y una que por para con como pero muy usted yo está qué hay tiene también del soy estoy hola gracias hoy sí bien cómo',
  de: 'der die das und ist nicht ich du ein eine mit zu auf für sie wir auch sehr haben bin bist hallo danke heute ja gut wie',
  it: 'il gli è una che per non con sono questo della anche come più molto io sei ciao grazie oggi bene buongiorno',
  pt: 'o os as é e um uma que não com para você eu está muito também isso tem são obrigado olá obrigada hoje tudo',
};
const LANG_SETS = Object.fromEntries(Object.entries(LANG_WORDS).map(([k, v]) => [k, new Set(v.split(' '))]));
function detectLang(t) {
  const ar = (t.match(/[\u0620-\u06d3]/g) || []).length;
  if (ar >= 2 && ar > (t.match(/\p{L}/gu) || []).length * 0.4) return 'ar';
  const words = t.toLowerCase().match(/\p{L}+(?:'\p{L}+)?/gu) || [];
  if (words.length < 2) return null;
  const sc = Object.fromEntries(Object.keys(LANG_SETS).map((k) => [k, 0]));
  for (const w of words) for (const k in LANG_SETS) if (LANG_SETS[k].has(w)) sc[k]++;
  if (/[éèêàçùœ]/i.test(t)) sc.fr += 1.5;
  if (/[ñ¿¡]/i.test(t)) sc.es += 2;
  if (/[äöüß]/i.test(t)) sc.de += 2;
  if (/[ãõ]|ção\b/i.test(t)) sc.pt += 2;
  const [a, b] = Object.entries(sc).sort((x, y) => y[1] - x[1]);
  return a[1] >= 1.5 && a[1] >= b[1] * 1.4 ? a[0] : null;
}
// Découpe un texte qui arrive en flux : phrases complètes + reste (même règle que tts.split_sentences côté serveur).
const ABBR = /\b(M|Mme|Mlle|Dr|Pr|St|Mr|Mrs|Ms|etc|ex|cf|p|vs|Sr|Sra)\.$/i;
function splitSentences(text, first = false) {
  const out = []; let start = 0, m;
  const re = /([.!?…;:]+)(?=\s)|\n+/g;
  while ((m = re.exec(text))) {
    const piece = text.slice(start, re.lastIndex);
    if (m[1] === '.' && ABBR.test(piece.trimEnd())) continue;
    if (piece.replace(/[\W_]+/gu, '').length >= 2) { out.push(piece.trim()); start = re.lastIndex; }
    else if (!/\p{L}|\p{N}/u.test(piece)) start = re.lastIndex;
  }
  // première phrase longue sans point : on coupe à la dernière virgule pour parler plus tôt
  if (first && !out.length) {
    const rest = text.slice(start), c = rest.lastIndexOf(', ');
    if (rest.length > 60 && c > 20) { out.push(rest.slice(0, c + 1).trim()); start += c + 1; }
  }
  return { sentences: out, rest: text.slice(start) };
}
const speechText = (s) => plain(s).replace(/<\/?[a-z][^>]*>?/gi, ' ').replace(/\s+/g, ' ').trim();

// ── Voix du système (repli quand aucune voix neuronale ne convient) ──
const missingVoice = new Set();
function localVoices() { return speechSynthesis.getVoices().filter((v) => v.localService); }
function pickVoice(lang) {
  const vs = localVoices(), mine = vs.find((v) => v.name === S.gen.ttsVoice);
  if (!lang) return mine || vs.find((v) => v.lang.toLowerCase().startsWith(I18N.lang)) || vs[0] || null;
  const of = (v) => v.lang.toLowerCase().startsWith(lang);
  if (mine && of(mine)) return mine;
  const v = vs.find((x) => of(x) && /natural|neural/i.test(x.name)) || vs.find(of);
  if (v) return v;
  if (!missingVoice.has(lang) && LANG_NAME[lang]) {
    missingVoice.add(lang);
    toast(tr('Aucune voix {lang} installée : installe-la dans Réglages → Voix (voix neuronales).', { lang: tr(LANG_NAME[lang]) }), { ms: 7000 });
  }
  return mine || vs[0] || null;
}
function utter(text, lang) {
  const u = new SpeechSynthesisUtterance(text);
  u.voice = pickVoice(lang);
  u.lang = u.voice?.lang || lang || I18N.lang;
  u.rate = VPREF.speed;
  return u;
}

// ── Lecteur : file de phrases, synthèse en avance d'une phrase, lecture Web Audio ──
const Player = {
  ctx: null, gain: null, queue: [], busy: false, cur: null, gen: 0, onstart: null, hold: false,
  audio() {
    if (!this.ctx) { this.ctx = new AudioContext(); this.gain = this.ctx.createGain(); this.gain.connect(this.ctx.destination); }
    if (this.ctx.state === 'suspended') this.ctx.resume(); return this.ctx;
  },
  /** baisse la voix dès que l'utilisateur commence à parler (avant même de décider qu'il interrompt) */
  duck(on) { if (this.gain) this.gain.gain.setTargetAtTime(on ? 0.15 : 1, this.ctx.currentTime, 0.015); },
  hasNeural(lang) { const l = S.status?.voice?.tts || []; return l.length && (!lang || l.includes(lang)); },
  enqueue(text, lang) {
    const item = { text, lang, gen: this.gen, ctrl: new AbortController() };
    item.ready = this.load(item);
    this.queue.push(item); this.pump();
  },
  async load(item) {
    if (this.hasNeural(item.lang)) {
      try {
        const r = await fetch('/api/voice/speak', { method: 'POST', headers: { 'Content-Type': 'application/json' }, signal: item.ctrl.signal,
          body: JSON.stringify({ text: item.text, lang: item.lang, speed: VPREF.speed }) });
        if (r.status === 404 && item.lang === 'ar' && !missingVoice.has('gpu')) { missingVoice.add('gpu'); r.json().then((j) => toast(I18N.err(j.code, j.vars, j.detail) || j.detail, { ms: 8000 })).catch(() => {}); }
        if (r.ok) { missingVoice.delete('gpu'); item.synthMs = +r.headers.get('X-Synth-Ms'); item.voice = r.headers.get('X-Voice'); return { buf: await this.audio().decodeAudioData(await r.arrayBuffer()) }; }
      } catch (e) { if (e.name === 'AbortError') return null; }
    }
    return { system: true };
  },
  async pump() {
    if (this.busy) return;
    this.busy = true;
    while (this.queue.length) {
      const item = this.queue[0], res = await item.ready;
      if (this.queue[0] !== item) continue;       // file vidée pendant le chargement
      while (this.hold && item.gen === this.gen) await new Promise((r) => setTimeout(r, 15));   // réponse anticipée : attend la confirmation
      if (this.queue[0] !== item) continue;
      this.queue.shift();
      if (!res || item.gen !== this.gen) continue;
      this.onstart?.(item);
      await (res.buf ? this.playBuf(res.buf) : this.playSystem(item.text, item.lang));
    }
    this.busy = false;
  },
  playBuf(buf) {
    return new Promise((done) => {
      const s = this.audio().createBufferSource(); s.buffer = buf; s.connect(this.gain);
      // garde-fou : vu dans le navigateur intégré, un « onended » qui ne vient jamais bloquait la conversation (Seydam
      // restait « en train de parler », sans plus écouter)
      let t = 0; const end = () => { clearTimeout(t); s.onended = null; if (this.cur === cur) this.cur = null; done(); };
      const cur = { stop: () => { try { s.stop(); } catch {} end(); } };
      s.onended = end; this.cur = cur; s.start(); t = setTimeout(end, (buf.duration + 1.5) * 1000);
    });
  },
  playSystem(text, lang) {
    return new Promise((done) => {
      let t = 0; const u = utter(text, lang), end = () => { clearTimeout(t); u.onend = u.onerror = null; this.cur = null; done(); };
      u.onend = u.onerror = end; this.cur = { stop: () => { speechSynthesis.cancel(); end(); } }; speechSynthesis.speak(u);
      t = setTimeout(end, (4 + text.length * 0.12 / (u.rate || 1)) * 1000);   // voix du système muette : on n'attend pas sans fin
    });
  },
  stop() { this.gen++; this.hold = false; this.queue.forEach((i) => i.ctrl.abort()); this.queue = []; this.cur?.stop(); this.duck(false); },
};

// Lecture à voix haute d'une réponse (bouton haut-parleur, lecture automatique)
function speak(text, btn) {
  if (Player.busy) { Player.stop(); return; }
  const say = speechText(text); if (!say) return;
  const { sentences, rest } = splitSentences(say + ' ');
  const all = [...sentences, rest.trim()].filter(Boolean), whole = detectLang(say);
  for (const s of all) Player.enqueue(s, detectLang(s) || whole || I18N.lang);
  if (btn) { btn.classList.add('on'); const iv = setInterval(() => { if (!Player.busy) { btn.classList.remove('on'); clearInterval(iv); } }, 200); }
}

// ── Dictée en direct (bouton micro) ──────────────────────────────────────────
// Même chaîne que le mode conversation : détecteur de parole → morceaux transcrits PENDANT que l'utilisateur parle (aperçu
// provisoire, puis texte définitif à chaque pause) → fin automatique après un silence (1,2 s, réglable) → transcription finale
// de toute la phrase. Un clic sur le micro termine tout de suite. Option : envoyer le message à la fin de la dictée.
const DICT = { on: false, finishing: false, ac: null, stream: null, proc: null, src: null, feed: false, pre: [], floor: 0.004, onset: 0,
  speech: 0, silence: 0, idle: 0, U: null, base: '', beat: 0, lat: null, lats: [] };
const DICT_MAX = 300;        // secondes de parole au plus dans une dictée
const DICT_FINAL_MAX = 25;   // au-delà, pas de transcription finale d'un bloc (whisper travaille par fenêtres de 30 s)
$('#micBtn').onclick = () => {
  if (DICT.on) return dictFinish('click');
  if (!S.status?.voice?.installed && !(dictLang() === 'bm' && S.status?.voice?.bambara)) { toast(tr("Installe d'abord la dictée : Réglages → Voix.")); openSettings('voice'); return; }
  if (VM.on) return;
  dictStart();
};
/** Langue de départ de la dictée : la dernière reconnue, sinon celle des réglages (Réglages → Voix), sinon celle de l'interface */
// Bambara : dictée seulement. L'assistant vocal, qui attend des ordres, garde la langue de l'interface.
const dictLang = () => { const l = DICT.lastLang || S.status?.voice?.lang || I18N.lang; return l === 'bm' && DICT.opt?.cible === 'assistant' ? I18N.lang : l; };
// opt : écoute pour une autre zone que la saisie (assistant vocal) : {cible, voir(texte provisoire), pause, attente, fin(texte)}
const dictChamp = () => (DICT.opt ? DICT.opt.champ : $('#input'));
async function dictStart(src = null, opt = null) {
  if (DICT.on) { opt?.fin(''); return; }
  if (opt) opt.champ = { value: '', placeholder: '' };
  DICT.opt = opt; DICT.cible = opt?.cible || null;
  const t = dictChamp();
  Object.assign(DICT, { on: true, finishing: false, U: null, pre: [], onset: 0, speech: 0, silence: 0, idle: 0, lat: null, feed: !!src,
    base: t.value, ph: t.placeholder });
  t.readOnly = true;
  dictUi('listening');
  dictBeat();
  try {
    if (!src) {
      DICT.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (!DICT.on) { DICT.stream.getTracks().forEach((x) => x.stop()); return; }
      DICT.ac = new AudioContext(); src = DICT.ac.createMediaStreamSource(DICT.stream);
    } else DICT.ac = src.context;
    DICT.src = src;
    DICT.proc = micGraph(DICT.ac, src, dictAudio);
  } catch (e) { toast(tr('Micro inaccessible : {error}', { error: e.message }), { error: true }); dictClose(); }
}
// Signe de vie : garde le whisper rapide chargé pendant la dictée (et une minute après, pour la suivante)
async function dictBeat() {
  if (!DICT.on) return;
  api('/api/voice/session', { json: { open: true, dictation: true } }).catch(() => {});
  clearTimeout(DICT.beat); DICT.beat = setTimeout(dictBeat, 20000);
}
function dictUi(state) {
  if (DICT.opt) return;
  const b = $('#micBtn'), st = $('#dictState'), box = $('#input').closest('.box');
  b.classList.toggle('rec', state !== 'off');
  b.title = state === 'off' ? tr('Dicter (le texte s\'écrit pendant que tu parles)') : tr('Terminer la dictée');
  box?.classList.toggle('dictating', state !== 'off');
  if (!st) return;
  if (state === 'off') window.Shortcuts?.rappeler();
  st.hidden = state === 'off';
  st.textContent = state === 'transcribing' ? tr('Finalisation du texte…')
    : state === 'hearing' ? tr('Je t\'écoute… le texte s\'écrit pendant que tu parles')
    : state === 'off' ? '' : tr('Parle : arrêt automatique après une pause, ou clique sur le micro');
}
function dictStopMic() {
  try { DICT.proc && (DICT.proc.onaudioprocess = null); DICT.src?.disconnect(); DICT.proc?.disconnect(); } catch {}
  DICT.stream?.getTracks().forEach((x) => x.stop());
  if (!DICT.feed) DICT.ac?.close().catch(() => {});
  DICT.stream = DICT.proc = DICT.src = DICT.ac = null;
}
function dictClose() {
  dictStopMic(); clearTimeout(DICT.beat);
  DICT.on = DICT.finishing = false; DICT.U = null;
  const t = dictChamp(), opt = DICT.opt; t.readOnly = false; if (DICT.ph) t.placeholder = DICT.ph;
  dictUi('off');
  DICT.opt = DICT.cible = null; opt?.fin(opt.texte || '');
}
function dictAsr(wav, U, mode = 'chunk') {
  const q = new URLSearchParams({ lang: dictLang(), [mode]: '1' });
  // Finale : whisper rapide, comme en conversation. Essayé : le modèle de dictée (large) pour la finale coûtait 1,1 à 3,6 s
  // de plus sur processeur pour un gain de précision faible ; la finale anticipée (0,45 s de silence) est prête à 1,2 s.
  // contexte : les deux derniers messages de la conversation et ce qui est déjà écrit (noms propres, vocabulaire)
  const ctx = VoiceLogic.asrContext([...(S.conv?.messages || []).slice(-2).map((m) => speechText(m.content || '')), DICT.base, DICT.opt?.contexte || ''], 600);
  if (ctx) q.set('ctx', ctx);
  if (mode === 'chunk' && U.text) q.set('prev', U.text.slice(-200));
  // finale : langue reconnue automatiquement parmi tes langues, jamais forcée (pas de traduction involontaire)
  const allowed = [...new Set([dictLang(), ...spokenLangs()])].filter((l) => VOICE_LANGS[l]);
  if (mode === 'final' && allowed.length > 1 && !['auto', 'bm'].includes(dictLang())) { q.set('allowed', allowed.join(',')); q.set('auto', '1'); }
  return api('/api/voice/turn?' + q, { method: 'POST', body: wav, headers: { 'Content-Type': 'audio/wav' } });
}
const dictWav = (U, from, to) => encodeWav(U.frames.slice(from, to), U.rate);
function dictShow(U) {
  if (DICT.U !== U || U.final) return;
  const t = dictChamp(); t.value = VoiceLogic.joinDictation(DICT.base, U.text, U.interim);
  if (DICT.opt) { DICT.opt.voir?.(t.value); return; }
  autosize();
  t.scrollTop = t.scrollHeight;
}
// Morceau terminé (pause) : transcrit dans l'ordre, ajouté au texte définitif
function dictCommit(U, upto) {
  const from = U.cut; U.cut = upto; U.voicedSinceCut = 0;
  const wav = dictWav(U, from, upto); if (!wav) return U.chain;
  U.inflight++;
  U.chain = U.chain.then(async () => {
    try { const r = await dictAsr(wav, U); const x = (r?.text || '').trim(); if (x) U.text = (U.text + ' ' + x).trim(); U.interim = ''; }
    catch (e) { toast(e.message, { error: true }); }
    U.inflight--; dictShow(U);
  });
  return U.chain;
}
// Aperçu du morceau en cours (provisoire), quand whisper est libre
async function dictInterim(U) {
  const now = performance.now();
  if (U.inflight || U.interimBusy || now - U.interimAt < 700 || U.frames.length - U.cut < 15) return;
  U.interimBusy = true; U.interimAt = now;
  try { const r = await dictAsr(dictWav(U, U.cut, U.frames.length), U); if (DICT.U === U && !U.inflight) { U.interim = (r?.text || '').trim(); dictShow(U); } } catch {}
  U.interimBusy = false;
}
function dictAudio(raw, band) {
  if (!DICT.on || DICT.finishing || !DICT.ac) return;
  const e = rms(band), dt = raw.length / DICT.ac.sampleRate, frame = new Float32Array(raw);
  const start = Math.max(0.006, DICT.floor * 3.2), keep = Math.max(0.004, DICT.floor * 2);
  const U = DICT.U;
  if (!U) {
    DICT.pre.push(frame); while (DICT.pre.length * dt > VAD.preroll) DICT.pre.shift();   // garde le début du premier mot
    DICT.idle += dt;
    if (e > start) {
      DICT.onset += dt;
      if (DICT.onset >= VAD.onset) {
        DICT.U = vmNewUtterance(DICT.pre.slice()); DICT.U.rate = DICT.ac.sampleRate;
        Object.assign(DICT, { speech: DICT.onset, silence: 0 }); dictUi('hearing');
      }
    } else { DICT.onset = 0; DICT.floor = e < DICT.floor ? DICT.floor * 0.9 + e * 0.1 : DICT.floor * 0.995 + e * 0.005; }
    if (DICT.opt && DICT.idle > DICT.opt.attente) { dictClose(); return; }
    if (DICT.idle > 20) { toast(tr("Je n'ai rien entendu : dictée arrêtée.")); dictClose(); }
    return;
  }
  U.frames.push(frame);
  if (e > keep) { DICT.silence = 0; DICT.speech += dt; U.voicedSinceCut += dt; } else DICT.silence += dt;
  // une vraie pause (0,35 s) : le morceau devient définitif pendant que l'utilisateur continue
  if (DICT.silence >= 0.35 && U.voicedSinceCut >= 1.2) dictCommit(U, U.frames.length);
  else if (U.voicedSinceCut >= 6) dictCommit(U, U.frames.length);   // longue phrase sans pause
  else if (!DICT.silence) dictInterim(U);
  const endSil = VoiceLogic.dictEndSilence(DICT.opt?.pause || VPREF.dictPause, U.text + ' ' + (U.interim || ''), dictLang());
  // transcription finale anticipée dès 0,45 s de silence : elle est prête quand la fin de dictée est confirmée
  if (DICT.silence >= 0.45 && !U.specP && DICT.speech >= VAD.minSpeech && U.frames.length * 1024 / U.rate <= DICT_FINAL_MAX) {
    U.specAt = DICT.speech; U.specP = dictAsr(dictWav(U, 0, U.frames.length), U, 'final').catch(() => null);
  }
  if (U.specP && DICT.speech !== U.specAt) U.specP = null;   // il a repris la parole : la finale anticipée est périmée
  if (DICT.silence >= endSil || DICT.speech > DICT_MAX) {
    if (DICT.speech < VAD.minSpeech) { DICT.U = null; DICT.speech = 0; dictUi('listening'); return; }   // bruit bref : on écoute encore
    U.endAt = performance.now() - DICT.silence * 1000;   // fin réelle de la voix : point de départ de la latence
    dictFinish('silence');
  }
}
/** Fin de la dictée (silence ou clic) : transcription finale, texte définitif dans la zone de saisie, envoi si demandé */
async function dictFinish(reason) {
  if (!DICT.on || DICT.finishing) return;
  DICT.finishing = true;
  const U = DICT.U, t0 = U?.endAt || performance.now(), rate = DICT.ac?.sampleRate;
  dictStopMic();
  if (!U || !U.frames.length) { dictClose(); return; }
  dictUi('transcribing');
  const dur = U.frames.reduce((n, f) => n + f.length, 0) / (U.rate || rate || 48000);
  let text = '', asr = null, final = false;
  try {
    if (dur <= DICT_FINAL_MAX) {
      // toute la phrase d'un bloc : plus fiable que les morceaux mis bout à bout (déjà lancée pendant le silence, en général)
      const fin = (U.specP && DICT.speech === U.specAt && U.specP) || dictAsr(dictWav(U, 0, U.frames.length), U, 'final');
      U.final = true;
      const r = await fin; asr = r?.ms;
      if (r?.text && r.lang && VOICE_LANGS[r.lang]) DICT.lastLang = r.lang;   // la prochaine dictée part de cette langue
      text = (r?.text || '').trim(); final = true;
      if (!text) { await U.chain; text = U.text; }   // rien de sûr dans la finale : on garde les morceaux
    } else { dictCommit(U, U.frames.length); await U.chain; text = U.text; }
  } catch (e) { toast(e.message, { error: true }); await U.chain.catch(() => {}); text = U.text; }
  if (DICT.opt) { DICT.opt.texte = text; dictClose(); return; }
  const t = $('#input');
  t.value = VoiceLogic.joinDictation(DICT.base, text, ''); autosize();
  const lat = { kind: 'dict', reason, final, dur: Math.round(dur * 10) / 10, text: Math.round(performance.now() - t0), asr };
  DICT.lat = lat; DICT.lats.push(lat); voiceLatLog(lat);
  if (VPREF.debug) toast(tr('Dictée : texte définitif {a} après la fin de la parole', { a: sec(lat.text) }));
  dictClose();
  if (text && VPREF.dictSend && !S.streaming) send(); else t.focus();
}
function encodeWav(chunks, rate) {
  const len = chunks.reduce((s, c) => s + c.length, 0); if (len < rate * 0.3) return null;
  const pcm = new Float32Array(len); let o = 0; for (const c of chunks) { pcm.set(c, o); o += c.length; }
  const ratio = rate / 16000, out = new Int16Array(Math.floor(len / ratio));
  for (let i = 0; i < out.length; i++) { // moyenne sur la fenêtre : évite le repliement en passant de 48 à 16 kHz
    const a = Math.floor(i * ratio), b = Math.max(a + 1, Math.floor((i + 1) * ratio)); let s = 0;
    for (let j = a; j < b && j < len; j++) s += pcm[j];
    const v = Math.max(-1, Math.min(1, s / (b - a))); out[i] = v < 0 ? v * 0x8000 : v * 0x7fff;
  }
  const wav = new DataView(new ArrayBuffer(44 + out.length * 2));
  const w = (p, s) => [...s].forEach((ch, i) => wav.setUint8(p + i, ch.charCodeAt(0)));
  w(0, 'RIFF'); wav.setUint32(4, 36 + out.length * 2, true); w(8, 'WAVEfmt '); wav.setUint32(16, 16, true); wav.setUint16(20, 1, true); wav.setUint16(22, 1, true);
  wav.setUint32(24, 16000, true); wav.setUint32(28, 32000, true); wav.setUint16(32, 2, true); wav.setUint16(34, 16, true); w(36, 'data'); wav.setUint32(40, out.length * 2, true);
  out.forEach((v, i) => wav.setInt16(44 + i * 2, v, true));
  return wav.buffer;
}

// ── Mode conversation vocale ─────────────────────────────────────────────────
const VM = { on: false, phase: 'off', muted: false, mic: false, stream: null, ac: null, proc: null, src: null, frames: [], pre: [], speech: 0, silence: 0,
  onset: 0, floor: 0.004, echo: 0.004, barge: 0, spoken: 0, turn: 0, turnLang: null, replyLang: null, lat: null, learn: null, notes: { errors: [], words: [], translations: [] },
  utt: null, whisperMs: 0, beat: 0, log: [] };
// onset : voix soutenue pour démarrer · spec : réponse anticipée (préparée, pas encore lue) · la fin de tour adaptative
// (0,5 à 0,8 s, 1,3 s si la phrase semble inachevée) est calculée par VoiceLogic.endSilence (voicelogic.js)
const VAD = { onset: 0.12, spec: 0.3, minSpeech: 0.25, maxUtter: 180, preroll: 0.35, duck: 0.15, barge: 0.4 };
/** Silence qui termine le tour en cours : dépend de la durée de parole et du texte compris jusque-là */
const vmEndSil = (U) => VoiceLogic.endSilence(VM.speech, U.final ? U.text : (U.text + ' ' + (U.interim || '')).trim(), null, vmAsrLang(U), VPREF.patience);
const PHASES = { listening: nt("À l'écoute…"), hearing: nt("Je t'écoute…"), transcribing: nt('Transcription…'), thinking: nt('Je réfléchis…'), speaking: nt('Seydam parle…'), typing: nt('Écris ton message, Seydam répond à voix haute.') };

function tone(kind) {
  if (!VPREF.sounds || !VM.on) return;
  const ac = Player.audio(), t = ac.currentTime, g = ac.createGain(); g.connect(ac.destination);
  const notes = { listen: [[660, 0], [880, 0.09]], got: [[520, 0]], error: [[300, 0], [240, 0.12]] }[kind] || [];
  g.gain.setValueAtTime(0.0001, t); g.gain.exponentialRampToValueAtTime(0.06, t + 0.02); g.gain.exponentialRampToValueAtTime(0.0001, t + 0.09 * notes.length + 0.12);
  for (const [f, d] of notes) { const o = ac.createOscillator(); o.type = 'sine'; o.frequency.value = f; o.connect(g); o.start(t + d); o.stop(t + d + 0.12); }
}

function vmState(phase, label) {
  VM.phase = phase;
  const el = $('#voiceMode'); if (!el) return;
  for (const p of ['thinking', 'speaking', 'hearing', 'transcribing']) el.classList.toggle(p, phase === p);
  const L = phase === 'listening' && VM.muted ? nt('Micro coupé') : phase === 'listening' && !VM.mic ? PHASES.typing : PHASES[phase];
  const s = $('#vmState'); if (s) s.textContent = label || (L ? tr(L) : '');
}

function vmRender() {
  const el = $('#voiceMode');
  el.setAttribute('data-i18n-skip', '');
  const langOpts = `<option value="auto" ${vmFixed() ? '' : 'selected'}>${vmAutoLabel()}</option>` + Object.entries(VOICE_LANGS)
    .map(([v, l]) => `<option value="${v}" ${vmFixed() && VPREF.lang === v ? 'selected' : ''}>${esc(l)}</option>`).join('');
  el.innerHTML = `
    <div class="vm-top">
      <span class="vm-badge" id="vmBadge"></span><span class="vm-model" id="vmModel"></span>
      <select class="vm-select" id="vmLang" title="${tr('Langue de la conversation')}" aria-label="${tr('Langue de la conversation')}">${langOpts}</select>
      <button class="vm-chip" id="vmLearnBtn">${icon('grad')}<span>${tr('Apprendre une langue')}</span></button>
    </div>
    <div class="vm-main">
      <div class="vm-center">
        <button class="orb" id="orb" title="${tr('Toucher pour interrompre')}"><i></i><i></i><i></i></button>
        <div class="vm-state" id="vmState" aria-live="polite"></div>
        <div class="vm-said" id="vmSaid"></div>
        <div class="vm-reply" id="vmReply"></div>
        <div class="vm-install" id="vmInstall" hidden></div>
        <div class="vm-lat" id="vmLat" title="${tr('Latences du dernier tour')}" hidden></div>
        <div class="vm-actions">
          <button class="vm-btn" id="vmMute" title="${tr('Couper le micro')}">${icon('mic')}</button>
          <button class="vm-btn end" id="vmEnd" title="${tr('Terminer la conversation')}">${icon('x')}</button>
        </div>
        <form class="vm-type" id="vmType"><input id="vmInput" autocomplete="off" placeholder="${tr('Écrire pendant la conversation…')}" aria-label="${tr('Écrire pendant la conversation…')}">
          <button class="icon-btn" title="${tr('Envoyer')}">${icon('arrow-up')}</button></form>
      </div>
      <aside class="vm-side" id="vmSide" hidden></aside>
    </div>
    <div class="vm-sheet" id="vmSheet" hidden></div>
    <div class="vm-hint">${tr('Parle naturellement · une pause termine ta phrase · parle ou touche le cercle pour interrompre · Échap pour quitter')}</div>`;
  $('#vmEnd').onclick = stopVoiceMode;
  $('#orb').onclick = () => { if (VM.phase === 'speaking' || VM.phase === 'thinking') vmInterrupt(); };
  $('#vmMute').onclick = () => {
    if (!VM.mic) return toast(tr('Micro indisponible : écris tes messages, Seydam répond à voix haute.'));
    VM.muted = !VM.muted; VM.utt = null; VM.speech = 0;
    $('#vmMute').classList.toggle('off', VM.muted); $('#vmMute').innerHTML = icon(VM.muted ? 'mic-off' : 'mic');
    $('#voiceMode').classList.toggle('muted', VM.muted); if (VM.phase === 'listening' || VM.phase === 'hearing') vmState('listening');
  };
  $('#vmLang').onchange = (e) => {   // « Automatique » ou une langue forcée
    const v = e.target.value;
    if (v === 'auto') VPREF.langMode = 'auto'; else Object.assign(VPREF, { langMode: 'fixed', lang: v });
    saveVPref(); if (!VM.learn) VM.convLang = vmFixed() ? VPREF.lang : VM.convLang || I18N.lang;
  };
  $('#vmSaid').onclick = (e) => { if (e.target.closest('.vm-fix') && !VM.editing) vmEditSaid(); };
  $('#vmLearnBtn').onclick = () => (VM.learn ? vmLearnEnd() : vmLearnSetup());
  $('#vmType').onsubmit = (e) => { e.preventDefault(); const t = $('#vmInput').value.trim(); if (!t) return; $('#vmInput').value = ''; vmInterrupt(); vmAsk(t, null); };
  vmHeader(); vmSide();
}
/** « Automatique · English » : la langue reconnue en ce moment */
const vmAutoLabel = () => esc(tr('Automatique')) + (VM.convLang && VOICE_LANGS[VM.convLang] ? ' · ' + esc(VOICE_LANGS[VM.convLang]) : '');
function vmHeader() {
  if (!$('#vmBadge')) return;
  $('#vmBadge').textContent = VM.learn ? tr('Apprentissage · {lang} {level}', { lang: VOICE_LANGS[VM.learn.lang], level: VM.learn.level === 'A0' ? '' : VM.learn.level }) : tr('Mode conversation');
  $('#vmModel').textContent = S.status?.model?.name || '';
  $('#vmLearnBtn').querySelector('span').textContent = VM.learn ? tr('Terminer la séance') : tr('Apprendre une langue');
  $('#vmLang').hidden = !!VM.learn;
  $('#voiceMode').classList.toggle('learning', !!VM.learn);
}

async function startVoiceMode() {
  if (VM.on) return;
  if (DICT.on) dictClose();   // la dictée en cours s'arrête : un seul micro à la fois
  if (S.status?.status === 'error') return toast(tr("Le modèle n'est pas encore prêt."), { error: true });
  if (S.streaming) return toast(tr('Attends la fin de la réponse en cours.'));
  Player.audio(); // créé pendant le clic : le navigateur autorise le son
  Object.assign(VM, { on: true, muted: false, mic: false, utt: null, feed: false, pre: [], speech: 0, silence: 0, onset: 0, barge: 0, turnLang: null, replyLang: null, lat: null, log: [], editing: false, lastAsk: '', settled: false });
  VM.convLang = vmBaseLang();
  vmRender();
  $('#voiceMode').hidden = false; $('#voiceMode').classList.remove('muted');
  const whisper = !!S.status?.voice?.installed;
  if (whisper) {
    try {
      VM.stream = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      VM.ac = new AudioContext(); vmMicGraph(VM.ac.createMediaStreamSource(VM.stream)); VM.mic = true;
    } catch (e) { toast(tr('Micro inaccessible : {error}', { error: e.message }), { error: true }); }
  } else toast(tr('Installe la dictée (Réglages → Voix) pour parler à Seydam ; en attendant, écris tes messages.'), { ms: 6000 });
  if (!VM.mic) { $('#vmMute').classList.add('off'); $('#vmMute').innerHTML = icon('mic-off'); }
  vmState('listening');
  vmBeat(true);
  if (!VM.mic) $('#vmInput').focus();
  if (!localStorage.getItem('seydam.voice.intro') && !VM.feed) vmIntro();
}
// Premier usage : ce que fait le mode conversation, et en quoi il diffère de la dictée
function vmIntro() {
  const sh = $('#vmSheet'); if (!sh) return;
  sh.hidden = false;
  sh.innerHTML = `<div class="vm-card vm-intro"><h3>${icon('waves')} ${tr('Mode conversation')}</h3>
    <p class="sub">${tr('Parle à Seydam à voix haute, sans cliquer : il t\'écoute, comprend et te répond à voix haute.')}</p>
    <ul>
      <li>${tr('Parle naturellement : une courte pause (moins d\'une seconde) termine ta phrase, et Seydam répond aussitôt.')}</li>
      <li>${tr('Tu hésites (« euh », « et… ») ? Seydam attend un peu plus avant de répondre.')}</li>
      <li>${tr('Parle par-dessus sa réponse, ou touche le cercle, pour l\'interrompre.')}</li>
      <li>${tr('Ce que Seydam a compris s\'affiche : un clic dessus pour le corriger.')}</li>
      <li>${tr('Échap ou la croix pour quitter. Pour écrire un message à la voix, utilise plutôt le micro de la zone de saisie (dictée).')}</li>
    </ul>
    <div class="vm-card-actions"><button class="btn primary" id="vmIntroOk">${tr('C\'est parti')}</button></div></div>`;
  $('#vmIntroOk').onclick = () => { localStorage.setItem('seydam.voice.intro', '1'); sh.hidden = true; };
  $('#vmIntroOk').focus();
}
/** Graphe du micro (dictée et conversation) : canal 0 = son brut (envoyé à whisper) ; canal 1 = bande de la voix
    (300–3400 Hz) pour la détection de parole. Renvoie le processeur, qui appelle onFrame(brut, bande) toutes les 1024 valeurs. */
function micGraph(ac, src, onFrame) {
  const hp = ac.createBiquadFilter(); hp.type = 'highpass'; hp.frequency.value = 300;
  const lp = ac.createBiquadFilter(); lp.type = 'lowpass'; lp.frequency.value = 3400;
  const mg = ac.createChannelMerger(2); src.connect(mg, 0, 0); src.connect(hp); hp.connect(lp); lp.connect(mg, 0, 1);
  const proc = ac.createScriptProcessor(1024, 2, 1);
  proc.onaudioprocess = (e) => onFrame(e.inputBuffer.getChannelData(0), e.inputBuffer.getChannelData(1));
  mg.connect(proc); proc.connect(ac.destination);
  return proc;
}
function vmMicGraph(src) {
  if (VM.proc) { VM.proc.onaudioprocess = null; try { VM.proc.disconnect(); VM.src?.disconnect(); } catch {} }   // un seul graphe à la fois
  VM.src = src;
  VM.proc = micGraph(VM.ac, src, vmAudio);
}
// Signe de vie : le serveur garde whisper et les voix chargés et ne change pas de modèle tant que la session est ouverte.
async function vmBeat(first = false) {
  if (!VM.on) return;
  try {
    const langs = vmAllowed();
    const r = await api('/api/voice/session', { json: { open: true, langs, uiLang: I18N.lang } });
    if (first && r.modelStatus === 'loading') vmSay(tr('Un instant, je me prépare.'));
    if (first) vmInstalls(r);
  } catch {}
  clearTimeout(VM.beat); VM.beat = setTimeout(vmBeat, 20000);
}
// Première ouverture : la reconnaissance rapide et la voix de la langue de l'interface s'installent d'office (message visible)
function vmInstalls(r) {
  const box = $('#vmInstall'); if (!box) return;
  const jobs = (r.jobs || []).map((j) => j.id);
  if (!jobs.length) { box.hidden = true; return; }
  const label = { tts: nt('Installation de la voix neuronale…'), voiceconv: nt('Installation de la reconnaissance vocale rapide…') };
  const draw = async () => {
    if (!VM.on) return;
    let st; try { st = await api('/api/status'); S.status = st; } catch { return setTimeout(draw, 1500); }
    const run = (st.jobs || []).filter((j) => jobs.includes(j.id) && j.status === 'running');
    box.hidden = !run.length;
    box.innerHTML = run.map((j) => `<div>${esc(tr(label[j.kind] || j.label))} ${j.total ? Math.round(100 * j.done / j.total) + ' %' : ''}</div>`).join('');
    if (run.length) setTimeout(draw, 1000);
    else { const k = (r.jobs || []).map((j) => j.kind); if (k.includes('tts')) toast(tr('Voix prête : Seydam parle maintenant avec une voix naturelle.')); if (k.includes('voiceconv')) toast(tr('Reconnaissance vocale rapide prête.')); vmHeader(); }
  };
  draw();
}
function vmSay(text, lang = I18N.lang) { Player.enqueue(text, lang); }

function stopVoiceMode() {
  if (!VM.on) return;
  if (VM.learn) return vmLearnEnd(true);
  VM.on = false; clearTimeout(VM.beat);
  Player.stop(); if (S.streaming) S.streaming.abort();
  try { VM.src?.disconnect(); VM.proc?.disconnect(); } catch {}
  VM.stream?.getTracks().forEach((t) => t.stop()); VM.ac?.close(); VM.stream = VM.ac = null;
  api('/api/voice/session', { json: { open: false } }).catch(() => {});
  $('#voiceMode').hidden = true; vmState('off');
}

const rms = (b) => { let s = 0; for (let i = 0; i < b.length; i++) s += b[i] * b[i]; return Math.sqrt(s / b.length); };
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
// Un énoncé en cours : l'audio est transcrit PENDANT que l'utilisateur parle, par morceaux coupés aux petites pauses (~1 s).
// À la fin, il ne reste que le dernier morceau (souvent vide) : la réponse peut partir presque aussitôt.
function vmNewUtterance(pre) {
  return { frames: pre, cut: 0, voicedSinceCut: 0, text: '', lang: null, chain: Promise.resolve(), inflight: 0, interimAt: 0, interim: '',
    spec: null, confirmed: false, endAt: 0 };
}
function vmFramesWav(U, from, to) { return encodeWav(U.frames.slice(from, to), VM.ac.sampleRate); }
// Langue VERROUILLÉE : whisper ne devine plus la langue à chaque tour (il confondait les langues sur les phrases courtes)
const vmAsrLang = (U) => U?.lang || VM.convLang || vmBaseLang();
/** mode 'chunk' : morceau en cours (affichage) ; 'final' : la phrase entière, transcrite avec plus de contexte audio */
async function vmAsr(wav, U, mode = 'chunk') {
  // finale en automatique : la langue de la conversation sert de référence (hystérésis de la langue de réponse)
  const auto = mode === 'final' && vmAllowed().length > 1;
  const q = new URLSearchParams({ lang: auto ? VM.convLang || vmBaseLang() : vmAsrLang(U), [mode]: '1' });
  const ctx = VoiceLogic.asrContext(VM.log.slice(-4), 600);   // derniers échanges : noms propres, vocabulaire
  if (ctx) q.set('ctx', ctx);
  if (mode === 'chunk' && U.text) q.set('prev', U.text.slice(-200));
  if (auto) {   // jamais de langue forcée : whisper transcrit dans la langue que l'audio parle (voice_web._turn_auto)
    q.set('allowed', vmAllowed().join(',')); q.set('auto', '1');
    if (U.hint) q.set('hint', U.hint);   // probabilités de la détection anticipée : la finale ne la refait pas
  }
  return api('/api/voice/turn?' + q, { method: 'POST', body: wav, headers: { 'Content-Type': 'audio/wav' } });
}
// Langue automatique (voix5) :
// - détection anticipée PENDANT que l'utilisateur parle (dès 1 s d'audio) : ses probabilités sont transmises à la finale
//   (hint) et l'aperçu en direct passe dans la langue reconnue ;
// - la finale n'est jamais forcée dans la langue de la conversation : elle transcrit dans la langue la plus probable
//   parmi les langues parlées (voice_web._turn_auto, asr_lang) ;
// - la langue de la conversation (réponse, voix de lecture) suit replyLang, avec une hystérésis pour les mots isolés.
function vmSwitchLang(U, lang) {
  if (!lang || VM.utt !== U) return;
  U.lang = VM.convLang = lang;
  const auto = $('#vmLang option[value="auto"]'); if (auto) auto.innerHTML = vmAutoLabel();
  toast(tr('Langue de la conversation : {lang}', { lang: VOICE_LANGS[lang] }));
}
function vmDetect(U) {
  const allowed = vmAllowed(); U.detected = true;
  if (allowed.length < 2) return;
  const wav = vmFramesWav(U, 0, U.frames.length);
  U.detP = (async () => {
    try {
      const r = await api(`/api/voice/detect?allowed=${allowed.join(',')}&lang=${vmAsrLang(U)}`, { method: 'POST', body: wav, headers: { 'Content-Type': 'audio/wav' } });
      const probs = r?.probs || {}, best = Object.keys(probs).sort((a, b) => probs[b] - probs[a])[0];
      if (VM.utt !== U) return;
      if (Object.keys(probs).length > 1) U.hint = Object.entries(probs).map(([k, v]) => `${k}:${v}`).join(',');
      if (best && probs[best] >= 0.9) U.lang = best;   // aperçu en direct dans la langue reconnue (la finale tranche)
    } catch {}
  })();
}
// Morceau terminé (pause) : transcrit dans l'ordre et ajouté au texte définitif de l'énoncé
function vmCommit(U, upto) {
  const from = U.cut; U.cut = upto; U.voicedSinceCut = 0;
  const wav = vmFramesWav(U, from, upto); if (!wav) return U.chain;
  U.inflight++;
  U.chain = U.chain.then(async () => {
    try {
      const r = await vmAsr(wav, U);
      if (r?.ms) VM.whisperMs = r.ms;
      const t = (r?.text || '').trim();
      if (t) U.text = (U.text + ' ' + t).trim();
    } catch (e) { toast(e.message, { error: true }); }
    U.inflight--; vmShowSaid(U);
  });
  return U.chain;
}
// Aperçu du morceau en cours (affiché, jamais gardé) quand whisper est libre
async function vmInterim(U) {
  const now = performance.now();
  if (U.inflight || U.interimBusy || now - U.interimAt < 900 || U.frames.length - U.cut < 20) return;
  U.interimBusy = true; U.interimAt = now;
  try { const r = await vmAsr(vmFramesWav(U, U.cut, U.frames.length), U); if (VM.utt === U && !U.spec && !U.specWait) { U.interim = (r?.text || '').trim(); vmShowSaid(U); } } catch {}
  U.interimBusy = false;
}
function vmShowSaid(U) {
  if (VM.utt !== U || U.final) return;
  const t = (U.text + ' ' + (U.interim || '')).trim();
  $('#vmSaid').innerHTML = t ? `<span class="partial">« ${esc(t)} … »</span>` : '';
}
// Transcription finale : affichée telle que Seydam l'a comprise ; un clic permet de la corriger et de relancer la réponse
function vmShowFinal(text) {
  if (VM.editing) return;
  $('#vmSaid').innerHTML = `<button class="vm-fix" title="${tr('Corriger ce que Seydam a compris')}">« ${esc(text)} »${icon('pencil')}</button>`;
}
function vmEditSaid() {
  const old = VM.lastAsk; if (!old) return;
  VM.editing = true;
  const box = $('#vmSaid');
  box.innerHTML = `<form class="vm-fixform"><input id="vmFixIn" aria-label="${tr('Corriger ce que Seydam a compris')}">
    <button class="btn primary">${tr('Relancer la réponse')}</button><button type="button" class="btn" id="vmFixNo">${tr('Annuler')}</button></form>`;
  const inp = $('#vmFixIn'); inp.value = old; inp.focus(); inp.select();
  const done = () => { VM.editing = false; vmShowFinal(VM.lastAsk); };
  $('#vmFixNo').onclick = done;
  inp.onkeydown = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); done(); } };
  box.querySelector('form').onsubmit = (e) => { e.preventDefault(); const t = inp.value.trim(); VM.editing = false; if (!t || t === old) return done(); vmCorrect(old, t); };
}
// Retire l'échange (question + réponse) de la conversation, côté serveur et à l'écran
async function vmRetract(text) {
  if (S.conv?.id) await api('/api/voice/retract', { json: { conversationId: S.conv.id, text } }).catch(() => {});
  const ms = S.conv?.messages || [];
  while (ms.length && ms.at(-1).role === 'assistant') ms.pop();
  if (ms.length && ms.at(-1).role === 'user' && (ms.at(-1).content || '').trim() === text) ms.pop();
  renderMessages(false);
}
async function vmCorrect(old, text) {
  VM.turn++; Player.stop(); VM.spoken = 1e9;
  if (S.streaming) S.streaming.abort();
  await vmIdle(true); await sleep(150);
  await vmRetract(old);
  while (VM.log.length && VM.log.at(-1).who === 'seydam') VM.log.pop();
  if (VM.log.at(-1)?.text === old) VM.log.pop();
  VM.utt = null;
  vmAsk(text, VM.convLang);
}

function vmAudio(raw, band) {
  if (!VM.on || !VM.ac) return;
  const e = rms(band), dt = raw.length / VM.ac.sampleRate, frame = new Float32Array(raw);
  const listening = VM.phase === 'listening' || VM.phase === 'hearing';
  $('#orb')?.style.setProperty('--lvl', !VM.muted && (listening || VM.phase === 'speaking') ? Math.min(1, e * 18) : 0);
  if (VM.muted || VM.editing) return;   // correction en cours : Seydam n'écoute pas
  VM.pre.push(frame); while (VM.pre.length * dt > VAD.preroll) VM.pre.shift();   // garde le début du mot
  const start = Math.max(0.006, VM.floor * 3.2), keep = Math.max(0.004, VM.floor * 2);
  if (!listening) {
    // Seydam parle ou réfléchit : la voix baisse dès le premier mot de l'utilisateur et se coupe en ~0,1 s
    if (!VPREF.barge) return;
    const thr = Math.max(0.02, VM.echo * 3.5, start * 2);
    if (e > thr) {
      VM.barge += dt; if (VM.barge >= VAD.duck) Player.duck(true);   // un clic ou une chaise qui grince ne baisse pas la voix
      if (VM.barge >= VAD.barge) { const pre = VM.pre.slice(); vmInterrupt(); VM.utt = vmNewUtterance(pre); Object.assign(VM, { speech: VM.barge, silence: 0 }); vmState('hearing'); }
    } else { VM.barge = Math.max(0, VM.barge - dt * 0.6); if (!VM.barge) Player.duck(false); VM.echo = VM.echo * 0.97 + e * 0.03; }
    return;
  }
  if (VM.phase === 'listening') {
    if (e > start) { VM.onset += dt; if (VM.onset >= VAD.onset) { VM.utt = vmNewUtterance(VM.pre.slice()); Object.assign(VM, { speech: VM.onset, silence: 0 }); vmState('hearing'); } }
    else { VM.onset = 0; VM.floor = e < VM.floor ? VM.floor * 0.9 + e * 0.1 : VM.floor * 0.995 + e * 0.005; }   // bruit de fond : suit vite vers le bas, lentement vers le haut
    return;
  }
  const U = VM.utt; if (!U) return;
  U.frames.push(frame);
  if (e > keep) {
    if (VM.silence > 0 && U.spec && !U.confirmed && e > start) { vmCancelSpec(U); }   // il reprend la parole : la réponse anticipée est annulée
    VM.silence = 0; VM.speech += dt; U.voicedSinceCut += dt;
  } else VM.silence += dt;
  if (VM.speech > VAD.maxUtter) VM.silence = 9;
  const silentFrames = Math.round(VM.silence / dt);
  // Les petites pauses ne coupent plus de morceau : mesuré, ce morceau occupait whisper juste au moment où la transcription
  // finale partait (+0,3 à 0,5 s). L'aperçu en direct suffit à l'affichage ; seule une longue phrase sans pause est coupée.
  if (U.voicedSinceCut >= 5) vmCommit(U, U.frames.length);
  else if (!VM.silence) vmInterim(U);
  U.dur = (U.dur || 0) + dt;
  if (!U.detected && !U.specWait && !U.spec && U.dur >= 1.0) vmDetect(U);   // dès 1 s : la détection tourne pendant qu'il parle encore
  // fin de parole : silence adaptatif (court après une phrase brève, plus patient après une longue ou une phrase inachevée)
  const endSil = vmEndSil(U);
  if (VM.silence >= VAD.spec && !U.spec && !U.specWait) {
    if (VM.speech < VAD.minSpeech) { VM.utt = null; vmState('listening'); return; }
    U.endAt = performance.now() - VM.silence * 1000;  // fin réelle de la voix : point de départ des latences
    vmSpeculate(U, silentFrames);
  }
  if (VM.silence >= endSil && U.spec && !U.confirmed) { U.endSil = endSil; vmConfirm(U); }
}
// Dès ~300 ms de silence : derniers mots transcrits, la réponse commence (sans être lue tant que la fin n'est pas confirmée)
async function vmSpeculate(U) {
  U.specWait = true; tone('got');
  await U.detP;   // seule la détection anticipée est attendue : les morceaux ne servent qu'à l'affichage
  let r = null;
  if (VM.on && VM.utt === U && VM.silence >= VAD.spec) {
    // transcription FINALE de toute la phrase (plus fiable que les morceaux mis bout à bout)
    try { r = await vmAsr(vmFramesWav(U, 0, U.frames.length), U, 'final'); } catch (e) { toast(e.message, { error: true }); }
  }
  U.specWait = false;
  if (!VM.on || VM.utt !== U || VM.silence < VAD.spec) return;  // il a repris la parole entre-temps
  // la finale a reconnu la langue parlée : la conversation la suit (réponse et voix), sauf mot isolé (replyLang)
  if (r?.switch) vmSwitchLang(U, r.switch);
  if (r?.replyLang && VOICE_LANGS[r.replyLang] && VM.utt === U) U.lang = r.replyLang;   // langue de la réponse et de la voix
  const text = (r?.text || '').trim();
  if (!text || text.replace(/[^\p{L}\p{N}]/gu, '').length < 2) { VM.utt = null; $('#vmSaid').textContent = ''; vmState('listening'); return; }
  if (r.ms) VM.whisperMs = r.ms;
  U.text = text; U.final = true;
  U.spec = { text, at: performance.now() };
  U.interim = '';
  vmShowFinal(text);
  const lat = { end: U.endAt, tr: performance.now() - U.endAt, asr: VM.whisperMs, speech: Math.round(VM.speech * 10) / 10 };
  U.lat = lat;
  Player.hold = !U.confirmed;
  const endSil = vmEndSil(U);   // le texte final est connu : « … et » ou « euh » allongent l'attente
  lat.endSil = Math.round(endSil * 1000);
  // fin de tour déjà atteinte (transcription plus longue que le silence attendu) : confirmée ici, ET l'état passe à
  // « réfléchit ». Sans cela il restait « écoute » pendant toute la réponse : la reprise de parole n'était plus détectée
  // et ce que l'utilisateur disait pendant la lecture était perdu (vu en essai : tours suivants ignorés).
  if (VM.silence >= endSil) vmConfirm(U);
  vmAsk(text, U.lang, lat, U);
}
function vmConfirm(U) {
  U.confirmed = true; Player.hold = false;
  if (U.lat) U.lat.confirm = performance.now() - U.endAt;   // fin de tour décidée (la réponse était déjà en préparation)
  if (VM.phase === 'hearing') vmState('thinking');
}
function vmCancelSpec(U) {
  const spec = U.spec; U.spec = null; U.final = false; VM.turn++;
  Player.stop();
  const ctrl = S.streaming; if (ctrl) ctrl.abort();
  VM.spoken = 1e9;
  // l'échange anticipé est retiré de la conversation (serveur et affichage) une fois le flux fermé
  vmIdle(true).then(async () => {
    await sleep(250);
    await vmRetract(spec.text);
  });
  vmState('hearing');
}

// Un tour : la question part au modèle ; la réponse est lue au fil de l'eau ; puis Seydam se remet à l'écoute.
async function vmAsk(text, lang, lat = null, U = null) {
  const id = VM.turn = VM.turn + 1;
  // texte tapé : en apprentissage, il peut être dans la langue maternelle ou la langue cible
  const typed = !lang && VM.learn ? detectLang(text) : null;
  VM.turnLang = lang || (vmAllowed().includes(typed) ? typed : null) || VM.convLang || vmBaseLang();
  VM.lastAsk = text;
  VM.replyLang = VM.learn ? VM.learn.lang : VM.turnLang;
  VM.lat = lat || { end: performance.now(), tr: 0 };
  VM.spoken = 0;
  if (!U) { vmShowFinal(text); VM.utt = null; vmState('thinking'); }
  $('#vmReply').textContent = '';
  if (S.status?.status !== 'ready') vmSay(tr('Un instant, je me prépare.'));
  if (S.streaming) { S.streaming.abort(); await vmIdle(true); }
  if (id !== VM.turn) return;
  $('#input').value = text;
  await send();
  if (id !== VM.turn) return;                     // annulée (reprise de parole) ou interrompue
  if (U) { while (VM.on && id === VM.turn && !U.confirmed) await sleep(40); if (id !== VM.turn) return; }
  VM.log.push({ who: 'me', text });
  await vmIdle();
  if (VM.on && id === VM.turn && (!VM.utt || VM.utt === U)) { VM.utt = null; vmState('listening'); tone('listen'); }
}
function vmIdle(streamOnly = false) {
  return new Promise((res) => { const iv = setInterval(() => { if (!VM.on || (!S.streaming && (streamOnly || !Player.busy))) { clearInterval(iv); res(); } }, 80); });
}
Player.onstart = (item) => {
  if (!VM.on || item.gen !== Player.gen) return;
  if (VM.lat && VM.lat.sound == null) {
    VM.lat.sound = performance.now() - VM.lat.end; VM.lat.synth = item.synthMs || null; vmShowLat();
    if (VM.lat.tr) voiceLatLog({ kind: 'conv', ...VM.lat, end: undefined });   // tours parlés seulement (pas les messages tapés)
  }
  if (VM.phase !== 'hearing' && VM.phase !== 'transcribing') vmState('speaking');
};
function vmShowLat() {
  const L = VM.lat, el = $('#vmLat'); if (!L || !el) return;
  el.hidden = !VPREF.debug; if (!VPREF.debug) return;   // latences : Réglages → Voix → « Afficher les latences »
  el.textContent = tr('Transcription {a} · début de réponse {b} · premier son {c}', { a: sec(L.tr), b: sec(L.reply), c: sec(L.sound) })
    + (L.endSil ? ' · ' + tr('fin de tour {d}', { d: sec(L.endSil) }) : '');
  el.classList.toggle('slow', (L.sound || 0) > 1500);
}
/** Journal des latences (fin de parole → texte, → début de réponse, → premier son) : console en débogage et serveur */
function voiceLatLog(l) {
  const x = Object.fromEntries(Object.entries(l).filter(([, v]) => v != null).map(([k, v]) => [k, typeof v === 'number' ? Math.round(v) : v]));
  if (VPREF.debug) console.info('[voix] latences', x);
  api('/api/voice/latency', { json: x }).catch(() => {});
}

// Lit la réponse au fil de l'eau, phrase par phrase, dès les premiers mots ; la voix suit la langue de chaque phrase.
function vmFeed(m, final = false) {
  if (!VM.on) return;
  const answer = splitThink(m.content).answer;
  if (VM.learn) vmNotes(m.content, final);
  if (answer && VM.lat && VM.lat.reply == null) { VM.lat.reply = performance.now() - VM.lat.end; vmShowLat(); }
  $('#vmReply').textContent = speechText(answer).slice(-600);
  let rest = answer.slice(VM.spoken);
  if (!final) {
    const fence = rest.indexOf('```'); if (fence >= 0 && rest.indexOf('```', fence + 3) < 0) rest = rest.slice(0, fence); // bloc de code pas encore fermé
    const lt = rest.lastIndexOf('<'); if (lt >= 0 && rest.indexOf('>', lt) < 0) rest = rest.slice(0, lt);               // balise en cours d'arrivée
  }
  let { sentences, rest: tail } = splitSentences(rest, VM.spoken === 0);
  if (final && tail.trim()) sentences = [...sentences, tail.trim()];
  const used = final ? rest.length : rest.length - tail.length;
  VM.spoken += Math.max(0, used);
  for (const s of sentences) {
    const say = speechText(s); if (!say) continue;
    // en apprentissage (explications dans la langue maternelle) et en langue automatique (le modèle n'a pas suivi la langue du
    // tour) : chaque phrase est lue avec la voix de SA langue, parmi les langues parlées
    const d = VM.learn || !vmFixed() ? detectLang(say) : null, zero = VM.learn?.level === 'A0';
    // grand débutant : les mots enseignés sont entre « », seuls sur leur ligne ; le reste est dans sa langue
    const lang = zero && /^[«"“]/.test(s.trim()) ? VM.learn.lang : d && vmAllowed().includes(d) ? d : zero ? VM.learn.native : VM.replyLang || vmBaseLang();
    Player.enqueue(say, lang);
  }
  if (final && answer) VM.log.push({ who: 'seydam', text: speechText(answer) });
}
function vmInterrupt() {
  if (!VM.on) return;
  VM.turn++;
  Player.stop(); VM.barge = 0;   // la voix se coupe tout de suite
  if (S.streaming) S.streaming.abort();
  VM.spoken = 1e9; // ignore la suite de la réponse interrompue
  if (VM.phase !== 'hearing') { VM.utt = null; vmState('listening'); }
}
document.addEventListener('keydown', (e) => {
  if (!VM.on || e.target.id === 'vmInput' || e.target.closest?.('.vm-sheet')) return;
  if (e.key === 'Escape') { e.stopImmediatePropagation(); stopVoiceMode(); }
  else if (e.code === 'Space' && !/INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) { e.preventDefault(); vmInterrupt(); }
}, true);
$('#talkBtn').onclick = startVoiceMode;

// ── Apprendre une langue ─────────────────────────────────────────────────────
async function vmLearnSetup() {
  const sh = $('#vmSheet');
  let review = null;
  const draw = () => {
    sh.innerHTML = `<div class="vm-card"><h3>${tr('Apprendre une langue')}</h3>
      <p class="sub">${tr('Seydam converse avec toi dans la langue choisie, à ton niveau, et note les corrections à côté sans couper la conversation.')}</p>
      <label>${tr('Langue à pratiquer')}<select id="lnLang">${LEARN_LANGS.filter((l) => l !== I18N.lang).map((l) => `<option value="${l}" ${VPREF.learnLang === l ? 'selected' : ''}>${VOICE_LANGS[l]}</option>`).join('')}</select></label>
      <label>${tr('Niveau')}<select id="lnLevel">${LEVELS.map((l) => `<option value="${l}" ${VPREF.level === l ? 'selected' : ''}>${l === 'A0' ? tr('Je pars de zéro') : l}</option>`).join('')}</select></label>
      <label>${tr('Débit de lecture')} <b id="lnSpeedV">${I18N.number(VPREF.speed)}×</b><input type="range" id="lnSpeed" min="0.6" max="1.3" step="0.05" value="${VPREF.speed}"></label>
      ${(S.status?.voice?.tts || []).includes(VPREF.learnLang) ? '' : `<p class="warn">${tr('Aucune voix neuronale pour cette langue : la voix du système sera utilisée. Installe-la dans Réglages → Voix.')}</p>`}
      <div class="vm-card-actions"><button class="btn" id="lnCancel">${tr('Annuler')}</button>
        <button class="btn" id="lnReview" ${review?.words?.length || review?.errors?.length ? '' : 'disabled'}>${tr('Réviser les mots vus ({n})', { n: review?.words?.length || 0 })}</button>
        <button class="btn primary" id="lnGo">${tr('Commencer')}</button></div></div>`;
    $('#lnLang').onchange = async (e) => { VPREF.learnLang = e.target.value; saveVPref(); review = await api('/api/voice/learn/review?lang=' + VPREF.learnLang).catch(() => null); draw(); };
    $('#lnLevel').onchange = (e) => { VPREF.level = e.target.value; saveVPref(); };
    $('#lnSpeed').oninput = (e) => { VPREF.speed = +e.target.value; saveVPref(); $('#lnSpeedV').textContent = I18N.number(VPREF.speed) + '×'; };
    $('#lnCancel').onclick = () => { sh.hidden = true; };
    $('#lnGo').onclick = () => vmLearnStart(null);
    $('#lnReview').onclick = () => vmLearnStart(review?.prompt);
  };
  sh.hidden = false; draw();
  review = await api('/api/voice/learn/review?lang=' + VPREF.learnLang).catch(() => null); if (!sh.hidden) draw();
}
function vmLearnStart(review, cours = null) {
  $('#vmSheet').hidden = true;
  vmInterrupt();
  // nouvelle conversation dédiée : le récapitulatif porte sur cette séance seulement
  S.conv = null; renderMessages(); loadConvs?.();
  VM.learn = { lang: VPREF.learnLang, level: VPREF.level, native: I18N.lang, review, started: Date.now() / 1000 };
  VM.convLang = VM.learn.lang;
  VM.notes = { errors: [], words: [], translations: [] };
  vmHeader(); vmSide(); vmBeat();
  if (cours) {
    Object.assign(VM.learn, { cours: { id: cours.id, n: cours.n }, lang: cours.lang, level: cours.level }); VM.convLang = cours.lang; vmHeader();
    return vmAsk(tr('Pratiquons la leçon « {title} » en conversation.', { title: cours.titre }), VM.learn.native);
  }
  const hello = { en: 'Hi! Shall we chat a little? How are you today?', es: '¡Hola! ¿Charlamos un poco? ¿Qué tal estás hoy?', de: 'Hallo! Wollen wir ein bisschen plaudern? Wie geht es dir heute?',
    ar: 'مرحبا! هل نتحدث قليلا؟ كيف حالك اليوم؟', it: 'Ciao! Facciamo due chiacchiere? Come stai oggi?', pt: 'Olá! Vamos conversar um pouco? Como você está hoje?', fr: 'Bonjour ! On discute un peu ? Comment vas-tu aujourd\'hui ?' }[VM.learn.lang];
  if (VM.learn.level === 'A0') return vmAsk(tr('Commençons depuis le début : apprends-moi mes premiers mots.'), VM.learn.native);
  if (hello) { VM.replyLang = VM.learn.lang; $('#vmReply').textContent = hello; vmSay(hello, VM.learn.lang); }
}
function parseNotes(content, complete = true) {
  const n = { errors: [], words: [], translations: [] };
  for (const [whole, block] of (content || '').matchAll(/<note>([\s\S]*?)(?:<\/note>|$)/gi)) {
    const lines = block.split('\n');
    if (!complete && !/<\/note>$/i.test(whole)) lines.pop(); // ligne encore en cours d'écriture
    for (let line of lines) {
      line = line.trim().replace(/^[-•*]\s*/, '');
      const m = line.match(/^(ERREUR|ERROR|MOT|WORD|TRAD|TRANSLATION)\s*:\s*(.+)$/i); if (!m) continue;
      const k = m[1].toUpperCase(), body = m[2].trim();
      if (k === 'ERREUR' || k === 'ERROR') { const [said, r = ''] = body.split('=>'); const [fix, why = ''] = r.split('|'); if (fix.trim()) n.errors.push({ said: said.trim(), fix: fix.trim(), why: why.trim() }); }
      else if (k === 'MOT' || k === 'WORD') { const [w, meaning = ''] = body.split('='); if (w.trim()) n.words.push({ word: w.trim(), meaning: meaning.trim() }); }
      else n.translations.push(body);
    }
  }
  return n;
}
function vmNotes(content, final = true) {
  const n = parseNotes(content, final);
  const add = (list, items, key) => { for (const x of items) { const i = list.findIndex((y) => y[key].toLowerCase() === x[key].toLowerCase()); if (i < 0) list.push(x); else list[i] = x; } };
  add(VM.notes.errors, n.errors, 'said'); add(VM.notes.words, n.words, 'word');
  if (n.translations.length) VM.notes.lastTranslation = n.translations.at(-1);
  vmSide();
}
function vmSide() {
  const side = $('#vmSide'); if (!side) return;
  side.hidden = !VM.learn; if (!VM.learn) return;
  const N = VM.notes;
  side.innerHTML = `<div class="vm-side-h"><b>${tr('Corrections')}</b><span class="count">${N.errors.length}</span></div>
    <div class="vm-list">${N.errors.slice().reverse().map((e) => `<div class="vm-corr"><s>${esc(e.said)}</s><span>→ <b>${esc(e.fix)}</b></span>${e.why ? `<small>${esc(e.why)}</small>` : ''}</div>`).join('') || `<p class="sub">${tr('Les corrections apparaissent ici, sans interrompre la conversation.')}</p>`}</div>
    <div class="vm-side-h"><b>${tr('Mots appris')}</b><span class="count">${N.words.length}</span></div>
    <div class="vm-list">${N.words.slice().reverse().map((w) => `<div class="vm-word"><b>${esc(w.word)}</b><span>${esc(w.meaning)}</span></div>`).join('') || `<p class="sub">—</p>`}</div>
    ${N.lastTranslation ? `<div class="vm-side-h"><b>${tr('Traduction')}</b></div><p class="vm-trans">${esc(N.lastTranslation)}</p>` : ''}
    <label class="vm-speed">${tr('Débit de lecture')} <input type="range" id="vmSpeed" min="0.6" max="1.3" step="0.05" value="${VPREF.speed}"></label>
    <div class="vm-side-a"><button class="btn" id="vmTranslate">${icon('globe')}${tr('Traduire')}</button><button class="btn primary" id="vmFinish">${tr('Terminer la séance')}</button></div>`;
  $('#vmSpeed').oninput = (e) => { VPREF.speed = +e.target.value; saveVPref(); };
  $('#vmTranslate').onclick = () => { vmInterrupt(); vmAsk(tr('Traduis ta dernière réponse en {lang}, s\'il te plaît.', { lang: tr(LANG_NAME[I18N.lang] || 'français') }), I18N.lang); };
  $('#vmFinish').onclick = () => vmLearnEnd();
}
async function vmLearnEnd(close = false) {
  const L = VM.learn; if (!L) return;
  vmInterrupt();
  let r = null;
  if (L.bilan) return; L.bilan = true;   // un seul bilan, même si l'on appuie deux fois
  $('#vmSheet').hidden = false; $('#vmSheet').innerHTML = `<div class="vm-card"><p class="sub"><span class="spin"></span> ${tr('Seydam relit ta séance…')}</p></div>`;
  try { r = await api('/api/voice/learn/recap', { json: { conversationId: S.conv?.id, lang: L.lang, native: L.native, level: L.level, started: L.started, ...(L.cours ? { cours: L.cours, startIndex: 1 } : {}) } }); } catch (e) { toast(e.message, { error: true }); }
  VM.learn = null; VM.convLang = vmBaseLang(); vmHeader(); vmSide();
  const sh = $('#vmSheet'); sh.hidden = false;
  sh.innerHTML = `<div class="vm-card recap"><h3>${tr('Récapitulatif de la séance')}</h3>
    <p class="sub">${tr('{lang} · niveau {level} · {n} échanges', { lang: VOICE_LANGS[L.lang], level: L.level, n: r?.turns ?? 0 })}${r?.turns ? ' · ' + tr('enregistré pour la révision') : ''}</p>
    ${recapHTML(r)}
    <div class="vm-card-actions"><button class="btn" id="rcClose">${close ? tr('Fermer') : tr('Continuer en conversation libre')}</button>${L.cours ? `<button class="btn primary" id="rcCours">${tr('Revenir au cours')}</button>` : ''}</div></div>`;
  if (L.cours) $('#rcCours').onclick = () => { sh.hidden = true; stopVoiceMode(); openConv(L.cours.id); };
  if (r?.turns) $$('.vm-corr', sh).forEach((x, i) => {   // phrase mal reconnue : la correction ne compte pas
    const b = document.createElement('button'); b.type = 'button'; b.className = 'btn sm'; b.textContent = tr("J'avais dit autre chose");
    if (L.lang !== 'ar') { const p = document.createElement('button'); p.type = 'button'; p.className = 'btn sm'; p.textContent = tr('Prononcer'); p.onclick = () => Prononciation.ouvrir({ lang: L.lang, phrase: r.errors[i].fix }); x.append(p); }
    x.append(b);
    b.onclick = async () => { b.disabled = true; try { await api(`/api/voice/learn/sessions/${r.id}/retirer`, { json: { said: r.errors[i].said } }); x.remove(); } catch (e) { b.disabled = false; toast(e.message, { error: true }); } };
  });
  $('#rcClose').onclick = () => { sh.hidden = true; if (close) stopVoiceMode(); };
}
function recapHTML(r) {
  const er = r?.errors || [], wd = r?.words || [];
  return `<h4>${tr('Erreurs corrigées')} <span class="count">${er.length}</span></h4>
    ${er.map((e) => `<div class="vm-corr"><s>${esc(e.said)}</s><span>→ <b>${esc(e.fix)}</b></span>${e.why ? `<small>${esc(e.why)}</small>` : ''}</div>`).join('') || `<p class="sub">${tr('Aucune erreur relevée.')}</p>`}
    <h4>${tr('Mots appris')} <span class="count">${wd.length}</span></h4>
    <div class="vm-words">${wd.map((w) => `<span class="vm-word"><b>${esc(w.word)}</b> ${esc(w.meaning)}</span>`).join('') || `<p class="sub">—</p>`}</div>`;
}

// ── Réglages → Voix ──────────────────────────────────────────────────────────
async function renderVoiceSettings(B, s) {
  const vs = localVoices();
  let st = null, sessions = [];
  try { [st, sessions] = await Promise.all([api('/api/voice/tts'), api('/api/voice/learn/sessions')]); } catch {}
  if (currentTab !== 'voice') return;
  const inst = st?.installed || [];
  B.innerHTML = `<h3>${tr('Dictée')}</h3><p class="sub">${tr('Reconnaissance vocale locale avec whisper.cpp : ta voix ne quitte pas ta machine.')}</p>
    <div class="row"><div class="grow"><b>${s.voice?.installed ? tr('Installée') : tr('Non installée')}</b><small>${s.voice?.installed ? tr('Micro : dicter un message (le texte s\'écrit pendant que tu parles). Bouton Conversation : parler à Seydam à voix haute, mains libres.') : tr('Télécharge whisper.cpp (~10 Mo) et un modèle de reconnaissance (~200 à 600 Mo selon ton processeur).')}</small>${jobBar(jobFor('voice'))}</div>
      ${s.voice?.installed ? '' : `<button class="btn primary" id="instVoice">${tr('Installer')}</button>`}</div>
    <div class="field"><label class="sub" style="align-self:center;margin:0">${tr('Langue de la dictée')}</label><select id="voiceLang" style="flex:1">
      ${[...Object.entries(VOICE_LANGS), ...(s.voice?.bambara ? [['bm', 'Bamanankan']] : []), ['auto', tr('Détection automatique (plus lent)')]].map(([v, l]) => `<option value="${v}" ${(s.voice?.lang || 'fr') === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
    <div class="row"><div class="grow"><b>${tr('Dictée en bambara')}</b><small>${tr('Premier jet à relire : environ un mot sur trois est à corriger, et il n\'y a pas de ponctuation. Pour la dictée seulement : Seydam n\'a pas de voix en bambara. Modèle de RobotsMali (CC-BY-4.0).')}</small>${jobBar(jobFor('bambara'))}</div>
      ${s.voice?.bambara ? `<button class="icon-btn" id="bmDel" title="${tr('Supprimer')}">${icon('trash')}</button>` : jobFor('bambara') ? '' : `<button class="btn" id="bmInst">${tr('Installer')} · ${I18N.size(456e6)}</button>`}</div>
    <label class="vt-speed">${tr('Fin de la dictée après un silence de')} <b id="vtDictSilV">${sec(VPREF.dictPause * 1000)}</b><input type="range" id="vtDictSil" min="1" max="20" step="1" value="${VPREF.dictPause}"></label>
    <div class="field"><label class="sub" style="align-self:center;margin:0" for="vtPatience">${tr('En conversation, temps laissé pour réfléchir')}</label><select id="vtPatience" style="flex:1">${[['court', tr('Court : réponses rapides')], ['normal', tr('Normal')], ['long', tr('Long : je prends mon temps')]].map(([v, l]) => `<option value="${v}" ${VPREF.patience === v ? 'selected' : ''}>${l}</option>`).join('')}</select></div>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="vtDictSend" ${VPREF.dictSend ? 'checked' : ''}><i></i></span> ${tr('Envoyer automatiquement le message à la fin de la dictée')}</label>
    <p class="sub">${tr('En conversation, Seydam reconnaît tout seul la langue que tu parles parmi les langues cochées, dès le premier tour, et répond dans cette langue. Il ne change qu\'à coup sûr : un mot étranger isolé ou un nom propre ne le fait pas basculer. Tu peux aussi forcer une langue dans le mode conversation.')}</p>
    <div class="vt-spoken"><span class="sub">${tr('Langues que je parle')}</span>${Object.entries(VOICE_LANGS).map(([k, n]) =>
      `<label class="chk"><input type="checkbox" data-spoken="${k}" ${(VPREF.spoken?.length ? VPREF.spoken : defaultSpoken()).includes(k) ? 'checked' : ''}> ${esc(n)}</label>`).join('')}</div>
    ${window.Appel?.reglageHTML() || ''}
    <h3 style="margin-top:18px">${tr('Voix neuronales')}</h3>
    <p class="sub">${tr('Voix naturelles Piper, calculées sur ton processeur (aucun service en ligne). Une voix par langue, environ 63 Mo chacune. Sans voix neuronale, Seydam utilise les voix du système.')}</p>
    ${jobBar(jobFor('tts'))}
    <div class="vt-list">${(st?.voices || []).map((v) => `<div class="vt-row"><span class="vt-lang">${VOICE_LANGS[v.lang] || v.lang}</span><span class="grow"><b>${esc(v.name)}</b><small>${esc(v.license)} · ${I18N.size(v.mb * 1e6)}</small>${v.lang === 'ar' ? `<small>${v.why ? esc(I18N.err(v.why.code, v.why.vars, v.why.detail)) : tr('Calculée par la carte graphique : elle ne parle que si 7 Go de sa mémoire sont libres.')}</small>` : ''}</span>
      ${v.why && !v.installed ? '' : v.installed ? `<button class="btn" data-tts-test="${v.lang}">${icon('volume')}${tr('Tester')}</button><button class="icon-btn" data-tts-del="${v.lang}" title="${tr('Supprimer')}">${icon('trash')}</button>`
        : `<button class="btn" data-tts-inst="${v.lang}">${tr('Installer')}</button>`}</div>`).join('') || `<p class="sub">${tr('Moteur de voix indisponible.')}</p>`}</div>
    ${inst.length ? '' : `<button class="btn primary" id="ttsInstAll">${tr('Installer les voix français, anglais, espagnol et allemand')}</button>`}
    <h3 style="margin-top:18px">${tr('Lecture')}</h3>
    <label class="vt-speed">${tr('Débit de lecture')} <b id="vtSpeedV">${I18N.number(VPREF.speed)}×</b><input type="range" id="vtSpeed" min="0.6" max="1.4" step="0.05" value="${VPREF.speed}"></label>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="vtBarge" ${VPREF.barge ? 'checked' : ''}><i></i></span> ${tr('Interrompre Seydam en parlant (avec un casque, c\'est encore plus fiable)')}</label>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="vtSounds" ${VPREF.sounds ? 'checked' : ''}><i></i></span> ${tr('Petits sons d\'écoute')}</label>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="autoRead2" ${s.voice?.autoRead ? 'checked' : ''}><i></i></span> ${tr('Lire automatiquement chaque réponse')}</label>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="vtDebug" ${VPREF.debug ? 'checked' : ''}><i></i></span> ${tr('Afficher les latences de la voix (débogage)')}</label>
    <div class="field"><label class="sub" style="align-self:center;margin:0">${tr('Voix du système (repli)')}</label><select id="ttsVoice" style="flex:1">${vs.map((v) => `<option ${v.name === S.gen.ttsVoice ? 'selected' : ''}>${esc(v.name)}</option>`).join('') || `<option>${tr('Aucune voix locale trouvée')}</option>`}</select></div>
    <h3 style="margin-top:18px">${tr('Apprendre une langue')}</h3>
    <button class="btn" id="vtProno">${icon('mic')} ${tr('Travailler ma prononciation')}</button>
    <p class="sub">${tr('Dans le mode conversation, « Apprendre une langue » : Seydam converse à ton niveau, corrige tes erreurs à l\'écrit et enregistre un récapitulatif à la fin de chaque séance.')}</p>
    <div class="vt-sessions">${sessions.slice(0, 12).map((x) => `<details class="vt-session"><summary><b>${VOICE_LANGS[x.lang] || x.lang} ${esc(x.level)}</b><span>${new Date(x.ts * 1000).toLocaleString(I18N.lang)}</span><span class="sub">${tr('{e} erreurs · {w} mots', { e: x.errors.length, w: x.words.length })}</span></summary>${recapHTML(x)}
      <div class="vm-card-actions"><button class="icon-btn" data-ln-del="${x.id}" title="${tr('Supprimer')}">${icon('trash')}</button></div></details>`).join('') || `<p class="sub">${tr('Aucune séance pour le moment.')}</p>`}</div>`;
  B.onclick = async (e) => {
    const t = e.target.closest('button'); if (!t) return;
    if (t.id === 'instVoice') { await api('/api/voice/install', { json: {} }); toast(tr('Installation de la dictée…')); refreshStatus(); setTimeout(renderTab, 500); }
    if (t.id === 'bmInst') { await api('/api/voice/bambara/installer', { json: {} }).catch((er) => toast(er.message, { error: true })); refreshStatus(); setTimeout(renderTab, 500); }
    if (t.id === 'bmDel') { await api('/api/voice/bambara', { method: 'DELETE' }).catch((er) => toast(er.message, { error: true })); DICT.lastLang = null; await refreshStatus(); renderTab(); }
    if (t.id === 'vtProno') return Prononciation.ouvrir({});
    if (t.id === 'ttsInstAll' || t.dataset.ttsInst) {
      await api('/api/voice/tts/install', { json: { langs: t.dataset.ttsInst ? [t.dataset.ttsInst] : ['fr', 'en', 'es', 'de'] } }).catch((er) => toast(er.message, { error: true }));
      toast(tr('Installation des voix…')); refreshStatus(); setTimeout(renderTab, 500);
    }
    if (t.dataset.ttsTest) {
      const hello = { fr: 'Bonjour, je suis Seydam. Je parle avec une voix calculée sur ton ordinateur.', en: 'Hello, I am Seydam. This voice runs entirely on your computer.',
        es: 'Hola, soy Seydam. Esta voz funciona en tu ordenador.', de: 'Hallo, ich bin Seydam. Diese Stimme läuft auf deinem Computer.',
        it: 'Ciao, sono Seydam. Questa voce funziona sul tuo computer.', pt: 'Olá, eu sou o Seydam. Esta voz funciona no seu computador.', ar: 'مرحبا، أنا سيدام. هذا الصوت يعمل بالكامل على حاسوبك.' }[t.dataset.ttsTest];
      Player.stop(); Player.enqueue(hello, t.dataset.ttsTest);
    }
    if (t.dataset.ttsDel) { await api('/api/voice/tts/' + t.dataset.ttsDel, { method: 'DELETE' }); refreshStatus(); renderTab(); }
    if (t.dataset.lnDel) { await api('/api/voice/learn/sessions/' + t.dataset.lnDel, { method: 'DELETE' }); renderTab(); }
  };
  $('#ttsVoice').onchange = (e) => { S.gen.ttsVoice = e.target.value; saveGen(); };
  $('#voiceLang').onchange = (e) => { DICT.lastLang = null; return api('/api/settings', { method: 'PUT', json: { voiceLang: e.target.value } }).then(refreshStatus).then(() => toast(tr('Langue de dictée enregistrée'))); };
  $('#autoRead2').onchange = (e) => api('/api/settings', { method: 'PUT', json: { autoRead: e.target.checked } }).then(refreshStatus);
  $('#vtSpeed').oninput = (e) => { VPREF.speed = +e.target.value; saveVPref(); $('#vtSpeedV').textContent = I18N.number(VPREF.speed) + '×'; };
  $('#vtBarge').onchange = (e) => { VPREF.barge = e.target.checked; saveVPref(); };
  B.querySelectorAll('[data-spoken]').forEach((c) => { c.onchange = () => {
    VPREF.spoken = [...B.querySelectorAll('[data-spoken]:checked')].map((x) => x.dataset.spoken); saveVPref();
  }; });
  $('#vtSounds').onchange = (e) => { VPREF.sounds = e.target.checked; saveVPref(); };
  $('#vtDebug').onchange = (e) => { VPREF.debug = e.target.checked; saveVPref(); };
  $('#vtDictSend').onchange = (e) => { VPREF.dictSend = e.target.checked; saveVPref(); };
  $('#vtDictSil').oninput = (e) => { VPREF.dictPause = +e.target.value; saveVPref(); $('#vtDictSilV').textContent = sec(VPREF.dictPause * 1000); };
  $('#vtPatience').onchange = (e) => { VPREF.patience = e.target.value; saveVPref(); };
}
speechSynthesis.onvoiceschanged = () => { if (currentTab === 'voice' && !$('#settings').hidden) renderTab(); };
window.addEventListener('seydam:lang', () => { if (VM.on) { const keep = { said: $('#vmSaid')?.textContent, reply: $('#vmReply')?.textContent }; vmRender(); vmState(VM.phase); $('#vmSaid').textContent = keep.said || ''; $('#vmReply').textContent = keep.reply || ''; } });

// ── Accroches pour app.js ────────────────────────────────────────────────────
window.Voice = {
  /** leçon d'un cours de langue pratiquée en conversation : {id, n, titre, lang, level} */
  async pratiquer(cours) { if (!VM.on) await startVoiceMode(); if (VM.on) vmLearnStart(null, cours); },
  /** réglages ajoutés à /api/chat pendant le mode conversation */
  chatSettings: () => ({ voiceLang: VM.learn ? VM.learn.lang : VM.turnLang, voiceLangFixed: !VM.learn, maxTokens: VM.learn ? 700 : 400,
    ...(VM.learn ? { learn: { lang: VM.learn.lang, level: VM.learn.level, native: VM.learn.native, review: VM.learn.review || undefined, cours: VM.learn.cours } } : {}) }),
  /** retire les notes d'apprentissage du texte affiché ou lu */
  stripNotes: (s) => (s || '').replace(/<note>[\s\S]*?(<\/note>|$)/gi, ''),
  /** notes d'apprentissage d'un message, affichées sous la réponse */
  notesHTML(content) {
    if (!/<note>/i.test(content || '')) return '';
    const n = parseNotes(content);
    if (!n.errors.length && !n.words.length && !n.translations.length) return '';
    return `<div class="learn-notes">${n.errors.map((e) => `<div class="vm-corr"><s>${esc(e.said)}</s><span>→ <b>${esc(e.fix)}</b></span>${e.why ? `<small>${esc(e.why)}</small>` : ''}</div>`).join('')}
      ${n.words.map((w) => `<span class="vm-word"><b>${esc(w.word)}</b> ${esc(w.meaning)}</span>`).join('')}${n.translations.map((x) => `<p class="vm-trans">${esc(x)}</p>`).join('')}</div>`;
  },
  renderSettings: renderVoiceSettings,
  /** essais sans micro : joue un WAV (ArrayBuffer) comme si l'utilisateur venait de parler */
  async feedAudio(buf, { silence = 1.2 } = {}) {
    if (!VM.on) await startVoiceMode();
    if (!VM.ac) { VM.ac = new AudioContext(); VM.feed = true; }
    const ab = await VM.ac.decodeAudioData(buf.slice(0));
    const src = VM.ac.createBufferSource(); src.buffer = ab;
    if (!VM.feed) throw new Error('feedAudio : micro actif');
    vmMicGraph(src);
    const t0 = performance.now(); src.start();
    await sleep(ab.duration * 1000 + silence * 1000);   // le son passe en temps réel, puis un silence
    return { lat: VM.lat, lang: VM.turnLang, text: VM.log.at(-1)?.text, ms: performance.now() - t0 };
  },
  /** essais sans micro : dicte un WAV (ArrayBuffer) dans la zone de saisie, puis attend la fin de la dictée */
  async feedDictation(buf, { silence = 2 } = {}) {
    if (DICT.on) throw new Error('feedDictation : dictée déjà en cours');
    const ac = new AudioContext(), ab = await ac.decodeAudioData(buf.slice(0));
    const src = ac.createBufferSource(); src.buffer = ab;
    await dictStart(src); src.start();
    await sleep(ab.duration * 1000 + silence * 1000);
    for (let i = 0; i < 100 && DICT.on; i++) await sleep(50);
    ac.close();
    return { lat: DICT.lat, text: $('#input').value };
  },
  /** écoute une phrase et rend son texte ('' : rien entendu, ou arrêt) */
  dicter: ({ src = null, ...opt }) => new Promise((fin) => dictStart(src, { ...opt, fin })),
  dicterFin: () => dictFinish('click'),
  dicterArret: () => { if (DICT.opt) { DICT.opt.voir = null; dictClose(); } },
  speak: (t) => { if (Player.busy) Player.stop(); speak(t); },
  splitSentences, detectLang, Player, VM, DICT,
};
