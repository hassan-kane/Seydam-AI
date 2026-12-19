// Seydam AI — application installable. Ne garde RIEN en cache (ni page, ni conversation) : il affiche seulement une page
// claire quand l'ordinateur qui fait tourner Seydam ne répond pas.
// logo dans la page elle-même : quand elle s'affiche, le serveur ne répond pas
const LOGO = '<svg width="72" height="72" style="margin:0 auto" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64" role="img" aria-label="Seydam AI"><rect width="64" height="64" rx="18" fill="#F5A623"/><circle cx="32" cy="32" r="19" fill="none" stroke="#5B6CC4" stroke-width="2.2"/><g stroke="#1B1A2E" stroke-width="3.6" stroke-linecap="round"><path d="M32 32L32.00 13.00"/><path d="M32 32L15.55 22.50"/><path d="M32 32L48.45 22.50"/></g><g fill="#1B1A2E"><circle cx="32.00" cy="13.00" r="4.6"/><circle cx="15.55" cy="22.50" r="4.6"/><circle cx="48.45" cy="22.50" r="4.6"/></g><circle cx="32" cy="32" r="7" fill="#1B1A2E"/></svg>';
const TEXTES = {
  fr: ['Seydam ne répond pas', "Vérifie que l'ordinateur est allumé, que Seydam est lancé et que ce téléphone est sur le même réseau.", 'Réessayer'],
  en: ['Seydam is not responding', 'Check that the computer is on, that Seydam is running and that this phone is on the same network.', 'Try again'],
  de: ['Seydam antwortet nicht', 'Prüfe, ob der Computer eingeschaltet ist, Seydam läuft und dieses Telefon im selben Netzwerk ist.', 'Erneut versuchen'],
  ar: ['Seydam لا يستجيب', 'تأكد من أن الحاسوب مشغّل، وأن Seydam يعمل، وأن هذا الهاتف متصل بالشبكة نفسها.', 'إعادة المحاولة'],
};
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => {
    const l = (self.navigator.language || 'fr').slice(0, 2), t = TEXTES[l] || TEXTES.en;
    return new Response(`<!doctype html><html lang="${TEXTES[l] ? l : 'en'}" dir="${l === 'ar' ? 'rtl' : 'ltr'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">
<title>Seydam AI</title><body style="font:16px/1.5 system-ui;display:grid;place-content:center;min-height:90vh;padding:24px;text-align:center">${LOGO}<h1 style="font-size:22px">${t[0]}</h1><p>${t[1]}</p><p><a href="/">${t[2]}</a></p></body></html>`,
      { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }));
});
