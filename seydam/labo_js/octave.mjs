// Compléments d'Octave écrits pour Seydam : le moteur WebAssembly arrive sans tracés, ni équations différentielles, ni optimisation.
// Chaque « function » devient un fichier du dossier virtuel d'Octave. Les tracés écrivent des lignes que `figures` transforme en SVG.
const M = String.raw`
function y = fft(x, n, d)
  y = tf__(x, nargin > 1 && !isempty(n), ifelse__(nargin > 1, @() n), ifelse__(nargin > 2, @() d), -1);
end
function y = ifft(x, n, d)
  y = tf__(x, nargin > 1 && !isempty(n), ifelse__(nargin > 1, @() n), ifelse__(nargin > 2, @() d), 1);
  if isreal(x) || max(abs(imag(y(:)))) < 1e-14*max(abs(y(:))), if max(abs(imag(y(:)))) <= 1e-12*max(abs(y(:))), y = real(y); end, end
end
function r = ifelse__(c, f)
  r = []; if c, r = f(); end
end
function y = tf__(x, taille, n, d, s)
  if isempty(d), d = find(size(x) > 1, 1); if isempty(d), d = 1; end, end
  if d == 2, x = x.'; end
  if taille, if n > rows(x), x(n, 1) = 0; else x = x(1:n, :); end, end
  y = tfr__(x, s); if s > 0, y /= rows(x); end
  if d == 2, y = y.'; end
end
function y = tfr__(x, s)
  n = rows(x);
  if n <= 1, y = x;
  elseif mod(n, 2) == 0
    a = tfr__(x(1:2:end, :), s); b = exp(s*2i*pi*(0:n/2-1)'/n) .* tfr__(x(2:2:end, :), s); y = [a + b; a - b];
  elseif n < 64
    y = exp(s*2i*pi*mod((0:n-1)'*(0:n-1), n)/n) * x;
  else
    m = 2^nextpow2(2*n - 1); k = (0:n-1)'; w = exp(s*1i*pi*mod(k.^2, 2*n)/n); u = zeros(m, columns(x)); u(1:n, :) = x .* w;
    v = zeros(m, 1); v(1:n) = conj(w); v(m-n+2:m) = conj(w(n:-1:2)); y = tfr__(tfr__(u, -1) .* tfr__(v, -1), 1)/m; y = y(1:n, :) .* w;
  end
end
function y = fft2(x)
  y = fft(fft(x, [], 1), [], 2);
end
function y = ifft2(x)
  y = ifft(ifft(x, [], 1), [], 2);
end
function A = vander(c, n)
  c = c(:); if nargin < 2, n = numel(c); end
  A = c .^ (n-1:-1:0);
end
function [X, Y] = meshgrid(x, y)
  if nargin < 2, y = x; end
  X = repmat(x(:).', numel(y), 1); Y = repmat(y(:), 1, numel(x));
end
function H = hilb(n)
  H = 1 ./ ((1:n)' + (1:n) - 1);
end
function T = toeplitz(c, r)
  if nargin < 2, r = c; end
  c = c(:); r = r(:); m = numel(c); n = numel(r); v = [flipud(r(2:end)); c]; T = zeros(m, n);
  for j = 1:n, T(:, j) = v(n-j+1:n-j+m); end
end
function A = magic(n)
  if mod(n, 2)
    [J, I] = meshgrid(1:n); A = n * mod(I + J - (n+3)/2, n) + mod(I + 2*J - 2, n) + 1;
  elseif mod(n, 4) == 0
    [J, I] = meshgrid(1:n); A = reshape(1:n*n, n, n)'; K = fix(mod(I, 4)/2) == fix(mod(J, 4)/2); A(K) = n*n + 1 - A(K);
  else
    p = n/2; A = magic(p); A = [A, A+2*p^2; A+3*p^2, A+p^2]; k = (n-2)/4; i = (1:p)'; j = [1:k, (n-k+2):n]; A([i; i+p], j) = A([i+p; i], j); i = k+1; j = [1, i]; A([i; i+p], j) = A([i+p; i], j);
  end
end
function o = optimset(varargin)
  o = struct();
  for i = 1:2:numel(varargin)-1, o.(varargin{i}) = varargin{i+1}; end
end
function o = odeset(varargin)
  o = optimset(varargin{:});
end
function [x, fx, info] = fzero(f, x0, varargin)
  if ischar(f), f = str2func(f); end
  if numel(x0) == 1
    a = x0; b = x0; d = max(abs(x0)/50, 0.02); fa = f(a); fb = fa;
    for k = 1:60
      a = x0 - d; b = x0 + d; fa = f(a); fb = f(b);
      if sign(fa) != sign(f(x0)), b = x0; fb = f(b); break; end
      if sign(fb) != sign(f(x0)), a = x0; fa = f(a); break; end
      d = d * 1.6;
    end
  else
    a = x0(1); b = x0(2); fa = f(a); fb = f(b);
  end
  if sign(fa) * sign(fb) > 0, error("fzero: not a valid initial bracketing.  function values at interval endpoints must differ in sign"); end
  for k = 1:300
    if fa == 0, b = a; fb = fa; end
    if fb == 0 || abs(b - a) <= 2*eps*max(1, abs(b)), break; end
    s = b - fb*(b-a)/(fb-fa); m = (a+b)/2;
    if mod(k, 3) == 0 || !(s > min(a, b) && s < max(a, b)), s = m; end
    fs = f(s);
    if sign(fs) == sign(fa), a = s; fa = fs; else b = s; fb = fs; end
  end
  if abs(fa) < abs(fb), b = a; fb = fa; end
  x = b; fx = fb; info = 1;
end
function [x, fv, info] = fminsearch(f, x0, varargin)
  if ischar(f), f = str2func(f); end
  n = numel(x0); S = repmat(x0(:), 1, n+1); v = zeros(1, n+1); g = @(p) f(reshape(p, size(x0)));
  for i = 1:n, if S(i, i+1) == 0, S(i, i+1) = 0.05; else S(i, i+1) *= 1.05; end, end
  for i = 1:n+1, v(i) = g(S(:, i)); end
  info = 0;
  for k = 1:400*n
    [v, o] = sort(v); S = S(:, o);
    if max(max(abs(S - S(:, 1)))) < 1e-8 && max(abs(v - v(1))) < 1e-10, info = 1; break; end
    c = mean(S(:, 1:n), 2); r = 2*c - S(:, end); fr = g(r);
    if fr < v(1)
      e = 3*c - 2*S(:, end); fe = g(e);
      if fe < fr, S(:, end) = e; v(end) = fe; else S(:, end) = r; v(end) = fr; end
    elseif fr < v(n)
      S(:, end) = r; v(end) = fr;
    else
      if fr < v(end), q = (c + r)/2; else q = (c + S(:, end))/2; end
      fq = g(q);
      if fq < min(fr, v(end)), S(:, end) = q; v(end) = fq;
      else for i = 2:n+1, S(:, i) = (S(:, 1) + S(:, i))/2; v(i) = g(S(:, i)); end, end
    end
  end
  x = reshape(S(:, 1), size(x0)); fv = v(1);
end
function [x, fv, info] = fminbnd(f, a, b, varargin)
  if ischar(f), f = str2func(f); end
  r = (sqrt(5) - 1)/2; c = b - r*(b-a); d = a + r*(b-a); fc = f(c); fd = f(d);
  while abs(b - a) > 1e-9*max(1, abs(a) + abs(b))
    if fc < fd, b = d; d = c; fd = fc; c = b - r*(b-a); fc = f(c); else a = c; c = d; fc = fd; d = a + r*(b-a); fd = f(d); end
  end
  x = (a+b)/2; fv = f(x); info = 1;
end
function [x, fv, info] = fminunc(f, x0, varargin)
  [x, fv, info] = fminsearch(f, x0);
end
function [x, fx, info] = fsolve(f, x0, varargin)
  if ischar(f), f = str2func(f); end
  x = x0; fx = f(x); info = 0;
  for k = 1:200
    if norm(fx(:)) < 1e-12, info = 1; break; end
    J = zeros(numel(fx), numel(x));
    for i = 1:numel(x), h = 1e-7*max(1, abs(x(i))); y = x; y(i) += h; J(:, i) = (f(y)(:) - fx(:))/h; end
    d = reshape(-pinv(J)*fx(:), size(x)); t = 1;
    while t > 1e-6 && norm(f(x + t*d)(:)) > (1 - 1e-4*t)*norm(fx(:)), t /= 2; end
    x += t*d; fx = f(x);
    if norm(t*d(:)) < 1e-12*max(1, norm(x(:))), info = norm(fx(:)) < 1e-6; break; end
  end
end
function varargout = ode45(f, T, y0, varargin)
  if ischar(f), f = str2func(f); end
  rt = 1e-4; at = 1e-6;
  if numel(varargin) && isstruct(varargin{1})
    o = varargin{1};
    if isfield(o, "RelTol"), rt = o.RelTol; end
    if isfield(o, "AbsTol"), at = max(o.AbsTol); end
  end
  C = [0 1/5 3/10 4/5 8/9 1 1];
  A = [0 0 0 0 0 0; 1/5 0 0 0 0 0; 3/40 9/40 0 0 0 0; 44/45 -56/15 32/9 0 0 0; 19372/6561 -25360/2187 64448/6561 -212/729 0 0; 9017/3168 -355/33 46732/5247 49/176 -5103/18656 0; 35/384 0 500/1113 125/192 -2187/6784 11/84];
  E = [71/57600 0 -71/16695 71/1920 -17253/339200 22/525 -1/40];
  t = T(1); y = y0(:); s = sign(T(end) - t); h = abs(T(end) - t)/100; tt = t; Y = y.'; K = zeros(numel(y), 7); K(:, 1) = f(t, y)(:);
  D = K(:, 1).';
  while s*(T(end) - t) > 1e-12*max(1, abs(T(end)))
    h = min(h, abs(T(end) - t));
    for i = 2:7, K(:, i) = f(t + s*h*C(i), y + s*h*K(:, 1:i-1)*A(i, 1:i-1).')(:); end
    z = y + s*h*K(:, 1:6)*A(7, :).'; e = norm(h*K*E.' ./ (at + rt*max(abs(y), abs(z))), Inf);
    if !(e > 1)
      t += s*h; y = z; K(:, 1) = K(:, 7); tt(end+1, 1) = t; Y(end+1, :) = y.'; D(end+1, :) = K(:, 1).';
    end
    if isnan(e), error("ode45: the solution is not finite at t = %g", t); end
    h *= min(4, max(0.2, 0.9*max(e, 1e-10)^(-0.2)));
    if h < 1e-14*max(1, abs(t)), error("ode45: step size became too small at t = %g", t); end
  end
  if numel(T) > 2 || numel(tt) < 200
    if numel(T) > 2, q = T(:); else q = linspace(T(1), T(end), 201).'; end
    R = zeros(numel(q), columns(Y));
    for i = 1:numel(q)
      k = min(numel(tt) - 1, max(1, sum(s*tt <= s*q(i)))); H = tt(k+1) - tt(k); u = (q(i) - tt(k))/H;
      R(i, :) = (1+2*u)*(1-u)^2*Y(k, :) + u*(1-u)^2*H*D(k, :) + u^2*(3-2*u)*Y(k+1, :) + u^2*(u-1)*H*D(k+1, :);
    end
    tt = q; Y = R;
  end
  if nargout == 1, varargout{1} = struct("x", tt.', "y", Y.'); else varargout = {tt, Y}; end
end
function [x, info, msg] = lsode(f, x0, t, varargin)
  if iscell(f), f = f{1}; end
  if ischar(f), f = str2func(f); end
  t = t(:); if numel(t) == 2, q = [t(1); mean(t); t(2)]; else q = t; end
  [~, x] = ode45(@(s, y) f(y, s)(:), q, x0, struct("RelTol", 1e-8, "AbsTol", 1e-10));
  if numel(t) == 2, x = x([1 3], :); end
  info = 2; msg = "successful exit";
end
function varargout = ode23(varargin)
  [varargout{1:max(1, nargout)}] = ode45(varargin{:});
end
function varargout = ode15s(varargin)
  [varargout{1:max(1, nargout)}] = ode45(varargin{:});
end
function dessin__(varargin)
  f = fopen("/seydam/dessin.txt", "a");
  for i = 1:numel(varargin)
    v = varargin{i};
    if ischar(v), fprintf(f, "%s", strrep(strrep(v, "\n", " "), "|", "/")); else fprintf(f, "%.7g,", double(real(v(:)))); end
    fprintf(f, "|");
  end
  fprintf(f, "\n"); fclose(f);
end
function courbes__(sorte, a)
  i = 1;
  if numel(a) && isscalar(a{1}) && ishghandle__(a{1}), a(1) = []; end
  while i <= numel(a)
    x = a{i}; i++; y = [];
    if i <= numel(a) && isnumeric(a{i}), y = a{i}; i++; end
    if isempty(y), y = x; if isvector(y), y = y(:); end, x = (1:rows(y)).'; end
    st = "";
    if i <= numel(a) && ischar(a{i}) && !any(strcmpi(a{i}, {"linewidth", "color", "markersize", "displayname", "marker", "linestyle", "markerfacecolor"})), st = a{i}; i++; end
    nomc = "";
    while i < numel(a) && ischar(a{i})
      if strcmpi(a{i}, "displayname"), nomc = a{i+1}; elseif strcmpi(a{i}, "color") && ischar(a{i+1}), st = [st a{i+1}(1)]; end
      i += 2;
    end
    if isvector(x) && isvector(y), dessin__(sorte, x, y, st, nomc);
    else
      if isvector(y), y = y(:); end
      if isvector(x) && numel(x) != rows(y), y = y.'; end
      for k = 1:columns(y), if isvector(x), dessin__(sorte, x, y(:, k), st, nomc); else dessin__(sorte, x(:, k), y(:, k), st, nomc); end, end
    end
  end
end
function r = ishghandle__(x)
  r = false;
end
function varargout = plot(varargin)
  courbes__("courbe", varargin); if nargout, varargout{1} = 1; end
end
function semilogy(varargin)
  courbes__("courbe", varargin); dessin__("logy");
end
function semilogx(varargin)
  courbes__("courbe", varargin); dessin__("logx");
end
function loglog(varargin)
  courbes__("courbe", varargin); dessin__("logx"); dessin__("logy");
end
function scatter(x, y, varargin)
  dessin__("courbe", x, y, "o", "");
end
function stem(varargin)
  courbes__("tige", varargin(cellfun(@isnumeric, varargin)));
end
function bar(varargin)
  courbes__("barre", varargin(cellfun(@isnumeric, varargin)));
end
function varargout = hist(y, n, varargin)
  if nargin < 2, n = 10; end
  y = y(:); if isscalar(n), d = (max(y) - min(y))/n; if d == 0, d = 1; end, c = min(y) + d*((1:n) - 0.5); else c = n(:).'; end
  [~, k] = min(abs(y - c), [], 2); h = accumarray(k, 1, [numel(c), 1]).';
  if nargout, varargout = {h, c}; else dessin__("barre", c, h, "", ""); end
end
function histogram(y, varargin)
  hist(y, varargin{cellfun(@isnumeric, varargin)});
end
function fplot(f, l, varargin)
  if nargin < 2, l = [-5 5]; end
  if ischar(f), f = str2func(["@(x) " f]); end
  x = linspace(l(1), l(2), 300); dessin__("courbe", x, arrayfun(f, x), "", "");
end
function varargout = figure(varargin)
  dessin__("figure"); if nargout, varargout{1} = 1; end
end
function varargout = subplot(varargin)
  dessin__("figure"); if nargout, varargout{1} = 1; end
end
function hold(varargin)
  if nargin && strcmp(varargin{1}, "off"), dessin__("lache"); else dessin__("tient"); end
end
function title(s, varargin)
  dessin__("titre", s);
end
function xlabel(s, varargin)
  dessin__("nomx", s);
end
function ylabel(s, varargin)
  dessin__("nomy", s);
end
function legend(varargin)
  if numel(varargin) && iscell(varargin{1}), varargin = varargin{1}; end
  v = varargin(cellfun(@ischar, varargin)); k = find(strcmpi(v, "location")); if numel(k), v(k(1):end) = []; end
  dessin__("legende", v{:});
end
function varargout = axis(varargin)
  if nargin && isnumeric(varargin{1}), a = varargin{1}; dessin__("bornex", a(1:2)); if numel(a) > 3, dessin__("borney", a(3:4)); end
  elseif nargin && strcmp(varargin{1}, "equal"), dessin__("egal"); end
  if nargout, varargout{1} = [0 1 0 1]; end
end
function xlim(a)
  dessin__("bornex", a);
end
function ylim(a)
  dessin__("borney", a);
end
function grid(varargin)
end
function drawnow(varargin)
end
function close(varargin)
end
function clf(varargin)
end
function varargout = gca()
  varargout{1} = 1;
end
function varargout = gcf()
  varargout{1} = 1;
end
function print(varargin)
end
function surf(varargin)
  error("Les tracés en relief n'existent pas ici : utilise Python (matplotlib) ou R.");
end
function mesh(varargin)
  surf();
end
function contour(varargin)
  surf();
end
function plot3(varargin)
  surf();
end
function pkg(varargin)
end
`;

/** nom du fichier → texte */
export const fonctions = () => Object.fromEntries(M.trim().split(/\n(?=function )/).map((f) => [f.match(/^function\s+(?:[^=(\n]*=\s*)?(\w+)/)[1], f + '\n']));

const TEINTES = ['#0072bd', '#d95319', '#b8860b', '#7e2f8e', '#4d8c1e', '#0891b2', '#a2142f'], LETTRES = { b: '#0000ff', r: '#d62020', g: '#138a13', k: '#111111', m: '#b000b0', c: '#0891b2', y: '#b8860b' };
const esc = (x) => String(x).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' })[c]);
const nb = (v) => (v === 0 ? '0' : Math.abs(v) >= 1e5 || Math.abs(v) < 1e-3 ? v.toExponential(1).replace('e+', 'e') : String(+v.toPrecision(5)));
function graduations(a, b, log) {
  if (log) { const L = []; for (let e = Math.ceil(a - 1e-9); e <= b + 1e-9; e += Math.max(1, Math.ceil((b - a) / 7))) L.push(e); if (L.length > 1) return L; }
  const p = 10 ** Math.floor(Math.log10((b - a) / 6)), pas = [1, 2, 5, 10].map((k) => k * p).find((s) => (b - a) / s <= 7), L = [];
  for (let k = Math.ceil(a / pas - 1e-9); k * pas <= b + pas * 1e-9; k++) L.push(k * pas); return L;
}
function svg(F) {
  const W = 700, H = 440, g = 66, d = 18, h = F.titre ? 40 : 18, B = 52, lx = (v) => (F.logx ? Math.log10(v) : v), ly = (v) => (F.logy ? Math.log10(v) : v);
  const T = F.traces.map((t) => ({ ...t, P: t.x.map((x, i) => [lx(x), ly(t.y[i])]) })), ok = (p) => Number.isFinite(p[0]) && Number.isFinite(p[1]), P = T.flatMap((t) => t.P.filter(ok)); if (!P.length) return null;
  const borne = (k, fixe, log) => { if (fixe) return fixe.map(log); let a = Infinity, b = -Infinity; for (const p of P) { a = Math.min(a, p[k]); b = Math.max(b, p[k]); } if (k && T.some((t) => t.sorte !== 'courbe')) { a = Math.min(a, 0); b = Math.max(b, 0); } const m = a === b ? Math.abs(a) * 0.1 || 1 : k ? (b - a) * 0.05 : 0; return [a - (a === 0 && k && T.some((t) => t.sorte === 'barre') ? 0 : m), b + m]; };
  let [x0, x1] = borne(0, F.bornex, lx), [y0, y1] = borne(1, F.borney, ly);
  const barres = T.filter((t) => t.sorte === 'barre'), ecart = barres.length ? Math.min(...barres.flatMap((t) => t.P.slice(1).map((p, i) => Math.abs(p[0] - t.P[i][0]))).filter((e) => e > 0), Infinity) : 0, l = Number.isFinite(ecart) ? ecart : 1;
  if (barres.length && !F.bornex) { x0 -= l * 0.6; x1 += l * 0.6; }
  if (F.egal) { const u = Math.max((x1 - x0) / (W - g - d), (y1 - y0) / (H - h - B)), cx = (x0 + x1) / 2, cy = (y0 + y1) / 2; x0 = cx - u * (W - g - d) / 2; x1 = cx + u * (W - g - d) / 2; y0 = cy - u * (H - h - B) / 2; y1 = cy + u * (H - h - B) / 2; }
  const X = (v) => g + (v - x0) / (x1 - x0) * (W - g - d), Y = (v) => H - B - (v - y0) / (y1 - y0) * (H - h - B), r = (v) => Math.max(-9999, Math.min(9999, v)).toFixed(1), S = [];
  for (const v of graduations(x0, x1, F.logx)) S.push(`<path d="M${r(X(v))} ${h}V${H - B}" stroke="#e3e6ea"/><text x="${r(X(v))}" y="${H - B + 17}" text-anchor="middle">${nb(F.logx ? 10 ** v : v)}</text>`);
  for (const v of graduations(y0, y1, F.logy)) S.push(`<path d="M${g} ${r(Y(v))}H${W - d}" stroke="#e3e6ea"/><text x="${g - 7}" y="${r(Y(v) + 4)}" text-anchor="end">${nb(F.logy ? 10 ** v : v)}</text>`);
  S.push(`<clipPath id="z"><rect x="${g}" y="${h}" width="${W - g - d}" height="${H - h - B}"/></clipPath><g clip-path="url(#z)">`);
  let libre = 0;
  T.forEach((t) => {
    const lettre = (t.style.match(/[brgkmcy]/) || [])[0], c = t.teinte = LETTRES[lettre] || TEINTES[libre++ % TEINTES.length], marque = /[o*+.xsd^v]/.test(t.style), trait = !marque || /-|:/.test(t.style), tirets = /--/.test(t.style) ? '8 5' : /-\./.test(t.style) ? '8 4 2 4' : /:/.test(t.style) ? '2 4' : '';
    if (t.sorte === 'barre') { const w = l * 0.8 / barres.length, k = barres.indexOf(t); for (const p of t.P.filter(ok)) S.push(`<rect x="${r(X(p[0] - l * 0.4 + k * w))}" y="${r(Math.min(Y(p[1]), Y(0)))}" width="${r(X(w) - X(0))}" height="${r(Math.abs(Y(p[1]) - Y(0)))}" fill="${c}"/>`); return; }
    if (t.sorte === 'tige') { for (const p of t.P.filter(ok)) S.push(`<path d="M${r(X(p[0]))} ${r(Y(0))}V${r(Y(p[1]))}" stroke="${c}"/><circle cx="${r(X(p[0]))}" cy="${r(Y(p[1]))}" r="4" fill="#fff" stroke="${c}"/>`); return; }
    if (trait) { let q = '', leve = true; const pas = Math.max(1, Math.floor(t.P.length / 4000)); t.P.forEach((p, i) => { if (i % pas && i < t.P.length - 1) return; if (!ok(p)) { leve = true; return; } q += `${leve ? 'M' : 'L'}${r(X(p[0]))} ${r(Y(p[1]))}`; leve = false; }); S.push(`<path d="${q}" fill="none" stroke="${c}" stroke-width="2" stroke-linejoin="round"${tirets ? ` stroke-dasharray="${tirets}"` : ''}/>`); }
    if (marque) for (const p of t.P.filter(ok).slice(0, 5000)) S.push(`<circle cx="${r(X(p[0]))}" cy="${r(Y(p[1]))}" r="${/\./.test(t.style.replace('-.', '')) ? 2 : 3.6}" fill="${/[.*+x]/.test(t.style) ? c : 'none'}" stroke="${c}" stroke-width="1.5"/>`);
  });
  S.push(`</g><rect x="${g}" y="${h}" width="${W - g - d}" height="${H - h - B}" fill="none" stroke="#444"/>`);
  if (F.titre) S.push(`<text x="${(W + g - d) / 2}" y="25" text-anchor="middle" font-size="16" font-weight="600">${esc(F.titre)}</text>`);
  if (F.nomx) S.push(`<text x="${(W + g - d) / 2}" y="${H - 12}" text-anchor="middle" font-size="14">${esc(F.nomx)}</text>`);
  if (F.nomy) S.push(`<text transform="translate(17 ${(H - B + h) / 2}) rotate(-90)" text-anchor="middle" font-size="14">${esc(F.nomy)}</text>`);
  const noms = T.map((t, i) => [F.legende?.[i] || (F.legende ? t.nom : ''), t.teinte]).filter((x) => x[0]);
  if (noms.length) { const w = 44 + 7.4 * Math.max(...noms.map((x) => x[0].length)); S.push(`<g transform="translate(${W - d - w - 8} ${h + 8})"><rect width="${w}" height="${noms.length * 19 + 8}" fill="#fff" fill-opacity=".9" stroke="#bbb"/>${noms.map(([n, c], i) => `<path d="M8 ${i * 19 + 14}h22" stroke="${c}" stroke-width="2.5"/><text x="36" y="${i * 19 + 18}">${esc(n)}</text>`).join('')}</g>`); }
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}" font-family="system-ui,sans-serif" font-size="12" fill="#222"><rect width="${W}" height="${H}" fill="#fff"/>${S.join('')}</svg>`;
}
/** lignes écrites par les tracés → dessins SVG, au plus douze */
export function figures(texte) {
  const L = []; let F = null; const neuve = () => { F = { traces: [], tient: false }; L.push(F); }, N = (s) => s.split(',').slice(0, -1).map((x) => (x === 'Inf' ? Infinity : x === '-Inf' ? -Infinity : Number(x)));
  for (const l of texte.split('\n')) {
    const [k, ...a] = l.split('|').slice(0, -1); if (!k) continue;
    if (k === 'figure') { neuve(); continue; }
    if (!F) neuve();
    if (k === 'courbe' || k === 'barre' || k === 'tige') { const t = { sorte: k, x: N(a[0]), y: N(a[1]), style: a[2] || '', nom: a[3] || '', lot: F.lot }; F.traces.push(t); }
    else if (k === 'tient') F.tient = true; else if (k === 'lache') F.tient = false;
    else if (k === 'legende') F.legende = a; else if (k === 'bornex' || k === 'borney') F[k] = N(a[0]); else if (['titre', 'nomx', 'nomy'].includes(k)) F[k] = a[0]; else F[k] = true;
  }
  return L.map(svg).filter(Boolean).slice(0, 12);
}
