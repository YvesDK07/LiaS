"""Images jointes aux messages : réduites, gardées sur le PC, données à l'IA au moment de répondre."""
import base64, io, json, os, re, secrets, sys, time

import outils

COTE, MAXI = 1568, 4                               # taille utile aux IA, et nombre d'images relues dans une conversation


def lecteur():
    try:
        from PIL import Image, ImageOps
        return Image, ImageOps
    except ImportError:
        raise outils.Refus("Ferme LiaS avec Éteindre, relance Installer-LiaS.bat, puis réessaie : il manque le lecteur d'images.")


def ranger(dossier, im, nom):
    """Enregistre une image PIL. Efface aussi la position GPS et les autres informations cachées."""
    Image, ImageOps = lecteur()
    if im.width * im.height > 60_000_000:
        raise outils.Refus("Cette image est trop grande.")
    im = ImageOps.exif_transpose(im)
    if im.mode in ("RGBA", "LA", "P"):             # une zone transparente devient blanche, pas noire
        im = im.convert("RGBA")
        fond = Image.new("RGB", im.size, "white")
        fond.paste(im, mask=im.getchannel("A"))
        im = fond
    im = im.convert("RGB")
    im.info = {}                                   # position GPS, appareil, date : rien ne suit l'image
    if max(im.size) > COTE:
        im.thumbnail((COTE, COTE), Image.LANCZOS)
    ident = secrets.token_hex(8)
    dossier.mkdir(parents=True, exist_ok=True)
    im.save(dossier / f"{ident}.jpg", "JPEG", quality=90, subsampling=0)
    petit = im.copy()
    petit.thumbnail((420, 420), Image.LANCZOS)
    s = io.BytesIO()
    petit.save(s, "JPEG", quality=78)
    return {"id": ident, "nom": re.sub(r"\s+", " ", str(nom or "Image")).strip()[:80], "apercu": "data:image/jpeg;base64," + base64.b64encode(s.getvalue()).decode()}


def ajouter(dossier, d):
    Image, _ = lecteur()
    try:
        with Image.open(io.BytesIO(base64.b64decode(d["data"], validate=True)), formats=("JPEG", "PNG", "WEBP", "GIF", "BMP")) as im:
            return ranger(dossier, im, d.get("nom"))
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        raise outils.Refus("Cette image n'a pas pu être lue. Essaie un fichier JPG ou PNG.")


def lire(dossier, ident):
    if not re.fullmatch(r"[0-9a-f]{16}", str(ident)):
        raise outils.Refus("Image introuvable.")
    try:
        return base64.b64encode((dossier / f"{ident}.jpg").read_bytes()).decode()
    except OSError:
        raise outils.Refus("Cette image n'est plus sur ton PC.")


def capturer(dossier):
    """Ouvre l'outil Capture de Windows, puis attend l'image dans le presse-papiers. Lancé seulement par un clic."""
    if sys.platform != "win32":
        raise outils.Refus("La capture marche seulement sous Windows.")
    import ctypes
    lecteur()
    from PIL import ImageGrab
    numero = ctypes.windll.user32.GetClipboardSequenceNumber
    avant = numero()
    try:
        os.startfile("ms-screenclip:")
    except OSError:
        raise outils.Refus("L'outil Capture ne s'ouvre pas. Fais Windows + Maj + S, puis Ctrl + V ici.")
    fin = time.monotonic() + 60
    while time.monotonic() < fin:
        time.sleep(.3)
        if numero() != avant:
            time.sleep(.2)
            try:
                im = ImageGrab.grabclipboard()
            except OSError:                        # le presse-papiers est occupé : on réessaie
                continue
            if hasattr(im, "size"):
                return ranger(dossier, im, "Capture " + time.strftime("%H h %M"))
            avant = numero()
    return {"rien": True}


def nettoyer(dossier, conversations):
    """Au démarrage : efface les images qu'aucune conversation ne montre, vieilles d'un jour au moins."""
    if not dossier.is_dir():
        return
    texte = "".join(json.dumps(c) for c in conversations)
    for p in dossier.glob("*.jpg"):
        try:
            if p.stem not in texte and time.time() - p.stat().st_mtime > 86400:
                p.unlink()
        except OSError:
            pass


def preparer(dossier, messages):
    """Charge les dernières images de la conversation. Les plus anciennes sont seulement citées."""
    reste = MAXI
    for m in reversed(messages):
        ids, m["images"] = m.pop("photos", None) or [], []
        for x in reversed(ids[:MAXI]):
            if reste:
                m["images"].insert(0, lire(dossier, x))
                reste -= 1
        if len(ids) > len(m["images"]):
            m["content"] += "\n\n[Une image envoyée plus tôt n'est plus jointe.]"
    return MAXI - reste


def habiller(f, messages):
    """Met les images au format attendu par chaque service."""
    for m in messages:
        l = m.pop("images", None)
        if not l:
            continue
        if f in ("ollama", "forfait"):
            m["images"] = l
        elif f == "claude":
            m["content"] = [{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": x}} for x in l] + [{"type": "text", "text": m["content"]}]
        else:
            m["content"] = [{"type": "text", "text": m["content"]}] + [{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + x}} for x in l]
