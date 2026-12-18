// Seydam AI — application installable. Ne garde RIEN en cache (ni page, ni conversation) : il affiche seulement une page
// claire quand l'ordinateur qui fait tourner Seydam ne répond pas.
const TEXTES = {
  fr: ['Seydam ne répond pas', "Vérifie que l'ordinateur est allumé, que Seydam est lancé et que ce téléphone est sur le même réseau.", 'Réessayer'],
  en: ['Seydam is not responding', 'Check that the computer is on, that Seydam is running and that this phone is on the same network.', 'Try again'],
  de: ['Seydam antwortet nicht', 'Prüfe, ob der Computer eingeschaltet ist, Seydam läuft und dieses Telefon im selben Netzwerk ist.', 'Erneut versuchen'],
};
self.addEventListener('install', () => self.skipWaiting());
self.addEventListener('activate', (e) => e.waitUntil(self.clients.claim()));
self.addEventListener('fetch', (e) => {
  if (e.request.mode !== 'navigate') return;
  e.respondWith(fetch(e.request).catch(() => {
    const l = (self.navigator.language || 'fr').slice(0, 2), t = TEXTES[l] || TEXTES.en;
    return new Response(`<!doctype html><html lang="${TEXTES[l] ? l : 'en'}"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="color-scheme" content="light dark">
<title>Seydam AI</title><body style="font:16px/1.5 system-ui;display:grid;place-content:center;min-height:90vh;padding:24px;text-align:center"><h1 style="font-size:22px">${t[0]}</h1><p>${t[1]}</p><p><a href="/">${t[2]}</a></p></body></html>`,
      { status: 503, headers: { 'Content-Type': 'text/html; charset=utf-8' } });
  }));
});
