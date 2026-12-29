"""Images des PDF : repère les pages qui en contiennent, et les prépare pour une IA qui sait voir.
pypdfium2 dessine la page entière, schémas compris. Sans lui, on prend les images collées dans la page."""
import base64, functools, hashlib, io, re, threading
from collections import Counter

from outils import Refus

COTE = 1600
VERROU = threading.Lock()                      # le moteur PDF ne supporte pas deux lectures à la fois


def seul(f):
    @functools.wraps(f)
    def g(*a):
        with VERROU:
            return f(*a)
    return g


def moteur():
    try:
        import PIL, pypdfium2  # noqa: F401
        return "page"
    except ImportError:
        pass
    try:
        import PIL, pypdf  # noqa: F401
        return "collees"
    except ImportError:
        return None


def jpeg(im):
    im = im.convert("RGB")
    im.thumbnail((COTE, COTE))
    s = io.BytesIO()
    im.save(s, "JPEG", quality=88)
    return base64.b64encode(s.getvalue()).decode()


def _collees(page):
    """Images d'au moins 40 000 points : écarte icônes et petits logos."""
    sortie = []
    for i in page.images:
        try:
            if i.image and i.image.width * i.image.height >= 40_000 and min(i.image.size) >= 90:
                sortie.append((hashlib.md5(i.data).hexdigest(), i.image))
        except Exception:
            continue
    return sortie


@seul
def analyser(brut):
    """(nombre de pages, pages dont une image mérite d'être lue). Le décor répété de page en page est ignoré."""
    pages, total = {}, 0
    try:
        if moteur() == "page":
            import pypdfium2 as pdfium
            import pypdfium2.raw as c
            pdf = pdfium.PdfDocument(brut)
            total = len(pdf)
            for n in range(total):
                p = pdf[n]
                l, h = p.get_size()
                cles, traits = [], 0
                for o in p.get_objects(max_depth=4):
                    if o.type == c.FPDF_PAGEOBJ_IMAGE:
                        g, b, d, t = (o.get_bounds if hasattr(o, "get_bounds") else o.get_pos)()
                        part = max(0, min(d, l) - max(g, 0)) * max(0, min(t, h) - max(b, 0)) / (l * h or 1)
                        if part >= .05:
                            try:
                                taille = o.get_px_size() if hasattr(o, "get_px_size") else o.get_size()
                            except Exception:
                                taille = (0, 0)
                            cles.append((round(g), round(b), round(d), round(t), *taille))
                    elif o.type == c.FPDF_PAGEOBJ_PATH:
                        traits += 1
                texte = p.get_textpage().get_text_range()
                if traits > 60 and len(texte) < 700:           # schéma dessiné au trait
                    cles.append(("schema", n))
                if len(texte.strip()) < 15 and (cles or traits):       # page scannée
                    cles.append(("scan", n))
                pages[n + 1] = cles
            pdf.close()
        elif moteur():
            from pypdf import PdfReader
            for n, p in enumerate(PdfReader(io.BytesIO(brut)).pages, 1):
                pages[n], total = [k for k, _ in _collees(p)], n
    except Exception:
        return total, []
    vus = Counter(k for l in pages.values() for k in set(l))
    decor = {k for k, v in vus.items() if v >= 4 and v > total * .3}
    return total, [n for n, l in pages.items() if set(l) - decor]


@seul
def rendre(brut, n):
    """Images à montrer à l'IA pour la page n, en JPEG base64."""
    try:
        if moteur() == "page":
            import pypdfium2 as pdfium
            pdf = pdfium.PdfDocument(brut)
            p = pdf[n - 1]
            im = p.render(scale=min(6, COTE / max(p.get_size()))).to_pil()
            pdf.close()
            return [jpeg(im)]
        from pypdf import PdfReader
        return [jpeg(im) for _, im in _collees(PdfReader(io.BytesIO(brut)).pages[n - 1])[:4]]
    except Exception:
        raise Refus(f"La page {n} n'a pas pu être dessinée.")


CONSIGNE = """Tu recopies ce qu'on voit sur une page de document, pour quelqu'un qui ne la voit pas.
Recopie exactement le texte des images, captures d'écran et tableaux : commandes, adresses IP, nombres, noms, ligne par ligne.
Pour un schéma, nomme chaque élément et dis à quoi il est relié.
N'explique rien, ne devine rien. Écris [illisible] pour ce que tu ne peux pas lire avec certitude. Ignore logos, numéros de page et décor."""


def question(nom, n, texte):
    deja = re.sub(r"\s+", " ", texte).strip()[:1500]
    return f"Page {n} de « {nom} ».\n" + (f"Ce texte est déjà connu, ne le recopie pas :\n{deja}\n\nRecopie le contenu des images de la page." if len(deja) > 15 else "Recopie tout le texte de la page.")


def boucle(t, mini=200):
    """Position où le texte se met à répéter le même motif jusqu'à la fin, ou None."""
    for p in range(1, min(300, len(t) // 4) + 1):
        i = len(t) - 1
        while i >= p and t[i] == t[i - p]:
            i -= 1
        if len(t) - 1 - i >= max(mini, 4 * p):
            return i + 1                           # garde le motif une seule fois
    return None


def nettoyer(t):
    """Retire les répétitions en boucle, fréquentes quand un petit modèle lit une image."""
    lignes = []
    for l in t.replace("```", "").split("\n"):
        if l.strip() and lignes[-3:] == [l.rstrip()] * 3:
            continue
        lignes.append(l.rstrip())
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lignes)).strip()[:6000]
