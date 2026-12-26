/* Seydam AI — rendu hors ligne : coloration syntaxique et formules (TeX → MathML natif du navigateur).
   Aucune dépendance : tout est échappé avant d'être injecté. Expose window.SeydamRender. */
'use strict';
(function () {
  const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const words = (s) => new Set(s.split(/\s+/).filter(Boolean));

  // ── Coloration syntaxique ───────────────────────────────────────────────────
  const C_LIKE_STR = String.raw`"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*'`;
  const LANGS = {
    python: {
      kw: words('and as assert async await break class continue def del elif else except finally for from global if import in is lambda nonlocal not or pass raise return try while with yield match case'),
      lit: words('True False None self cls'),
      builtin: words('print len range list dict set tuple int float str bool open enumerate zip map filter sorted sum min max abs isinstance type super round any all input format repr iter next'),
      comment: '#[^\\n]*',
      string: String.raw`[rRbBfFuU]{0,2}(?:"""[\s\S]*?(?:"""|$)|'''[\s\S]*?(?:'''|$)|"(?:\\.|[^"\\\n])*"|'(?:\\.|[^'\\\n])*')`,
      deco: '@[\\w.]+',
    },
    js: {
      kw: words('async await break case catch class const continue debugger default delete do else export extends finally for from function if import in instanceof let new of return static super switch this throw try typeof var void while with yield interface type enum implements private public protected readonly as declare namespace keyof'),
      lit: words('true false null undefined NaN Infinity'),
      builtin: words('console window document Math JSON Object Array String Number Promise Map Set Date Error fetch require module process'),
      comment: String.raw`\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)`,
      string: C_LIKE_STR + String.raw`|\x60(?:\\.|[^\x60\\])*(?:\x60|$)`,
    },
    c: {
      kw: words('auto break case char const continue default do double else enum extern float for goto if inline int long register return short signed sizeof static struct switch typedef union unsigned void volatile while class namespace template typename public private protected virtual override new delete using try catch throw bool true false nullptr this package import func go defer chan select range var fn let mut impl trait pub use mod match loop where crate self Self struct interface final abstract extends implements val fun when object companion string async await foreach in is lock'),
      lit: words('true false null nil None NULL nullptr'),
      builtin: words('printf println std cout cin endl String System Console Vec Option Some Ok Err fmt'),
      comment: String.raw`\/\/[^\n]*|\/\*[\s\S]*?(?:\*\/|$)|^\s*#\w+[^\n]*`,
      string: C_LIKE_STR,
    },
    bash: {
      kw: words('if then else elif fi for while until do done case esac function in return local export source echo cd sudo exit set unset alias param begin process end foreach switch try catch'),
      lit: words('true false $true $false $null'),
      builtin: words('ls cat grep sed awk curl wget git pip npm python node docker cp mv rm mkdir chmod Get-ChildItem Set-Location Write-Host'),
      comment: '#[^\\n]*',
      string: C_LIKE_STR,
      vars: String.raw`\$\{?[\w:]+\}?`,
    },
    sql: {
      kw: words('select from where and or not insert into values update set delete create table drop alter add primary key foreign references join left right inner outer full on group by order having limit offset as distinct union all case when then else end is null like in between exists index view with returning default asc desc count sum avg min max'),
      lit: words('true false null'), builtin: new Set(), ci: true,
      comment: String.raw`--[^\n]*|\/\*[\s\S]*?(?:\*\/|$)`,
      string: C_LIKE_STR,
    },
    css: {
      kw: words('@media @import @keyframes @font-face @supports @container important'),
      lit: new Set(), builtin: new Set(),
      comment: String.raw`\/\*[\s\S]*?(?:\*\/|$)`,
      string: C_LIKE_STR,
      prop: String.raw`[\w-]+(?=\s*:)`,
    },
  };
  LANGS.json = { kw: new Set(), lit: words('true false null'), builtin: new Set(), comment: '(?!)', string: '"(?:\\\\.|[^"\\\\\\n])*"', key: true };
  const ALIAS = { py: 'python', python3: 'python', javascript: 'js', jsx: 'js', ts: 'js', tsx: 'js', typescript: 'js', mjs: 'js', node: 'js',
    sh: 'bash', shell: 'bash', zsh: 'bash', console: 'bash', powershell: 'bash', ps1: 'bash', ps: 'bash', bat: 'bash', cmd: 'bash',
    cpp: 'c', 'c++': 'c', h: 'c', hpp: 'c', cs: 'c', csharp: 'c', java: 'c', go: 'c', golang: 'c', rust: 'c', rs: 'c', kotlin: 'c', kt: 'c', swift: 'c', php: 'c', dart: 'c', scala: 'c',
    postgres: 'sql', mysql: 'sql', sqlite: 'sql', scss: 'css', less: 'css', jsonc: 'json', json5: 'json' };
  const NICE = { python: 'Python', js: 'JavaScript', c: 'Code', bash: 'Shell', sql: 'SQL', css: 'CSS', json: 'JSON', html: 'HTML' };

  const cache = new Map();
  function regexFor(name, L) {
    if (cache.has(name)) return cache.get(name);
    const parts = [`(${L.comment})`, `(${L.string})`, `(${L.deco || '(?!)'})`, `(${L.vars || L.prop || '(?!)'})`,
      String.raw`(\b(?:0[xX][\da-fA-F_]+|0[bB][01_]+|\d[\d_]*(?:\.\d+)?(?:[eE][+-]?\d+)?)[a-zA-Z]*\b)`, String.raw`([A-Za-z_$][\w$]*)(\s*\()?`];
    const re = new RegExp(parts.join('|'), 'gm');
    cache.set(name, re);
    return re;
  }
  function hlMarkup(code) {
    // HTML / XML : balises, attributs, commentaires
    return esc(code).replace(/(&lt;!--[\s\S]*?--&gt;)|(&lt;\/?)([\w:-]+)((?:\s+[\w:@.-]+(?:=(?:&quot;[\s\S]*?&quot;|&#39;[\s\S]*?&#39;|[^\s&]+))?)*)(\s*\/?&gt;)?/g,
      (m, com, open, tag, attrs, close) => com ? `<span class="t-com">${com}</span>`
        : `${open}<span class="t-tag">${tag}</span>${attrs.replace(/([\w:@.-]+)(=)?(&quot;[\s\S]*?&quot;|&#39;[\s\S]*?&#39;|[^\s&]+)?/g, (a, n, eq, v) => `<span class="t-attr">${n}</span>${eq || ''}${v ? `<span class="t-str">${v}</span>` : ''}`)}${close || ''}`);
  }
  function highlight(code, lang) {
    const l = String(lang || '').toLowerCase();
    if (['html', 'xml', 'svg', 'vue', 'xhtml'].includes(l)) return hlMarkup(code);
    const name = ALIAS[l] || l;
    const L = LANGS[name];
    if (!L) return esc(code);
    const re = regexFor(name, L);
    let out = '', last = 0, m;
    re.lastIndex = 0;
    while ((m = re.exec(code))) {
      if (m[0] === '') { re.lastIndex++; continue; }
      out += esc(code.slice(last, m.index));
      last = re.lastIndex;
      const [all, com, str, deco, extra, num, ident, call] = m;
      if (com) out += `<span class="t-com">${esc(com)}</span>`;
      else if (str) {
        const isKey = L.key && /^\s*:/.test(code.slice(last));
        out += `<span class="${isKey ? 't-attr' : 't-str'}">${esc(str)}</span>`;
      } else if (deco) out += `<span class="t-deco">${esc(deco)}</span>`;
      else if (extra) out += `<span class="${L.prop ? 't-attr' : 't-var'}">${esc(extra)}</span>`;
      else if (num) out += `<span class="t-num">${esc(num)}</span>`;
      else if (ident) {
        const k = L.ci ? ident.toLowerCase() : ident;
        const cls = L.kw.has(k) ? 't-kw' : L.lit.has(k) ? 't-lit' : call ? 't-fn' : L.builtin.has(ident) ? 't-bi' : /^[A-Z][a-z]\w*$/.test(ident) && name !== 'sql' ? 't-type' : '';
        out += cls ? `<span class="${cls}">${esc(ident)}</span>` : esc(ident);
        if (call) out += esc(call);
      } else out += esc(all);
    }
    return out + esc(code.slice(last));
  }
  const langLabel = (lang) => { const l = String(lang || '').toLowerCase(); if (!l) return 'Texte'; const n = ALIAS[l] || l; return n === 'c' ? l.toUpperCase() : NICE[n] || l; };

  // ── TeX → MathML (sous-ensemble courant) ───────────────────────────────────
  const GREEK = 'alpha beta gamma delta epsilon varepsilon zeta eta theta vartheta iota kappa lambda mu nu xi pi varpi rho varrho sigma varsigma tau upsilon phi varphi chi psi omega Gamma Delta Theta Lambda Xi Pi Sigma Upsilon Phi Psi Omega';
  const GREEK_CH = 'αβγδϵεζηθϑικλμνξπϖρϱσςτυϕφχψωΓΔΘΛΞΠΣΥΦΨΩ';
  const SYM = {};
  GREEK.split(' ').forEach((g, i) => (SYM[g] = { mi: GREEK_CH[i] }));
  Object.assign(SYM, {
    infty: { mi: '∞' }, partial: { mi: '∂' }, nabla: { mi: '∇' }, emptyset: { mi: '∅' }, hbar: { mi: 'ℏ' }, ell: { mi: 'ℓ' }, aleph: { mi: 'ℵ' }, Re: { mi: 'ℜ' }, Im: { mi: 'ℑ' },
    cdot: { mo: '·' }, times: { mo: '×' }, div: { mo: '÷' }, pm: { mo: '±' }, mp: { mo: '∓' }, ast: { mo: '∗' }, star: { mo: '⋆' }, circ: { mo: '∘' }, bullet: { mo: '•' },
    leq: { mo: '≤' }, le: { mo: '≤' }, geq: { mo: '≥' }, ge: { mo: '≥' }, neq: { mo: '≠' }, ne: { mo: '≠' }, approx: { mo: '≈' }, sim: { mo: '∼' }, simeq: { mo: '≃' }, equiv: { mo: '≡' }, cong: { mo: '≅' }, propto: { mo: '∝' }, ll: { mo: '≪' }, gg: { mo: '≫' },
    in: { mo: '∈' }, notin: { mo: '∉' }, ni: { mo: '∋' }, subset: { mo: '⊂' }, subseteq: { mo: '⊆' }, supset: { mo: '⊃' }, supseteq: { mo: '⊇' }, cup: { mo: '∪' }, cap: { mo: '∩' }, setminus: { mo: '∖' },
    forall: { mo: '∀' }, exists: { mo: '∃' }, neg: { mo: '¬' }, lnot: { mo: '¬' }, land: { mo: '∧' }, wedge: { mo: '∧' }, lor: { mo: '∨' }, vee: { mo: '∨' }, oplus: { mo: '⊕' }, otimes: { mo: '⊗' },
    to: { mo: '→' }, rightarrow: { mo: '→' }, leftarrow: { mo: '←' }, gets: { mo: '←' }, Rightarrow: { mo: '⇒' }, Leftarrow: { mo: '⇐' }, leftrightarrow: { mo: '↔' }, Leftrightarrow: { mo: '⇔' }, iff: { mo: '⟺' }, implies: { mo: '⟹' }, mapsto: { mo: '↦' }, uparrow: { mo: '↑' }, downarrow: { mo: '↓' },
    ldots: { mo: '…' }, dots: { mo: '…' }, cdots: { mo: '⋯' }, vdots: { mo: '⋮' }, ddots: { mo: '⋱' }, mid: { mo: '∣' }, parallel: { mo: '∥' }, perp: { mo: '⊥' }, angle: { mo: '∠' }, prime: { mo: '′' },
    langle: { mo: '⟨' }, rangle: { mo: '⟩' }, lfloor: { mo: '⌊' }, rfloor: { mo: '⌋' }, lceil: { mo: '⌈' }, rceil: { mo: '⌉' }, vert: { mo: '|' }, Vert: { mo: '‖' }, lbrace: { mo: '{' }, rbrace: { mo: '}' },
    '{': { mo: '{' }, '}': { mo: '}' }, '%': { mo: '%' }, '$': { mo: '$' }, '#': { mo: '#' }, '&': { mo: '&' }, _: { mo: '_' }, ',': { sp: '0.17em' }, ';': { sp: '0.28em' }, ':': { sp: '0.22em' }, '!': { sp: '0' }, ' ': { sp: '0.25em' }, quad: { sp: '1em' }, qquad: { sp: '2em' },
    sum: { op: '∑' }, prod: { op: '∏' }, coprod: { op: '∐' }, int: { op: '∫', int: 1 }, iint: { op: '∬', int: 1 }, iiint: { op: '∭', int: 1 }, oint: { op: '∮', int: 1 }, bigcup: { op: '⋃' }, bigcap: { op: '⋂' }, bigoplus: { op: '⨁' },
  });
  const FUNCS = words('sin cos tan cot sec csc arcsin arccos arctan sinh cosh tanh log ln exp lim max min sup inf det dim ker gcd deg arg Pr mod');
  const ACCENT = { hat: '^', widehat: '^', bar: '¯', overline: '¯', vec: '→', tilde: '~', widetilde: '~', dot: '˙', ddot: '¨', overrightarrow: '→' };
  const VARIANT = { mathbb: 'double-struck', mathcal: 'script', mathscr: 'script', mathfrak: 'fraktur', mathbf: 'bold', boldsymbol: 'bold-italic', mathit: 'italic', mathsf: 'sans-serif', mathtt: 'monospace', mathrm: 'normal', operatorname: 'normal' };
  const ENV = { matrix: ['', ''], pmatrix: ['(', ')'], bmatrix: ['[', ']'], Bmatrix: ['{', '}'], vmatrix: ['|', '|'], Vmatrix: ['‖', '‖'], cases: ['{', ''], aligned: ['', ''], align: ['', ''], 'align*': ['', ''], array: ['', ''], gathered: ['', ''], split: ['', ''] };

  function tex(src, display) {
    let i = 0;
    const s = String(src);
    const peek = () => s[i];
    const ws = () => { while (i < s.length && /\s/.test(s[i])) i++; };
    const readCmd = () => { i++; if (/[a-zA-Z]/.test(s[i] || '')) { const st = i; while (/[a-zA-Z]/.test(s[i] || '')) i++; if (s[i] === '*') i++; return s.slice(st, i); } return s[i++] || ''; };
    const readGroupRaw = () => { ws(); if (s[i] !== '{') return readCmdOrChar(); let d = 0, st = ++i; for (; i < s.length; i++) { if (s[i] === '\\') { i++; continue; } if (s[i] === '{') d++; else if (s[i] === '}') { if (!d) break; d--; } } return s.slice(st, i++); };
    const readCmdOrChar = () => (s[i] === '\\' ? '\\' + readCmd() : s[i++] || '');
    const readOpt = () => { ws(); if (s[i] !== '[') return null; let d = 0, st = ++i; for (; i < s.length; i++) { if (s[i] === '[') d++; else if (s[i] === ']') { if (!d) break; d--; } } return s.slice(st, i++); };
    const sub = (str) => tex.inner(str);
    function arg() { ws(); if (s[i] === '{') { i++; const r = seq('}'); i++; return r; } return atom() || '<mrow></mrow>'; }
    function delim() { ws(); if (s[i] === '\\') { const c = readCmd(); const d = SYM[c]; return d ? d.mo || d.mi || '' : c === '|' ? '‖' : ''; } const ch = s[i++]; return ch === '.' ? '' : ch; }
    function atom() {
      ws();
      const ch = peek();
      if (ch === undefined) return '';
      if (ch === '{') { i++; const r = seq('}'); i++; return `<mrow>${r}</mrow>`; }
      if (ch === '\\') {
        const c = readCmd();
        if (c === 'frac' || c === 'dfrac' || c === 'tfrac') { const a = arg(), b = arg(); return `<mfrac><mrow>${a}</mrow><mrow>${b}</mrow></mfrac>`; }
        if (c === 'binom') { const a = arg(), b = arg(); return `<mrow><mo>(</mo><mfrac linethickness="0"><mrow>${a}</mrow><mrow>${b}</mrow></mfrac><mo>)</mo></mrow>`; }
        if (c === 'sqrt') { const n = readOpt(); const a = arg(); return n != null ? `<mroot><mrow>${a}</mrow><mrow>${sub(n)}</mrow></mroot>` : `<msqrt>${a}</msqrt>`; }
        if (c === 'text' || c === 'textrm' || c === 'textbf' || c === 'textit' || c === 'mbox') return `<mtext>${esc(readGroupRaw())}</mtext>`;
        if (VARIANT[c]) { const raw = readGroupRaw(); if (c === 'operatorname') return `<mi mathvariant="normal">${esc(raw)}</mi><mspace width="0.17em"></mspace>`; return `<mrow>${sub(raw).replace(/<(mi|mn|mo)>/g, `<$1 mathvariant="${VARIANT[c]}">`)}</mrow>`; }
        if (ACCENT[c]) { const a = arg(); return `<mover accent="true"><mrow>${a}</mrow><mo>${ACCENT[c]}</mo></mover>`; }
        if (c === 'underline') return `<munder><mrow>${arg()}</mrow><mo>_</mo></munder>`;
        if (c === 'overbrace' || c === 'underbrace') { const a = arg(); return c === 'overbrace' ? `<mover><mrow>${a}</mrow><mo>⏞</mo></mover>` : `<munder><mrow>${a}</mrow><mo>⏟</mo></munder>`; }
        if (c === 'left') { const l = delim(); const r = seq('\\right'); i += 6; const rd = delim(); return `<mrow><mo fence="true">${esc(l)}</mo>${r}<mo fence="true">${esc(rd)}</mo></mrow>`; }
        if (/^(big|Big|bigg|Bigg)[lr]?$/.test(c)) { const d = delim(); return `<mo stretchy="false" minsize="1.6em">${esc(d)}</mo>`; }
        if (c === 'begin') {
          const env = readGroupRaw(); if (env === 'array') readGroupRaw();
          const end = s.indexOf(`\\end{${env}}`, i), body = s.slice(i, end < 0 ? s.length : end); i = end < 0 ? s.length : end + 6 + env.length;
          const rows = body.split(/\\\\/).map((r) => r.trim()).filter((r, k, a) => r || k < a.length - 1);
          const align = /align|split|aligned/.test(env);
          const tbl = `<mtable${env === 'cases' ? ' columnalign="left left"' : align ? ' columnalign="right left"' : ''}>${rows.map((r) => `<mtr>${r.split('&').map((c2) => `<mtd>${sub(c2)}</mtd>`).join('')}</mtr>`).join('')}</mtable>`;
          const [l, r] = ENV[env] || ['', ''];
          return `<mrow>${l ? `<mo>${esc(l)}</mo>` : ''}${tbl}${r ? `<mo>${esc(r)}</mo>` : ''}</mrow>`;
        }
        if (FUNCS.has(c)) return `<mi>${c}</mi>`;
        const d = SYM[c];
        if (d) {
          if (d.mi) return `<mi>${d.mi}</mi>`;
          if (d.mo) return `<mo>${esc(d.mo)}</mo>`;
          if (d.sp != null) return `<mspace width="${d.sp}"></mspace>`;
          if (d.op) return `<mo largeop="true" movablelimits="${d.int ? 'false' : 'true'}">${d.op}</mo>`;
        }
        if (c === '\\') return '<mspace linebreak="newline"></mspace>';
        if (c === 'displaystyle' || c === 'limits' || c === 'nolimits' || c === 'tag') return '';
        return `<mi mathvariant="normal">${esc(c)}</mi>`;
      }
      i++;
      if (/\d/.test(ch)) { let n = ch; while (/\d/.test(s[i] || '') || (s[i] === '.' && /\d/.test(s[i + 1] || ''))) n += s[i++]; return `<mn>${esc(n)}</mn>`; }
      if (/[a-zA-Z]/.test(ch)) return `<mi>${ch}</mi>`;
      if (ch === "'") return '<mo>′</mo>';
      if (ch === '~') return '<mspace width="0.25em"></mspace>';
      if (ch === '^' || ch === '_') return '<mrow></mrow>';
      return `<mo>${esc(ch === '-' ? '−' : ch === '*' ? '∗' : ch)}</mo>`;
    }
    function seq(stop) {
      let out = '';
      while (i < s.length) {
        ws();
        if (stop === '}' && s[i] === '}') break;
        if (stop === '\\right' && s.startsWith('\\right', i)) break;
        let base = atom();
        if (!base && i >= s.length) break;
        let sup = null, subs = null;
        for (;;) {
          ws();
          if (s[i] === '^' && sup == null) { i++; sup = arg(); } else if (s[i] === '_' && subs == null) { i++; subs = arg(); } else break;
        }
        if (sup != null || subs != null) {
          const big = /largeop="true" movablelimits="true"/.test(base) || /^<mi>(lim|max|min|sup|inf)<\/mi>$/.test(base);
          const b = `<mrow>${base}</mrow>`;
          if (big && display) base = sup != null && subs != null ? `<munderover>${b}<mrow>${subs}</mrow><mrow>${sup}</mrow></munderover>` : subs != null ? `<munder>${b}<mrow>${subs}</mrow></munder>` : `<mover>${b}<mrow>${sup}</mrow></mover>`;
          else base = sup != null && subs != null ? `<msubsup>${b}<mrow>${subs}</mrow><mrow>${sup}</mrow></msubsup>` : subs != null ? `<msub>${b}<mrow>${subs}</mrow></msub>` : `<msup>${b}<mrow>${sup}</mrow></msup>`;
        }
        out += base;
      }
      return out;
    }
    return seq(null);
  }
  tex.inner = (str) => tex(str, false);
  function math(src, display = false) {
    try {
      const body = tex(String(src).trim(), display);
      return `<math class="math${display ? ' math-block' : ''}" display="${display ? 'block' : 'inline'}"><mrow>${body}</mrow></math>`;
    } catch {
      return `<code>${esc(src)}</code>`;
    }
  }

  /** Balises HTML écrites par le modèle au milieu du texte (« <br> », « <p> », « <b> »…) : ramenées au Markdown équivalent.
      Le code (blocs et `extraits`) n'est pas touché ; une balise inconnue reste affichée telle quelle. \u0003 : retour à la
      ligne à l'intérieur d'une cellule, d'une puce ou d'un titre. */
  const INDICE = { sup: ['0123456789+-=()n', '⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻⁼⁽⁾ⁿ'], sub: ['0123456789+-=()', '₀₁₂₃₄₅₆₇₈₉₊₋₌₍₎'] };
  function sansHtml(src) {
    let s = String(src ?? '');
    if (!/<\/?[a-z]|&(nbsp|lt|gt|amp|quot|#39);/i.test(s)) return s;
    const codes = [];
    s = s.replace(/`[^`\n]+`/g, (x) => `\u0004${codes.push(x) - 1}\u0004`);
    s = s.replace(/<table[^>]*>([\s\S]*?)<\/table>/gi, (_, t) => {
      const L = [...t.matchAll(/<tr[^>]*>([\s\S]*?)(?=<\/tr>|<tr|$)/gi)].map((r) => [...r[1].matchAll(/<t[hd][^>]*>([\s\S]*?)(?=<\/t[hd]>|<t[hd]|$)/gi)].map((c) => c[1].replace(/\s+/g, ' ').replace(/\|/g, '/').trim()));
      if (!L.length || !L[0].length) return _;
      return '\n\n' + L.map((r, i) => `| ${r.join(' | ')} |` + (i ? '' : `\n|${' --- |'.repeat(r.length)}`)).join('\n') + '\n\n';
    });
    s = s.replace(/<(b|strong)(?:\s[^>]*)?>([\s\S]*?)<\/\1>/gi, (_, b, t) => (t.trim() ? `**${t.trim()}**` : t))
      .replace(/<(i|em)(?:\s[^>]*)?>([\s\S]*?)<\/\1>/gi, (_, b, t) => (t.trim() ? `*${t.trim()}*` : t))
      .replace(/<(sup|sub)>([^<]{1,12})<\/\1>/gi, (_, b, t) => { const [a, z] = INDICE[b.toLowerCase()]; return [...t].every((c) => a.includes(c)) ? [...t].map((c) => z[a.indexOf(c)]).join('') : (b.toLowerCase() === 'sup' ? '^' : '_') + t; })
      .replace(/<code>([^<\n]*)<\/code>/gi, (_, t) => `\u0004${codes.push('`' + t + '`') - 1}\u0004`)
      .replace(/<a\s[^>]*href=["'](https?:[^"'\s)]+)["'][^>]*>([^<]*)<\/a>/gi, '[$2]($1)')
      .replace(/<h([1-6])(?:\s[^>]*)?>([\s\S]*?)<\/h\1>/gi, (_, n, t) => `\n\n${'#'.repeat(+n)} ${t.replace(/\s+/g, ' ').trim()}\n\n`)
      .replace(/[ \t]*<li(?:\s[^>]*)?>\s*/gi, '\n- ').replace(/<\/li>/gi, '')
      .replace(/<hr\s*\/?>/gi, '\n\n---\n\n');
    s = s.split('\n').map((l) => {
      const table = /^\s*\|/.test(l), bloc = table || /^\s*([-*+]\s|\d+[.)]\s|#{1,6}\s|>)/.test(l);
      return l.replace(/\s*<br\s*\/?>\s*/gi, bloc ? '\u0003' : '\n').replace(/<\/?(p|div|ul|ol|section|center)(?:\s[^>]*)?>/gi, table ? ' ' : '\n\n')
        .replace(/<\/?(u|span|font|small|mark|big)(?:\s[^>]*)?>/gi, '').replace(/\u0003+\s*(\|?)\s*$/, '$1');
    }).join('\n').replace(/<\/?(br?|p)?\s*\/?$/i, '');   // balise encore en train d'arriver
    s = s.replace(/&nbsp;/gi, ' ').replace(/&lt;/gi, '<').replace(/&gt;/gi, '>').replace(/&quot;/gi, '"').replace(/&#39;/g, "'").replace(/&amp;/gi, '&');
    return s.replace(/\n{3,}/g, '\n\n').replace(/\u0004(\d+)\u0004/g, (_, k) => codes[+k]);
  }

  // Réponse en cours d'écriture : ne touche que ce qui a changé. Reconstruire tout l'affichage à chaque mot perdait les clics
  // (le bouton visé n'existait déjà plus) et refermait les panneaux que la personne venait d'ouvrir.
  function fusionner(cible, neuf) {
    let a = cible.firstChild, b = neuf.firstChild;
    while (b) {
      const suite = b.nextSibling;
      if (!a) cible.appendChild(b);
      else {
        const apres = a.nextSibling;
        if (a.nodeType !== b.nodeType || a.nodeName !== b.nodeName) cible.replaceChild(b, a);
        else if (a.nodeType !== 1) { if (a.data !== b.data) a.data = b.data; }
        else if (!a.isEqualNode(b)) {
          const main = a.nodeName === 'DETAILS' && a.dataset.main;   // ouvert ou fermé à la main : reste ainsi
          for (const { name } of [...a.attributes]) if (!b.hasAttribute(name) && !(main && (name === 'open' || name === 'data-main'))) a.removeAttribute(name);
          for (const { name, value } of [...b.attributes]) if (a.getAttribute(name) !== value && !(main && name === 'open')) a.setAttribute(name, value);
          fusionner(a, b);
        }
        a = apres;
      }
      b = suite;
    }
    while (a) { const apres = a.nextSibling; a.remove(); a = apres; }
  }
  const api = { fusionner, highlight, langLabel, math, esc, sansHtml };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.SeydamRender = api;
})();
