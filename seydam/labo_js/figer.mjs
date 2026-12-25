// Seydam AI — Premier démarrage d'une machine virtuelle : la prépare, puis écrit sa mémoire. Lancé par virtuelles.py, sans réseau.
// Arguments : dossier, mémoire (Mo), fichier à écrire. Entrée : liste JSON de commandes, chacune doit réussir.
import { pathToFileURL } from 'node:url';

const [dossier, memoire, sortie] = Deno.args;
const { V86 } = await import(pathToFileURL(`${dossier}/libv86.mjs`).href);
const lire = (n) => ({ buffer: Deno.readFileSync(`${dossier}/${n}`).buffer });
const commandes = JSON.parse(new TextDecoder().decode(await new Response(Deno.stdin.readable).arrayBuffer()));
const wasm = Deno.readFileSync(`${dossier}/v86.wasm`);
const m = new V86({
  wasm_fn: async (env) => (await WebAssembly.instantiate(wasm, env)).instance.exports,
  bios: lire('seabios.bin'), vga_bios: lire('vgabios.bin'), bzimage: lire('noyau'), initrd: lire('systeme'), memory_size: memoire * 1048576, vga_memory_size: 1048576,
  cmdline: 'console=ttyS0 quiet loglevel=1 tsc=reliable mitigations=off random.trust_cpu=on rdinit=/init', autostart: true, net_device: { type: 'virtio' }, disable_speaker: true, uart1: true,
});
let recu = '';
m.add_listener('serial1-output-byte', (b) => { recu += String.fromCharCode(b); });
const attendre = (rx, s) => new Promise((ok, ko) => {
  const fin = Date.now() + s * 1000, i = setInterval(() => {
    const r = rx.exec(recu);
    if (r) { clearInterval(i); recu = ''; ok(r); } else if (Date.now() > fin) { clearInterval(i); ko(new Error('sans réponse : ' + recu.slice(-600))); }
  }, 20);
});
try {
  await attendre(/PRETE/, 120);
  for (const c of commandes) {
    for (const o of new TextEncoder().encode(c + '\n')) m.bus.send('serial1-input', o);
    const r = await attendre(/^([\s\S]*?)FIN(\d+)\r?\n/, 600);
    if (r[2] !== '0') throw new Error(`« ${c.slice(0, 80)} » : ${r[1].slice(-600)}`);
  }
  await attendre(/$/, 1); await new Promise((r) => setTimeout(r, 1500));      // le calme revenu, la mémoire est figée
  await m.stop();
  Deno.writeFileSync(sortie, new Uint8Array(await m.save_state()));
  Deno.exit(0);
} catch (e) { console.error(e.message); Deno.exit(1); }
