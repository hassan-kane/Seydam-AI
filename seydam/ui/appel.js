// Seydam AI — « Dis Seydam » : le micro reste ouvert tant que la page est ouverte, et l'assistant s'ouvre quand on l'appelle.
// Désactivé par défaut, réglé par appareil. Chaque bout de phrase est écouté sur l'ordinateur de Seydam (seydam/appel.py), qui répond
// seulement « appelé » ou « pas appelé » : rien n'est gardé, et les paroles d'une conversation ne reviennent jamais jusqu'ici.
(() => {
  const CLE = 'seydam.appel', PAUSE = 0.6, MIN = 0.35, ENVOI = 6, LONG = 9;      // secondes
  const A = { flux: null, ac: null, proc: null, lacher: null, suite: 0, bat: 0, sol: 0.004, U: null, avant: [], envoi: false, attend: false };
  const voulu = () => localStorage.getItem(CLE) === '1';
  const possible = () => !!S.status?.voice?.installed && !!navigator.mediaDevices?.getUserMedia && ['voix', 'assistant'].every((f) => window.Fonctions?.active(f) ?? true);
  // le micro sert à autre chose, ou Seydam parle : on n'écoute pas l'appel
  const occupe = () => Voice.DICT.on || Voice.VM.on || Voice.Player.busy || $('#assistant')?.hidden === false || window.Examen?.enCours() || $('#prDialog')?.open;

  function temoin() {
    const on = !!A.flux; document.body.classList.toggle('appel-on', on);
    const b = $('#asBtn'); if (b) b.title = on ? tr('Seydam attend que tu dises « {nom} »', { nom: formule() }) : tr('Assistant vocal (Ctrl+Maj+Espace)');
  }
  const formule = () => (I18N.lang === 'fr' ? 'Dis Seydam' : 'Hey Seydam');

  function son(brut) {
    const taux = A.ac.sampleRate, d = brut.length / taux; let s = 0; for (const v of brut) s += v * v;
    const fort = Math.sqrt(s / brut.length);
    if (occupe()) { A.U = null; A.avant = []; return; }
    const seuil = Math.max(0.009, A.sol * 3), U = A.U;
    if (!U) {
      A.sol = Math.min(0.05, A.sol * 0.97 + fort * 0.03);
      A.avant.push(new Float32Array(brut)); if (A.avant.length * d > 0.35) A.avant.shift();
      if (fort > seuil) A.U = { morceaux: A.avant, parle: d, silence: 0, total: d, limite: seuil * 0.7 }, A.avant = [];
      return;
    }
    U.total += d;
    if (U.total <= ENVOI) U.morceaux.push(new Float32Array(brut));     // l'appel est au début : la suite d'un long discours n'est pas envoyée
    if (fort > U.limite) { U.parle += d; U.silence = 0; } else U.silence += d;
    if (U.silence < PAUSE && U.total < LONG) return;
    if (U.total >= LONG && U.silence < PAUSE) { A.sol = Math.min(0.05, Math.max(A.sol, fort / 3)); }    // bruit continu : le seuil monte
    A.U = null; if (U.parle >= MIN) verifier(U.morceaux, taux);
  }
  async function verifier(morceaux, taux) {
    if (A.envoi) return;
    const wav = encodeWav(morceaux, taux); if (!wav) return;
    A.envoi = true;
    try {
      const r = await fetch('/api/voice/appel?lang=' + (I18N.lang === 'fr' ? 'fr' : 'en') + '&ui=' + I18N.lang, { method: 'POST', headers: { 'Content-Type': 'audio/wav' }, body: wav });
      const j = r.ok ? await r.json() : null;
      if (j?.appel && A.flux && !occupe()) Assistant.appele(j.reste);
    } catch { /* hors ligne : l'appel suivant réessaiera */ } finally { A.envoi = false; }
  }

  async function demarrer() {
    if (A.flux || A.attend || !voulu() || !possible()) return;
    A.attend = true; const tour = ++A.suite;
    try {
      // une seule fenêtre écoute à la fois ; la suivante prend le relais quand celle-ci se ferme
      if (navigator.locks) await new Promise((pris) => { navigator.locks.request(CLE, () => new Promise((lacher) => { if (tour !== A.suite) return lacher(); A.lacher = lacher; pris(); })).catch(pris); });
      if (tour !== A.suite) return;
      const flux = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1, echoCancellation: true, noiseSuppression: true, autoGainControl: true } });
      if (tour !== A.suite) return flux.getTracks().forEach((t) => t.stop());
      A.flux = flux; A.ac = new AudioContext();
      A.proc = micGraph(A.ac, A.ac.createMediaStreamSource(flux), son);
      flux.getTracks()[0].onended = () => arreter();
      if (A.ac.state === 'suspended') document.addEventListener('pointerdown', () => A.ac?.resume(), { once: true });      // le navigateur attend un geste
      battre();
    } catch (e) {
      if (tour === A.suite) { arreter(); localStorage.removeItem(CLE); toast(tr('Micro inaccessible : {error}', { error: e.message }), { error: true }); }
    } finally { if (tour === A.suite) A.attend = false; temoin(); }
  }
  function battre() { if (!A.flux) return; api('/api/voice/session', { json: { open: true, dictation: true } }).catch(() => {}); clearTimeout(A.bat); A.bat = setTimeout(battre, 25000); }
  function arreter() {
    A.suite++; A.attend = false; clearTimeout(A.bat); A.U = null; A.avant = [];
    if (A.proc) { A.proc.onaudioprocess = null; A.proc.disconnect(); A.proc = null; }
    A.flux?.getTracks().forEach((t) => { t.onended = null; t.stop(); }); A.flux = null; A.ac?.close(); A.ac = null;
    A.lacher?.(); A.lacher = null; temoin();
  }
  const regler = (on) => { if (on) localStorage.setItem(CLE, '1'); else localStorage.removeItem(CLE); arreter(); return on ? demarrer() : undefined; };
  const sync = () => (voulu() && possible() ? demarrer() : A.flux && arreter());

  const reglageHTML = () => (possible() ? `<h3 style="margin-top:18px">${tr("Appeler l'assistant par son nom")}</h3>
    <label class="switch-row"><span class="switch"><input type="checkbox" id="vtAppel" ${voulu() ? 'checked' : ''}><i></i></span> ${tr('Répondre quand je dis « {nom} »', { nom: formule() })}</label>
    <p class="sub">${tr("Le micro de cet appareil reste ouvert tant que cette page est ouverte, même derrière une autre fenêtre. Le son est écouté sur l'ordinateur de Seydam, puis effacé aussitôt : rien n'est gardé ni envoyé ailleurs.")}</p>` : '');
  document.addEventListener('change', (e) => { if (e.target.id === 'vtAppel') regler(e.target.checked).then?.(() => { e.target.checked = voulu(); }); });
  window.addEventListener('seydam:lang', temoin);
  window.addEventListener('pagehide', arreter); window.addEventListener('pageshow', (e) => { if (e.persisted) sync(); });

  window.Appel = { reglageHTML, regler, sync, arreter, son, A };
  const _refresh = refreshStatus;
  refreshStatus = async function () { try { await _refresh(); } finally { sync(); } };      // dictée installée, fonction coupée…
  sync();
})();
