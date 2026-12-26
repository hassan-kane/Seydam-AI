// Clés d'accès (WebAuthn) : conversions JSON ⇄ objets du navigateur. Utilisé par la page de connexion et par Réglages → Compte.
(function () {
  const b64u = {
    toBuf: (s) => { s = s.replace(/-/g, '+').replace(/_/g, '/'); s += '='.repeat((4 - s.length % 4) % 4); return Uint8Array.from(atob(s), (c) => c.charCodeAt(0)).buffer; },
    fromBuf: (b) => btoa(String.fromCharCode(...new Uint8Array(b))).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, ''),
  };
  const supported = () => !!(window.PublicKeyCredential && navigator.credentials && window.isSecureContext);
  function creationOptions(o) {
    if (PublicKeyCredential.parseCreationOptionsFromJSON) return PublicKeyCredential.parseCreationOptionsFromJSON(o);
    return { ...o, challenge: b64u.toBuf(o.challenge), user: { ...o.user, id: b64u.toBuf(o.user.id) },
      excludeCredentials: (o.excludeCredentials || []).map((c) => ({ ...c, id: b64u.toBuf(c.id) })) };
  }
  function requestOptions(o) {
    if (PublicKeyCredential.parseRequestOptionsFromJSON) return PublicKeyCredential.parseRequestOptionsFromJSON(o);
    return { ...o, challenge: b64u.toBuf(o.challenge), allowCredentials: (o.allowCredentials || []).map((c) => ({ ...c, id: b64u.toBuf(c.id) })) };
  }
  function toJSON(c) {
    if (c.toJSON) { try { return c.toJSON(); } catch { /* repli manuel */ } }
    const r = c.response, out = { id: c.id, rawId: b64u.fromBuf(c.rawId), type: c.type, clientExtensionResults: c.getClientExtensionResults?.() || {},
      authenticatorAttachment: c.authenticatorAttachment || undefined, response: { clientDataJSON: b64u.fromBuf(r.clientDataJSON) } };
    if (r.attestationObject) { out.response.attestationObject = b64u.fromBuf(r.attestationObject); out.response.transports = r.getTransports?.() || []; }
    if (r.authenticatorData) { out.response.authenticatorData = b64u.fromBuf(r.authenticatorData); out.response.signature = b64u.fromBuf(r.signature);
      out.response.userHandle = r.userHandle ? b64u.fromBuf(r.userHandle) : null; }
    return out;
  }
  async function post(url, body) {
    const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error((d.code && window.I18N && I18N.err(d.msgCode || d.code, d.vars, d.detail)) || d.detail || r.statusText);
    return d;
  }
  const friendly = (e) => /certificat|TLS/i.test(e?.message || '') ? tr("Cet appareil ne reconnaît pas encore le certificat de Seydam : reprends l'étape 2, puis rouvre la page.") : e?.name === 'NotAllowedError' ? tr('Opération annulée ou délai dépassé.') : e?.name === 'InvalidStateError' ? tr('Cet appareil est déjà enrôlé.') : (e?.message || String(e));
  async function register(name) {
    const opts = await post('/api/auth/passkey/register/options');
    let cred; try { cred = await navigator.credentials.create({ publicKey: creationOptions(opts) }); } catch (e) { throw new Error(friendly(e)); }
    return post('/api/auth/passkey/register/verify', { credential: toJSON(cred), name });
  }
  async function login() {
    const { ceremony, options } = await post('/api/auth/passkey/login/options');
    let cred; try { cred = await navigator.credentials.get({ publicKey: requestOptions(options) }); } catch (e) { throw new Error(friendly(e)); }
    return post('/api/auth/passkey/login/verify', { ceremony, credential: toJSON(cred) });
  }
  window.SeydamPasskey = { supported, register, login };
})();
