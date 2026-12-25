// Seydam AI — Une machine virtuelle dans son propre fil (émulateur v86, licence BSD). Elle repart d'une mémoire figée préparée par virtuelles.py.
// Sa carte réseau ne parle qu'à la page (virtuelles.js), qui relie les machines du même exercice entre elles : pas d'Internet, pas de réseau de la maison.
let m = null, sortie = [], minuteur = null, ligne = '';
const dec = new TextDecoder(), enc = new TextEncoder();
const vider = () => { minuteur = null; if (sortie.length) { const b = Uint8Array.from(sortie); sortie = []; postMessage({ t: 'ecran', b }, [b.buffer]); } };

async function demarrer({ memoire, etat }) {
  importScripts('/api/labo/virtuelles/fichier/libv86.js');
  const r = await fetch(etat); if (!r.ok) throw new Error('etat ' + r.status);
  const fige = await new Response(r.body.pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
  m = new V86({ wasm_path: '/api/labo/virtuelles/fichier/v86.wasm', memory_size: memoire * 1048576, vga_memory_size: 1048576, initial_state: { buffer: fige }, autostart: true, net_device: { type: 'virtio' }, disable_speaker: true, uart1: true });
  m.add_listener('serial0-output-byte', (b) => { sortie.push(b); if (sortie.length > 4096) { clearTimeout(minuteur); vider(); } else minuteur ??= setTimeout(vider, 12); });
  m.add_listener('serial1-output-byte', (b) => { if (b === 10) { postMessage({ t: 'labo', l: dec.decode(Uint8Array.from(ligne, (c) => c.charCodeAt(0))).replace(/\r$/, '') }); ligne = ''; } else ligne += String.fromCharCode(b); });
  m.add_listener('net0-send', (p) => { const b = p.slice(); postMessage({ t: 'reseau', b }, [b.buffer]); });
  m.add_listener('emulator-ready', () => postMessage({ t: 'prete' }));
}

const ecrire = (port, x) => { for (const o of enc.encode(x)) m.bus.send(`serial${port}-input`, o); };
onmessage = ({ data: d }) => {
  if (d.t === 'demarrer') demarrer(d).catch((e) => postMessage({ t: 'panne', m: String(e?.message || e) }));
  else if (!m) return;
  else if (d.t === 'clavier') ecrire(0, d.x);
  else if (d.t === 'labo') ecrire(1, d.x + '\n');
  else if (d.t === 'reseau') m.bus.send('net0-receive', d.b);
};
onunhandledrejection = (e) => postMessage({ t: 'panne', m: String(e.reason?.message || e.reason) });
