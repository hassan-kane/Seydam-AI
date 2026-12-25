"""L'interface dans le vrai WebKit (moteur de Safari), au format iPhone.

    python tests/reel/webkit_reel.py DOSSIER_JETABLE

Demande Playwright (webkit). Les captures vont dans DOSSIER_JETABLE/captures."""
import contextlib
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from commun import MDP, Seydam, attendre, dire, verifier  # noqa: E402

T = Path(sys.argv[1]).resolve()
VUES = T / "captures"
VUES.mkdir(parents=True)
# Ce qui sort de l'écran sans pouvoir défiler : page trop large, ou bouton et texte dont une partie est hors de vue
DEBORDE = """() => {
  const L = innerWidth, D = document.documentElement, out = [];
  if (D.scrollWidth > L + 1) out.push('page : ' + D.scrollWidth + ' px pour ' + L);
  for (const e of document.querySelectorAll('body *')) {
    const r = e.getBoundingClientRect(), s = getComputedStyle(e);
    if (!r.width || !r.height || s.visibility === 'hidden' || +s.opacity === 0 || (r.right <= L + 1 && r.left >= -1)) continue;
    if (r.left >= L || r.right <= 0) continue;      // panneau rangé hors de l'écran
    if (!e.matches('button, a, input, select, textarea, label, p, h1, h2, h3, small, b')) continue;
    let p = e, glisse = false;
    while ((p = p.parentElement)) if (/auto|scroll/.test(getComputedStyle(p).overflowX) && p.scrollWidth > p.clientWidth) { glisse = true; break; }
    if (!glisse) out.push(e.tagName.toLowerCase() + (e.id ? '#' + e.id : '') + '.' + String(e.className).slice(0, 40) + ' « ' + (e.textContent || '').trim().slice(0, 40) + ' » ' + Math.round(r.left) + '→' + Math.round(r.right));
  }
  return out.slice(0, 12);
}"""
PASTILLE = """() => { const b = document.querySelector('.mode-switch [aria-selected="true"]').getBoundingClientRect(), t = document.querySelector('.mode-thumb').getBoundingClientRect();
  return Math.abs(b.left - t.left) < 3 && Math.abs(b.right - t.right) < 3; }"""
souci: list[str] = []
derniere: list = []


def suivre(page, ou: list) -> None:
    page.on("pageerror", lambda e: souci.append(f"{ou[0]} : erreur JS : {e}"))
    page.on("console", lambda m: souci.append(f"{ou[0]} : console : {m.text} ({m.location.get('url', '')})") if m.type == "error" else None)
    page.on("response", lambda r: souci.append(f"{ou[0]} : {r.status} {r.url}") if r.status >= 500 or (r.status == 404 and "/ui/" in r.url) else None)




@contextlib.contextmanager
def montrer_echec():
    """En cas d'arrêt, garde l'écran et ce qui a été relevé jusque-là."""
    try:
        yield
    except BaseException:
        print("── relevé avant l'arrêt ──\n" + "\n".join(dict.fromkeys(souci)), flush=True)
        if derniere and not derniere[0].is_closed():
            derniere[0].screenshot(path=VUES / "arret.png")
            print("── texte affiché ──\n" + derniere[0].inner_text("body")[:1500], flush=True)
        raise


with Seydam(T / "données") as S, sync_playwright() as jeu, montrer_echec():
    S.administrateur()
    nav = jeu.webkit.launch()
    print("WebKit", nav.version)
    for appareil in ("iPhone 15", "iPhone SE"):
        for langue in ("fr-FR", "ar"):
            if appareil == "iPhone SE" and langue == "ar":
                continue
            ctx = nav.new_context(**jeu.devices[appareil], locale=langue)
            page, ou = ctx.new_page(), [""]
            page.set_default_timeout(15000)
            derniere[:] = [page]
            suivre(page, ou)
            nom = f"{appareil}, {langue}"

            def voir(quoi: str) -> None:
                """Capture l'écran affiché et note ce qui dépasse."""
                page.wait_for_timeout(450)       # fin des animations
                page.screenshot(path=VUES / (re.sub(r"\W+", "-", f"{nom} {quoi}") + ".png"))
                souci.extend(f"{nom}, {quoi} : dépasse : {x}" for x in page.evaluate(DEBORDE))

            ou[0] = f"{nom}, connexion"
            page.goto(S.base + "/login")
            page.wait_for_selector("#fLogin:not([hidden])")
            voir("connexion")
            page.fill("#lName", "chef")
            page.fill("#lPw", "un mauvais mot de passe")
            page.tap("#fLogin button[type=submit]")
            page.wait_for_selector("#err:not([hidden])")
            souci[:] = [x for x in souci if " 401 " not in x and "status of 401" not in x]       # refus attendu
            voir("connexion refusée")
            page.fill("#lPw", MDP)
            page.tap("#fLogin button[type=submit]")
            page.wait_for_selector("#input")
            attendre(lambda: page.evaluate("document.querySelector('#dot').classList.contains('ready')"), "moteur prêt à l'écran", 30)
            for x in range(6):       # accueil et nouveautés du premier passage
                if not (f := page.query_selector("dialog[open], .modal:not([hidden])")) or not f.is_visible():
                    break
                voir(f"accueil {x}")
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
            dire(f"{nom} : connexion")

            ou[0] = f"{nom}, Discussion"
            voir("Discussion")
            if not page.evaluate(PASTILLE):
                souci.append(f"{nom} : la pastille du sélecteur ne couvre pas l'espace choisi")
            page.fill("#input", "bonjour, explique une variable")
            page.tap("#sendBtn")
            attendre(lambda: page.evaluate("document.querySelector('#messages').innerText.includes('Réponse de test')"), "réponse affichée", 30)
            page.wait_for_selector("#sendBtn:visible")
            voir("réponse")
            for bouton, menu in (("#plusBtn", "#plusMenu"), ("#modelBtn", "#modelMenu"), ("#voixBtn", "#voixMenu"), ("#avisBtn", None)):
                ou[0] = f"{nom}, menu {bouton}"
                if not page.locator(bouton).is_visible():
                    print(f"  {nom} : {bouton} absent de l'écran", flush=True)
                    continue
                page.tap(bouton)
                if menu:
                    page.wait_for_selector(menu + ":visible")
                voir("menu " + bouton)
                page.keyboard.press("Escape")
                page.wait_for_timeout(200)
                if menu and page.locator(menu).is_visible():
                    page.tap(bouton)
            ou[0] = f"{nom}, historique"
            page.tap("#sideOpen")
            page.wait_for_selector("#settingsBtn:visible")
            voir("historique")
            page.tap("#settingsBtn")
            page.wait_for_selector("#settings:visible")
            voir("réglages")
            pages = ["general", "fonctions", "raccourcis", "system", "maj", "about", "account", "models", "providers", "gen", "machine", "voice", "docs", "memory", "web", "tools", "charte",
                     "learn", "machines", "dehors", "org", "gouv", "pilot"]
            for p in pages:
                ou[0] = f"{nom}, réglages {p}"
                page.evaluate("(p) => openSettings(p)", p)
                page.wait_for_timeout(300)
                voir("réglages " + p)
            page.evaluate("document.querySelector('#settings').hidden = true")
            for mode in ("Atelier", "Studio", "Sentinelle", "Chat"):
                ou[0] = f"{nom}, espace {mode}"
                b = page.locator(f"#mode{mode}")
                if b.is_visible():
                    page.evaluate("document.querySelector('.app').classList.remove('side-open')")
                    b.tap()
                    voir("espace " + mode)
                else:
                    print(f"  {nom} : espace {mode} absent de l'écran", flush=True)
            dire(f"{nom} : Discussion, menus, {len(pages)} pages de réglages et espaces ouverts")
            ctx.close()
    nav.close()
    souci = list(dict.fromkeys(souci))
    if souci:
        print("\n".join(souci), flush=True)
    verifier(not souci, "aucune erreur JavaScript, rien ne dépasse de l'écran", f"{len(souci)} souci(s)" if souci else "")
