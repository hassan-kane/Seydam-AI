// Laboratoire : exécute UN essai puis s'arrête. Lancé par seydam/labo.py dans Deno sans aucun droit (ni réseau, ni écriture, ni
// programme), sauf la lecture du dossier des langages. Entrée : un JSON sur l'entrée standard. Sortie : un objet JSON par ligne.
import * as fs from 'node:fs'; import * as path from 'node:path'; import * as url from 'node:url'; import * as crypto from 'node:crypto'; import * as mod from 'node:module'; import * as zlib from 'node:zlib';
import { figures, fonctions } from './octave.mjs';

const RACINE = Deno.args[0], ici = (p) => RACINE + '/' + p, lien = (p) => url.pathToFileURL(ici(p)).href, octets = (p) => Deno.readFileSync(ici(p));
const enc = new TextEncoder(), dec = new TextDecoder();
function dire(o) { const b = enc.encode(JSON.stringify(o) + '\n'); for (let n = 0; n < b.length;) n += Deno.stdout.writeSync(b.subarray(n)); }
const out = (x) => dire({ t: 'out', x: String(x) }), err = (x) => dire({ t: 'err', x: String(x) });
const b64 = (u) => { let s = ''; for (let i = 0; i < u.length; i += 32768) s += String.fromCharCode(...u.subarray(i, i + 32768)); return btoa(s); };
const deb64 = (s) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const SVG = 'image/svg+xml', image = (mime, u) => dire({ t: 'image', mime, data: typeof u === 'string' ? b64(enc.encode(u)) : b64(u) });
const fichier = (nom, u) => dire({ t: 'fichier', nom, data: b64(u) });
const vers = (f) => (...a) => f(a.map((x) => (typeof x === 'string' ? x : Deno.inspect(x, { depth: 6, colors: false }))).join(' ').replace(/\n$/, ''));
/** bibliothèque au format CommonJS, avec les seuls modules internes utiles (soumis aux mêmes interdictions) */
function commun(p) {
  const N = { fs, path, url, crypto, module: mod }, f = path.resolve(ici(p)), m = { exports: {} };
  new Function('module', 'exports', 'require', '__filename', '__dirname', Deno.readTextFileSync(f))(m, m.exports, (n) => { const x = N[n.replace('node:', '')]; if (!x) throw Error('module ' + n); return x.default ?? x; }, f, path.dirname(f));
  return m.exports;
}

/** reçoit des morceaux de texte ou d'octets, rend des lignes entières ; `fin` donne la dernière, sans retour */
function lignes(f) {
  const d = new TextDecoder(); let t = '';
  return { lire: (u) => { t += typeof u === 'string' ? u : d.decode(u, { stream: true }); const i = t.lastIndexOf('\n'); if (i >= 0) { f(t.slice(0, i)); t = t.slice(i + 1); } }, fin: () => { if (t) f(t); t = ''; } };
}
const wasm = (p) => new Response(octets(p), { headers: { 'content-type': 'application/wasm' } });
const muette = async (f) => { const g = console.log; console.log = () => {}; try { return await f(); } finally { console.log = g; } };

const LANGUES = {
  async python(D) {
    const { loadPyodide } = await import(lien('python/pyodide.mjs'));
    const lignes = (D.entree || '').split('\n'); let i = 0;
    const p = await loadPyodide({ indexURL: ici('python/'), env: { MPLBACKEND: 'AGG', HOME: '/home/pyodide' }, stdout: out, stderr: err, stdin: () => (i < lignes.length ? lignes[i++] : null) });
    for (const f of D.fichiers) p.FS.writeFile('/home/pyodide/' + f.nom, deb64(f.data));
    const sql = D.langue === 'sql', muet = { messageCallback() {}, errorCallback() {} };
    await p.loadPackagesFromImports(sql ? 'import sqlite3' : D.code, muet);
    p.registerJsModule('_seydam', { table: (c, l, n) => dire({ t: 'table', cols: JSON.parse(c), lignes: JSON.parse(l), total: n }), latex: (x) => dire({ t: 'latex', x }), out, image: (d) => dire({ t: 'image', mime: 'image/png', data: d }) });
    p.globals.set('_code', D.code);
    await p.runPythonAsync(sql ? PY_SQL : PY_ESSAI);
    const donnes = new Map(D.fichiers.map((f) => [f.nom, f.data]));
    for (const n of p.FS.readdir('/home/pyodide')) {
      if (n.startsWith('.')) continue; const st = p.FS.stat('/home/pyodide/' + n); if (p.FS.isDir(st.mode)) continue;
      const u = p.FS.readFile('/home/pyodide/' + n); if (donnes.get(n) !== b64(u)) fichier(n, u);
    }
    return p.globals.get('_ok');
  },
  sql: (D) => LANGUES.python(D),
  async r(D) {
    const { WebR } = await import(lien('r/dist/webr.mjs'));
    const w = new WebR({ baseUrl: ici('r/dist/'), interactive: false }); await w.init();
    for (const f of D.fichiers) await w.FS.writeFile('/home/web_user/' + f.nom, deb64(f.data));
    const s = await new w.Shelter(), dessins = async () => { for (const n of Object.keys((await w.FS.lookupPath('/tmp/dessins')).contents || {}).sort()) image(SVG, dec.decode(await w.FS.readFile('/tmp/dessins/' + n))); };
    await w.evalRVoid('dir.create("/tmp/dessins"); options(device=function(...) svg("/tmp/dessins/g%03d.svg", width=7, height=4.6, onefile=FALSE), width=100, warn=1)');
    let ok = true;
    try {
      const r = await s.captureR(D.code, { withAutoprint: true, captureGraphics: false, captureConditions: false });
      for (const o of r.output) { if (o.type === 'stderr' && /^Error( in |:)/.test(o.data)) ok = false; (o.type === 'stderr' ? err : out)(o.data); }
    } catch (e) { ok = false; err(String(e.message ?? e)); }
    await w.evalRVoid('graphics.off()'); await dessins().catch(() => {});
    return ok;
  },
  async ruby(D) {
    const m = commun('ruby/dist/browser.umd.js'), { vm } = await m.DefaultRubyVM(await WebAssembly.compile(octets('ruby/dist/ruby+stdlib.wasm')));
    try { vm.eval(D.code + '\n$stdout.flush'); return true; } catch (e) { try { vm.eval('$stdout.flush'); } catch { /* déjà arrêté */ } err(String(e.message ?? e)); return false; }
  },
  async lua(D) {
    const m = commun('lua/dist/index.js'), f = path.resolve(ici('lua/dist/glue.wasm'));
    const L = await new m.LuaFactory(f).createEngine();
    try { await L.doString(D.code); return true; } catch (e) { err(String(e.message ?? e)); return false; }
  },
  async prolog(D) {
    const g = commun('prolog/dist/swipl/swipl-bundle.js'), S = await (g.default || g)({ arguments: ['-q'], print: out, printErr: err });
    const questions = [], code = D.code.replace(/^[ \t]*\?-\s*([\s\S]*?)\.[ \t]*(?:%.*)?$/gm, (_, q) => { questions.push(q); return ''; });
    let ok = true; const montre = (v) => (v && typeof v === 'object' && v.$tag ? S.prolog.toString?.(v) ?? JSON.stringify(v) : typeof v === 'object' ? JSON.stringify(v) : String(v));
    try { await S.prolog.load_string(code, 'essai.pl'); } catch (e) { err(String(e.message ?? e)); ok = false; }
    for (const q of questions) {
      out('?- ' + q + '.');
      try {
        const it = S.prolog.query(q); let n = 0;
        for (let r = it.next(); r.value; r = it.next()) {
          const v = Object.entries(r.value).filter(([k]) => !/^(\$tag|success|_.*)$/.test(k));
          if (r.value.success === false) break;
          out('   ' + (v.map(([k, x]) => `${k} = ${montre(x)}`).join(', ') || 'true')); n++;
          if (r.done) break; if (n >= 50) { out('   …'); it.close(); break; }
        }
        if (!n) out('   false');
      } catch (e) { err(String(e.message ?? e)); ok = false; }
    }
    return ok;
  },
  async cpp(D) {
    const { runClang } = await import(lien('c/gen/bundle.js')), { WASI, File, OpenFile, ConsoleStdout, PreopenDirectory } = await import(lien('wasi/dist/index.js'));
    const cpp = D.langue === 'cpp', nom = cpp ? 'essai.cpp' : 'essai.c'; let messages = '', bin;
    const garde = { ...console }; for (const k of ['log', 'info', 'debug', 'warn', 'error']) console[k] = () => {};   // avancement du compilateur
    try {
      const r = await runClang([cpp ? 'clang++' : 'clang', nom, '-o', 'essai.wasm', '-O1', '-Wall', cpp ? '-std=c++20' : '-std=c17', ...(cpp ? ['-fno-exceptions'] : [])], { [nom]: D.code },
        { stdout() {}, stderr: (b) => { if (b) messages += dec.decode(b, { stream: true }); }, fetchProgress() {} });
      bin = r['essai.wasm'];
    } catch { /* erreur de compilation : dans les messages */ }
    Object.assign(console, garde);
    if (messages.trim()) err(messages.trim());
    if (!bin) return false;
    const sortie = lignes(out), plainte = lignes(err);
    const dir = new PreopenDirectory('.', new Map(D.fichiers.map((f) => [f.nom, new File(deb64(f.data))])));
    const w = new WASI(['essai'], [], [new OpenFile(new File(enc.encode(D.entree || ''))), new ConsoleStdout(sortie.lire), new ConsoleStdout(plainte.lire), dir], { debug: false });
    let code; try { code = w.start((await WebAssembly.instantiate(bin, { wasi_snapshot_preview1: w.wasiImport })).instance); }
    catch (e) { err(String(e.message ?? e)); code = 1; }
    sortie.fin(); plainte.fin();   // dernière ligne sans retour
    const donnes = new Set(D.fichiers.map((f) => f.nom)); for (const [n, f] of dir.dir.contents) if (!donnes.has(n) && f.data) fichier(n, f.data);
    if (code) err('exit ' + code);
    return !code;
  },
  c: (D) => LANGUES.cpp(D),
  async go(D) {
    const s = lignes(out), e = lignes(err), lu = enc.encode(D.entree || ''); let pos = 0;
    const non = (...a) => a.pop()(Object.assign(Error('not permitted'), { code: 'ENOSYS' }));
    globalThis.window = globalThis;
    globalThis.fs = { constants: { O_WRONLY: -1, O_RDWR: -1, O_CREAT: -1, O_TRUNC: -1, O_APPEND: -1, O_EXCL: -1, O_DIRECTORY: -1 }, fsync: (_, cb) => cb(null),
      writeSync(fd, b) { (fd === 2 ? e : s).lire(b.slice()); return b.length; }, write(fd, b, o, n, _p, cb) { cb(null, this.writeSync(fd, b.subarray(o, o + n))); },
      read(_fd, b, o, n, _p, cb) { const u = lu.subarray(pos, pos + n); b.set(u, o); pos += u.length; cb(null, u.length); },
      ...Object.fromEntries(['open', 'stat', 'lstat', 'fstat', 'readdir', 'close', 'mkdir', 'unlink', 'rename', 'rmdir'].map((k) => [k, non])) };
    new Function(Deno.readTextFileSync(ici('go/src/wasm_exec.js')))();
    await muette(async () => { const go = new Go(), { instance } = await WebAssembly.instantiate(octets('go/src/yaegi-browser.wasm'), go.importObject); go.run(instance).catch(() => {}); for (let i = 0; i < 400 && !globalThis.yaegi; i++) await new Promise((f) => setTimeout(f, 5)); });
    const r = globalThis.yaegi.eval(D.code); s.fin(); e.fin();
    if (!r.success) err(r.error); else if (r.output && !/func\s+main\s*\(/.test(D.code)) out(r.output);
    return r.success;
  },
  /** javac, puis TeaVM : le programme compilé tourne en WebAssembly */
  async java(D) {
    const attente = {}, dit = (t) => new Promise((f) => { attente[t] = attente['init-error'] = f; });
    globalThis.self = globalThis; globalThis.postMessage = (m) => attente[m.type]?.(m); globalThis.fetch = async (u) => wasm('java/dist/teavm/' + String(u).split('/').pop());
    new Function('process', 'require', 'window', Deno.readTextFileSync(ici('java/dist/worker-java.js')))();
    let m = dit('initialized'); globalThis.onmessage({ data: { cmd: 'init', baseUrl: 'seydam:/' } }); m = await m; if (m.type !== 'initialized') { err(m.error); return false; }
    let source = D.code.replace(/^([ \t]*)package\s+[\w.]+\s*;/m, '$1');   // un seul fichier : la classe publique porte le nom qu'elle veut
    const avant = source.slice(0, source.search(/static\s+(?:final\s+)?void\s+main\s*\(/) + 1 || undefined), noms = [...avant.matchAll(/^[ \t]*(?:(?:public|final|abstract|strictfp)\s+)*(?:class|record|interface|enum)\s+(\w+)/gm)].map((x) => x[1]);
    const principale = source.match(/^\s*public\s+(?:final\s+)?(?:class|record|interface|enum)\s+(\w+)/m)?.[1] || noms.at(-1) || 'Main';
    source = source.replace(/^(\s*)public(\s+(?:final\s+|abstract\s+)?(?:class|record|interface|enum)\s)/gm, (t, a, b, o) => (source.slice(0, o).split('{').length === source.slice(0, o).split('}').length ? a + '      ' + b : t));
    const r = dit('result'); globalThis.onmessage({ data: { cmd: 'run', source, mainClass: principale, input: D.entree || '' } }); const x = await r;
    if (x.stdout) out(x.stdout.replace(/\n$/, '')); if (x.stderr || x.error) err((x.stderr || x.error).replace(/(^|\n)RuntimeError: [\s\S]*$/, '').split('\n').filter((l) => !/wasm:\/\//.test(l)).join('\n').trim());
    return !!x.ok;
  },
  /** vérifié comme par le compilateur, puis interprété (Miri) */
  async rust(D) {
    const { WASI, File, OpenFile, ConsoleStdout, PreopenDirectory, Directory } = await import(lien('wasi/dist/index.js')), T = 'rust/lib/rustlib/x86_64-unknown-linux-gnu/lib/', dos = (o) => new Directory(new Map(Object.entries(o)));
    const libs = Object.fromEntries([...Deno.readDirSync(ici(T))].map((f) => [f.name.replace(/\.gz$/, ''), new File(zlib.gunzipSync(octets(T + f.name)))])), moteur = [...Deno.readDirSync(ici('rust/bin'))].find((f) => f.name.startsWith('miri')).name;
    let plaintes = ''; const s = lignes(out), e = lignes((x) => { plaintes += x + '\n'; });
    const options = ['mir-opt-level=3', 'miri-ignore-leaks', 'miri-permissive-provenance', 'miri-preemption-rate=0', 'miri-disable-alignment-check', 'miri-disable-data-race-detector', 'miri-disable-stacked-borrows', 'miri-disable-validation', 'mir-emit-retag=false', 'miri-disable-isolation', 'miri-panic-on-unsupported'];
    const w = new WASI(['miri', '--sysroot', '/sysroot', '/essai.rs', '--edition', '2021', '--target', 'x86_64-unknown-linux-gnu', '--color=never', ...options.map((x) => '-Z' + x)], [],
      [new OpenFile(new File(enc.encode(D.entree || ''))), new ConsoleStdout(s.lire), new ConsoleStdout(e.lire), new PreopenDirectory('/tmp', new Map()),
        new PreopenDirectory('/sysroot', new Map([['lib', dos({ rustlib: dos({ 'x86_64-unknown-linux-gnu': dos({ lib: dos(libs) }) }) })]])), new PreopenDirectory('/', new Map([['essai.rs', new File(enc.encode(D.code))]]))], { debug: false });
    let code = 1; try { code = w.start(await WebAssembly.instantiate(await WebAssembly.compile(zlib.gunzipSync(octets('rust/bin/' + moteur))), { wasi_snapshot_preview1: w.wasiImport })); } catch (x) { plaintes += String(x.message ?? x); }
    s.fin(); e.fin();
    const L = plaintes.split('\n'), n = L.findIndex((x) => /^thread .* panicked at \/(?!essai)|RUST_BACKTRACE|^error: abnormal termination/.test(x));   // la suite ne parle que de l'interpréteur
    const p = (n >= 0 ? L.slice(0, n) : L).join('\n').trim(); if (p) err(p);
    return !code;
  },
  async php(D) {
    const { PhpNode } = await import(lien('php/PhpNode.mjs')), nette = (f) => lignes((x) => f(x.replaceAll('php-wasm run script', 'essai.php'))), s = nette(out), e = nette(err), mb = (f) => ({ name: f, url: new URL(lien('mbstring/' + f)), ini: f.startsWith('php') });
    const p = new PhpNode({ version: '8.4', sharedLibs: [mb('php8.4-mbstring.so'), mb('libonig.so')] });
    p.addEventListener('output', (x) => s.lire(x.detail.join(''))); p.addEventListener('error', (x) => e.lire(x.detail.join(''))); await p.binary; p.inputString(D.entree || '');
    let code = /<\?(php|=)/.test(D.code) ? D.code : '<?php ' + D.code;
    if (/\bSTD(IN|OUT|ERR)\b/.test(code)) code = code.replace(/<\?php(\s+declare\s*\([^)]*\)\s*;)?/, (t) => t + ` define('STDIN', fopen('php://stdin', 'r')); define('STDOUT', fopen('php://stdout', 'w')); define('STDERR', fopen('php://stderr', 'w'));`);
    const n = await p.run(code); s.fin(); e.fin(); return !n;
  },
  async perl(D) {
    globalThis.window = globalThis; globalThis.document = {};   // choisit la lecture par « fetch », que l'on fournit
    const { ZeroPerl, MemoryFileSystem } = await import(lien('perl/dist/esm/index.js')), s = lignes(out), e = lignes(err), F = new MemoryFileSystem({ '/': '' });
    F.addFile('/dev/null', ''); F.addFile('/essai.txt', D.entree || ''); for (const f of D.fichiers) F.addFile('/' + f.nom, deb64(f.data));
    const p = await ZeroPerl.create({ fetch: async () => wasm('perl/dist/esm/zeroperl.wasm'), stdout: s.lire, stderr: e.lire, fileSystem: F });
    const r = await p.eval("open(my $__saisie, '<', '/essai.txt'); *STDIN = $__saisie;\n#line 1 \"essai.pl\"\n" + D.code); p.flush(); s.fin(); e.fin();
    if (!r.success) err(String(r.error || '').trim()); return r.success;
  },
  /** Le .NET officiel complet fait d'abord tourner le compilateur officiel (csc), puis, dans un second moteur neuf, le programme. */
  async csharp(D) {
    delete globalThis.process; globalThis.window = globalThis;   // .NET choisit ainsi sa version pour navigateur, la seule qui se passe de tout droit
    const M = new Map(); globalThis.fetch = async (a) => { const h = String(a?.url ?? a); return new Response(M.get(h) ?? Deno.readFileSync(new URL(h)), { headers: { 'content-type': h.endsWith('.wasm') ? 'application/wasm' : 'application/octet-stream' } }); };
    let voir = () => {}; for (const k of ['log', 'info', 'debug', 'warn', 'error']) console[k] = (...a) => voir(k === 'warn' || k === 'error' ? err : out, a.map(String).join(' '));
    const nat = 'dotnet/runtimes/browser-wasm/native/', lib = 'dotnet/runtimes/browser-wasm/lib/net10.0/', bin = 'csc/tasks/netcore/bincore/', coeur = 'System.Private.CoreLib.dll', pont = 'System.Runtime.InteropServices.JavaScript.dll';
    const biblio = [...Deno.readDirSync(ici(lib))].map((x) => x.name).filter((n) => n.endsWith('.dll')).sort(), res = (n, u) => ({ virtualPath: n, name: n, resolvedUrl: u ?? lien(lib + n) });
    const moteur = async (n, nom, plus) => {
      const [{ dotnet }, rt, nv] = await Promise.all(['dotnet.js', 'dotnet.runtime.js', 'dotnet.native.js'].map((f) => import(lien(nat + f) + '?' + n)));
      const g = await dotnet.withConfig({ mainAssemblyName: nom, disableIntegrityCheck: true, globalizationMode: 'all', resources: { hash: 'x', jsModuleNative: [{ name: 'dotnet.native.js', moduleExports: nv }], jsModuleRuntime: [{ name: 'dotnet.runtime.js', moduleExports: rt }],
        wasmNative: [{ name: 'dotnet.native.wasm', resolvedUrl: lien(nat + 'dotnet.native.wasm') }], icu: [res('icudt.dat', lien(nat + 'icudt.dat'))], coreAssembly: [res(coeur, lien(nat + coeur)), res(pont)], assembly: [...biblio.filter((x) => x !== pont).map((x) => res(x)), ...plus], satelliteResources: {} } }).create();
      g.Module.FS_createPath('/', 'essai', true, true); return g;
    };
    const ecrire = (g, d, n, u) => g.Module.FS_createDataFile(d, n, u, true, true, true);
    // csc note le numéro de son processus dans un journal : cet appel n'existe pas ici, il devient « 0 » (en mémoire seulement)
    const csc = octets(bin + 'csc.dll'), appel = [0x12, 1, 0x28, 0x41, 0, 0, 0x0a, 0x6f, 0x42, 0, 0, 0x0a, 0x28], ou = csc.findIndex((_, i) => appel.every((x, j) => csc[i + j] === x)); if (ou < 0) throw Error('csc');
    csc.set([0x16, 0, 0, 0, 0, 0, 0, 0, 0, 0], ou + 2); M.set('file:///csc.dll', csc);
    let g = await moteur(1, 'csc', [res('csc.dll', 'file:///csc.dll'), ...['Microsoft.CodeAnalysis.dll', 'Microsoft.CodeAnalysis.CSharp.dll'].map((n) => res(n, lien(bin + n)))]);
    g.Module.FS_createPath('/', 'ref', true, true); for (const n of biblio) ecrire(g, '/ref', n, octets(lib + n)); ecrire(g, '/ref', coeur, octets(nat + coeur));
    ecrire(g, '/essai', 'essai.cs', enc.encode(D.code));
    ecrire(g, '/essai', 'seydam.cs', enc.encode(`global using System; global using System.IO; global using System.Linq; global using System.Collections.Generic; global using System.Threading; global using System.Threading.Tasks;
file static class Seydam { [System.Runtime.CompilerServices.ModuleInitializer] internal static void Debut() { Console.SetIn(new StringReader(${JSON.stringify(D.entree || '')})); Directory.SetCurrentDirectory("/essai"); var vues = new HashSet<string>(); AppDomain.CurrentDomain.FirstChanceException += (_, e) => { if (e.Exception is System.Reflection.TargetInvocationException) return; if (vues.Count > 500) { vues.Clear(); File.Delete("/tmp/.exceptions"); } var n = e.Exception.GetType().FullName + "\\t" + e.Exception.Message.ReplaceLineEndings(" "); if (vues.Add(n)) File.AppendAllText("/tmp/.exceptions", n + "\\n"); }; } }`));
    voir = (_, x) => err(x.replace(/^essai\/(essai\.cs\(|seydam\.cs\()/, '$1'));
    if (await g.runMain('csc', ['/noconfig', '/nostdlib+', '/nologo', '/parallel-', '/warn:0', '/langversion:preview', '/nullable:annotations', '/unsafe+', '/optimize+', '/utf8output', ...[...biblio, coeur].map((n) => '/r:/ref/' + n), '/out:/essai/essai.dll', '/essai/essai.cs', '/essai/seydam.cs'])) return false;
    M.set('file:///essai.dll', Uint8Array.from(g.Module.FS.readFile('/essai/essai.dll'))); voir = (f, x) => f(x);
    g = await moteur(2, 'essai', [res('essai.dll', 'file:///essai.dll')]); const FS = g.Module.FS; for (const x of D.fichiers) ecrire(g, '/essai', x.nom, deb64(x.data));
    let r = 1; try { r = await g.runMain('essai', []); } catch (e) {
      let n = 'Exception'; const m = String(e.message).replace(/\r\n|[\r\n\f\x85\u2028\u2029]/g, ' ');   // .NET en lève aussi pour lui-même : la bonne se reconnaît à son message
      try { n = FS.readFile('/tmp/.exceptions', { encoding: 'utf8' }).split('\n').findLast((l) => l.endsWith('\t' + m))?.split('\t')[0] ?? n; } catch { /* type inconnu */ }
      err([`${n}: ${e.message}`, ...String(e.stack).split('\n').filter((l) => /^\s+at /.test(l) && !/at System\.Reflection\.|https?:|file:/.test(l))].join('\n'));
    }
    for (const f of [1, 2]) { const t = FS.streams[f]; t?.stream_ops.fsync?.(t); }   // la dernière ligne, même sans retour
    const donnes = new Set(D.fichiers.map((x) => x.nom)); for (const n of FS.readdir('/essai')) if (!n.startsWith('.') && !donnes.has(n) && FS.isFile(FS.stat('/essai/' + n).mode)) fichier(n, FS.readFile('/essai/' + n));
    return !r;
  },
  async octave(D) {
    const f = new Function('process', 'require', '__dirname', '__filename', Deno.readTextFileSync(ici('octave/dist/octave.js')) + '\nreturn OCTAVE;')(), donnees = octets('octave/dist/octave.data'); let pret = false, fin = false;
    const o = await f({ wasmBinary: octets('octave/dist/octave.wasm'), getPreloadedPackage: () => donnees.buffer, print: (x) => pret && (x || !fin) && out(x), printErr: (x) => pret && (x || !fin) && err(x) });
    o.FS.mkdir('/seydam'); for (const [n, t] of Object.entries(fonctions())) o.FS.writeFile(`/seydam/${n}.m`, t);
    o.execute_interp(); o.eval_string("addpath('/seydam');"); o.FS.mkdir('/essai'); o.FS.chdir('/essai');
    for (const x of D.fichiers) o.FS.writeFile('/essai/' + x.nom, deb64(x.data));
    pret = true; const r = o.eval_string(D.code + '\n'); fin = true; o.eval_string(String.raw`fflush(stdout); fprintf(stdout, "\n"); fflush(stdout); fprintf(stderr, "\n");`);   // la dernière ligne, même sans retour
    try { for (const x of figures(o.FS.readFile('/seydam/dessin.txt', { encoding: 'utf8' }))) image(SVG, x); } catch { /* aucun tracé */ }
    const donnes = new Set(D.fichiers.map((x) => x.nom)); for (const n of o.FS.readdir('/essai')) if (!n.startsWith('.') && !donnes.has(n)) { const x = o.FS.stat('/essai/' + n); if (o.FS.isFile(x.mode)) fichier(n, o.FS.readFile('/essai/' + n)); }
    return !r;
  },
  async js(D) {
    const type = D.langue === 'ts' ? 'application/typescript' : 'text/javascript';
    globalThis.addEventListener('unhandledrejection', (e) => { e.preventDefault(); err(String(e.reason?.stack ?? e.reason)); dire({ t: 'fin', ok: false }); Deno.exit(0); });
    try { await import(`data:${type};charset=utf-8;base64,${b64(enc.encode(D.code + '\nexport {};'))}`); return true; }
    catch (e) { err(String(e.stack ?? e).replace(/data:[^\s)]{60,}?(:\d+:\d+)/g, 'essai$1').split('\n').slice(0, 6).join('\n')); return false; }
  },
  ts: (D) => LANGUES.js(D),
  /** une molécule (ou une réaction « A.B>>C ») par ligne, en notation SMILES, suivie si l'on veut de son nom */
  async smiles(D) {
    const K = await commun('chimie/dist/RDKit_minimal.js')({ wasmBinary: octets('chimie/dist/RDKit_minimal.wasm'), print() {}, printErr() {} }), T = []; let ok = true;
    const decrire = (m, nom) => { const d = JSON.parse(m.get_descriptors()); T.push([nom, m.get_inchi().split('/')[1] || '', +d.amw.toFixed(3), +d.CrippenClogP.toFixed(2), d.NumHBD, d.NumHBA, d.NumRings]); };
    if (/V[23]000/.test(D.code)) {      // molécule dessinée à la main (format MDL)
      const m = K.get_mol(D.code); if (!m?.is_valid()) { err('Valence ?'); m?.delete(); return false; }
      const s = m.get_smiles(), n = K.get_mol(s); image(SVG, n.get_svg(300, 220)); decrire(m, s); dire({ t: 'table', cols: ['Molécule', 'Formule', 'g/mol', 'logP', 'Donneurs H', 'Accepteurs H', 'Cycles'], lignes: T, total: 1 }); m.delete(); n.delete(); return true;
    }
    for (const l of D.code.split('\n').map((x) => x.trim()).filter((x) => x && !x.startsWith('#')).slice(0, 40)) {
      const [s, ...n] = l.split(/\s+/), nom = n.join(' ') || s;
      if (s.includes('>>')) { const r = K.get_rxn(s, JSON.stringify({ useSmiles: true })); if (r) { image(SVG, r.get_svg(680, 200)); r.delete(); } else { ok = false; err('? ' + s); } continue; }
      const m = K.get_mol(s); if (!m?.is_valid()) { ok = false; err('? ' + s); m?.delete(); continue; }
      image(SVG, m.get_svg(300, 220)); decrire(m, nom);
      if (D.entree === 'mol') { m.set_new_coords(); dire({ t: 'fichier', nom: 'molecule.mol', data: btoa(m.get_molblock()) }); }
      m.delete();
    }
    if (T.length) dire({ t: 'table', cols: ['Molécule', 'Formule', 'g/mol', 'logP', 'Donneurs H', 'Accepteurs H', 'Cycles'], lignes: T, total: T.length });
    return ok;
  },
};

const PY_ESSAI = `
import sys, ast, traceback, json, base64, io
import _seydam as _s
def _table(df, n=200):
    x = df.head(n).reset_index() if df.index.name or type(df.index).__name__ != "RangeIndex" else df.head(n)
    _s.table(json.dumps([str(c) for c in x.columns]), json.dumps([[v if isinstance(v, (int, float, str)) and v == v else str(v) for v in r] for r in x.astype(object).values.tolist()], default=str), len(df))
def _montrer(v):
    if v is None: return
    t = type(v)
    if t.__module__.split(".")[0] == "pandas" and hasattr(v, "columns"): return _table(v)
    if t.__module__.startswith("pandas") and hasattr(v, "to_frame"): return _table(v.to_frame())
    if t.__module__.split(".")[0] == "matplotlib" or (isinstance(v, list) and v and type(v[0]).__module__.startswith("matplotlib")): return
    if "sympy" in sys.modules:
        import sympy
        try: x = sympy.sympify(v) if isinstance(v, (sympy.Basic, sympy.MatrixBase)) else v
        except Exception: x = v
        if isinstance(x, (sympy.Basic, sympy.MatrixBase)) or (isinstance(v, (list, tuple, dict, set)) and "sympy" in repr([type(i) for i in (v if not isinstance(v, dict) else [*v, *v.values()])])):
            return _s.latex(sympy.latex(v))
    print(repr(v))
def _essai(code):
    g = {"__name__": "__main__", "show": _montrer}
    try:
        arbre = ast.parse(code, "essai.py")
        fin = ast.Expression(arbre.body.pop().value) if arbre.body and isinstance(arbre.body[-1], ast.Expr) else None
        exec(compile(arbre, "essai.py", "exec"), g)
        if fin is not None: _montrer(eval(compile(fin, "essai.py", "eval"), g))
        ok = True
    except SystemExit as e: ok = not e.code
    except BaseException as e:
        tb = e.__traceback__
        while tb and tb.tb_frame.f_code.co_filename != "essai.py": tb = tb.tb_next
        L = code.splitlines()
        for f in traceback.extract_tb(tb)[:12]:
            if f.filename == "essai.py": print(f"essai.py:{f.lineno}  {L[f.lineno - 1].strip() if f.lineno <= len(L) else ''}", file=sys.stderr)
        print("".join(traceback.format_exception_only(e)).strip(), file=sys.stderr); ok = False
    if "matplotlib.pyplot" in sys.modules:
        import matplotlib.pyplot as plt
        import warnings; warnings.simplefilter("ignore")
        for n in plt.get_fignums()[:12]:
            b = io.BytesIO(); plt.figure(n).savefig(b, dpi=120, bbox_inches="tight"); _s.image(base64.b64encode(b.getvalue()).decode())
    sys.stdout.flush(); sys.stderr.flush()
    return ok
_ok = _essai(_code)
`;
const PY_SQL = `
import sqlite3, json, csv, glob, os, sys
import _seydam as _s
def _sql(code):
    c = sqlite3.connect(":memory:")
    for f in glob.glob("/home/pyodide/*.csv"):   # chaque CSV joint devient une table
        with open(f, newline="", encoding="utf-8-sig") as h:
            t = h.read(4096); h.seek(0)
            L = list(csv.reader(h, csv.Sniffer().sniff(t, ",;\\t|") if t else csv.excel))
        if L:
            q = lambda x: '"' + x.replace('"', '""') + '"'
            c.execute(f"create table {q(os.path.basename(f)[:-4])} ({', '.join(q(x) + ' numeric' for x in L[0])})")
            c.executemany(f"insert into {q(os.path.basename(f)[:-4])} values ({','.join('?' * len(L[0]))})", [(r + [None] * len(L[0]))[:len(L[0])] for r in L[1:]])
    reste, req = code, ""
    try:
        for l in code.splitlines(keepends=True) + [";"]:
            req += l
            if not sqlite3.complete_statement(req): continue
            if req.strip(" ;\\n\\t"):
                k = c.execute(req)
                if k.description:
                    R = k.fetchall(); _s.table(json.dumps([d[0] for d in k.description]), json.dumps(R[:200], default=str), len(R))
            req = ""
    except (sqlite3.Error, sqlite3.Warning) as e:
        print(e, file=sys.stderr); return False
    return True
_ok = _sql(_code)
`;

const D = JSON.parse(await new Response(Deno.stdin.readable).text());
D.fichiers ||= [];
Object.assign(console, { log: vers(out), info: vers(out), debug: vers(out), table: vers(out), warn: vers(err), error: vers(err) });
let ok = false;
dire({ t: 'pret' });
try { ok = !!(await LANGUES[D.langue](D)); } catch (e) { err(String(e?.message ?? e)); }
dire({ t: 'fin', ok }); Deno.exit(0);
