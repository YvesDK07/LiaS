"""Outils de LiaS : Internet et fichiers du PC.
Règles : lecture limitée aux dossiers choisis, secrets toujours exclus, aucune action sans accord."""
import collections, difflib, http.client, io, ipaddress, json, os, re, shutil, socket, ssl, subprocess, time, unicodedata, zipfile
import urllib.parse, urllib.request
from html.parser import HTMLParser
from pathlib import Path

DOSSIER_LIAS = Path.home() / ".lias"
CORBEILLE = DOSSIER_LIAS / "corbeille"
ICI = Path(__file__).resolve().parent
INTERDITS = {".escale", ".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", ".lias", "appdata", ".git", "openvpn",
             "system volume information", "$recycle.bin", "windows", ".password-store"}
SECRETS = re.compile(r"^(\.env.*|id_(rsa|dsa|ecdsa|ed25519).*|\.netrc|\.npmrc|\.pypirc|\.git-credentials|.*credentials?(\..*)?"
                     r"|.*\.(pem|key|pfx|p12|kdbx?|ovpn|ppk|jks|keystore|gpg|asc))$", re.I)
IGNORES = {"program files", "program files (x86)", "programdata", "recovery", "msocache", "site-packages", "node_modules", "__pycache__", "venv", ".venv", "target", "build", "dist"}
TEXTE = {".md", ".txt", ".csv", ".json", ".py", ".java", ".c", ".h", ".cpp", ".cs", ".js", ".ts", ".html", ".css", ".sql", ".xml",
         ".yml", ".yaml", ".vhd", ".vhdl", ".lua", ".luau", ".sh", ".ps1", ".log", ".conf", ".ini", ".tex", ".toml", ".ipynb"}
EXECUTABLES = {".bat", ".cmd", ".ps1", ".exe", ".vbs", ".js", ".msi", ".lnk", ".scr", ".reg", ".hta", ".sh", ".py"}
INVISIBLES = re.compile("[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f-\u009f\u200b-\u200f\u202a-\u202e\u2060-\u2069\ufeff]")


class Refus(Exception):
    """Message destiné au modèle et à l'utilisateur."""


def montrer(s):
    """Rend visibles les caractères qui pourraient tromper la lecture d'une demande d'accord."""
    return INVISIBLES.sub(lambda m: f"[U+{ord(m[0]):04X}]", str(s))


# ---------- fichiers ----------
PRIVES = []                                        # dossiers de MyBrain fermés à toutes les IA, même avec Mon PC


def verifier(chemin, dossiers, existe=True):
    s = str(chemin).strip()
    if not s or INVISIBLES.search(s):
        raise Refus("Chemin invalide.")
    # chemins réseau ou de périphérique : y toucher suffirait à envoyer tes identifiants Windows
    if s.replace("\\", "/").startswith("//") or ":" in s[2:] or (len(s) > 1 and s[1] == ":" and not s[0].isalpha()):
        raise Refus("Les chemins réseau et spéciaux sont interdits.")
    p = Path(s)
    if not p.is_absolute():
        if len(dossiers) != 1:
            raise Refus("Donne le chemin complet.")
        p = Path(dossiers[0]) / p
    try:
        p = p.resolve()                    # suit les liens avant de vérifier
        racines = [Path(d).resolve() for d in dossiers]
    except (OSError, RuntimeError):
        raise Refus("Chemin illisible.")
    if not any(p == r or r in p.parents for r in racines):
        raise Refus("Ce chemin est hors des dossiers autorisés.")
    if any(x.lower().rstrip(". ") in INTERDITS for x in p.parts) or SECRETS.match(p.name.rstrip(". ")) or p == ICI or ICI in p.parents:
        raise Refus("Cet emplacement est protégé.")
    if any(p == x or x in p.parents for x in PRIVES):
        raise Refus("Ce dossier de MyBrain est privé.")
    if existe and not p.exists():
        raise Refus("Fichier ou dossier introuvable.")
    return p


def visible(p, dossiers):
    try:
        return verifier(p, dossiers)
    except Refus:
        return None


def dossier_acceptable(chemin):
    s = str(chemin).strip().strip('"')
    p = verifier(s, [s])
    if not Path(s).is_absolute() or not p.is_dir():
        raise Refus("Ce dossier n'existe pas. Colle son chemin complet.")
    return str(p)


def lire_pdf(flux, debut, limite):
    try:
        from pypdf import PdfReader
    except ImportError:
        raise Refus("Pour lire les PDF, l'utilisateur doit taper dans PowerShell : py -m pip install pypdf")
    morceaux, taille = [], 0
    try:
        for i, page in enumerate(PdfReader(flux).pages, 1):
            t = f"[page {i}]\n{page.extract_text() or ''}\n"
            morceaux.append(t)
            taille += len(t)
            if taille > debut + limite + 1:
                break
    except Exception:
        raise Refus("Ce PDF est illisible ou protégé.")
    t = "".join(morceaux)
    if len(re.sub(r"\[page \d+\]|\s", "", t)) < 20:
        raise Refus("Ce PDF ne contient pas de texte. C'est sans doute un scan.")
    return t


def lire_office(p):
    motif = {".docx": r"word/document\.xml", ".pptx": r"ppt/slides/slide\d+\.xml"}[p.suffix.lower()]
    try:
        with zipfile.ZipFile(p) as z:
            infos = sorted((i for i in z.infolist() if re.fullmatch(motif, i.filename)),
                           key=lambda i: int((re.findall(r"\d+", i.filename) or [0])[-1]))
            if sum(i.file_size for i in infos) > 40_000_000:
                raise Refus("Fichier trop gros.")
            xml = "\n\n".join(z.read(i).decode("utf-8", "replace") for i in infos)
    except (zipfile.BadZipFile, OSError):
        raise Refus("Fichier illisible.")
    import html
    xml = re.sub(r"</(w|a):p>", "\n", xml)
    return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"<(w|a):(tab|br)[^>]*>", " ", xml)))


def lire_classeur(p):
    """Texte d'un fichier Excel : une ligne par ligne, cellules séparées par des points-virgules."""
    import datetime
    import xml.etree.ElementTree as ET
    try:
        with zipfile.ZipFile(p) as z:
            if sum(i.file_size for i in z.infolist()) > 80_000_000:
                raise Refus("Fichier trop gros.")

            def xml(nom):
                brut = z.read(nom)
                if b"<!DOCTYPE" in brut[:2000]:
                    raise Refus("Fichier illisible.")
                return ET.fromstring(brut)
            noms = set(z.namelist())
            q = lambda e: e.tag.rsplit("}", 1)[-1]
            texte = lambda e: "".join(t.text or "" for t in e.iter() if q(t) == "t")
            communs = [texte(x) for x in xml("xl/sharedStrings.xml")] if "xl/sharedStrings.xml" in noms else []
            dates = set()
            if "xl/styles.xml" in noms:
                st = xml("xl/styles.xml")
                perso = {e.get("numFmtId") for e in st.iter() if q(e) == "numFmt" and re.search(r"[ymdj]", re.sub(r'"[^"]*"|\[[^]]*]', "", e.get("formatCode", "")).lower())}
                formats = next((e for e in st if q(e) == "cellXfs"), [])
                dates = {str(i) for i, e in enumerate(formats) if e.get("numFmtId") in perso | {str(n) for n in range(14, 23)}}
            liens = {e.get("Id"): e.get("Target") for e in xml("xl/_rels/workbook.xml.rels")}
            sortie = []
            for f in (e for e in xml("xl/workbook.xml").iter() if q(e) == "sheet"):
                cible = liens.get(next((v for k, v in f.attrib.items() if k.endswith("}id")), ""), "")
                cible = cible.lstrip("/") if cible.startswith("/") else "xl/" + cible
                if cible not in noms:
                    continue
                sortie.append(f"[feuille {f.get('name')}]")
                for ligne in (e for e in xml(cible).iter() if q(e) == "row"):
                    cases = {}
                    for c in ligne:
                        col = 0
                        for x in re.match(r"[A-Z]*", c.get("r", ""))[0]:
                            col = col * 26 + ord(x) - 64
                        v = next((x.text or "" for x in c if q(x) == "v"), "")
                        if c.get("t") == "s":
                            v = communs[int(v)] if v else ""
                        elif c.get("t") == "inlineStr":
                            v = texte(c)
                        elif c.get("t") == "b":
                            v = "vrai" if v == "1" else "faux"
                        elif v and c.get("t") in (None, "n"):
                            n = float(v)
                            if c.get("s") in dates and 1 <= n < 2_900_000:
                                j = datetime.datetime(1899, 12, 30) + datetime.timedelta(n)
                                v = f"{j:%d/%m/%Y}" + (f" {j:%H:%M}" if n % 1 else "")
                            else:
                                v = f"{n:.12g}".replace(".", ",") if "e" not in f"{n:.12g}" else v
                        cases[col or len(cases) + 1] = v
                    if any(cases.values()):
                        cellules = [cases.get(i, "") for i in range(1, min(max(cases), 200) + 1)]
                        sortie.append(";".join('"' + x.replace('"', '""') + '"' if re.search(r'[;"\n]', x) else x for x in cellules))
    except (zipfile.BadZipFile, OSError, ET.ParseError, KeyError, IndexError, ValueError, OverflowError):
        raise Refus("Fichier illisible.")
    return "\n".join(re.sub(r"\n", " ", x) for x in sortie)


def contenu(p, debut=0, limite=1 << 30):
    ext, taille = p.suffix.lower(), p.stat().st_size
    if taille > (50_000_000 if ext in (".pdf", ".docx", ".pptx", ".xlsx") else 5_000_000):
        raise Refus("Fichier trop gros.")
    if ext == ".pdf":
        with p.open("rb") as f:
            return lire_pdf(f, debut, limite)
    if ext in (".docx", ".pptx"):
        return lire_office(p)
    if ext == ".xlsx":
        return lire_classeur(p)
    brut = p.read_bytes()
    if b"\0" in brut[:4096]:
        raise Refus("Ce n'est pas un fichier texte.")
    try:
        return brut.decode("utf-8-sig")
    except UnicodeDecodeError:
        return brut.decode("cp1252", "replace")


def tranche(t, debut, limite):
    debut = max(0, int(debut or 0))
    fin = debut + limite
    return t[debut:fin] + (f"\n[Suite disponible avec debut={fin}]" if len(t) > fin else "")


def lister(p, dossiers):
    if not p.is_dir():
        raise Refus("Ce n'est pas un dossier.")
    lignes = []
    for x in sorted(p.iterdir(), key=lambda x: (not x.is_dir(), x.name.lower())):
        if visible(x, dossiers):
            lignes.append(("[dossier] " if x.is_dir() else "") + x.name)
        if len(lignes) == 200:
            lignes.append("[Liste coupée à 200 éléments]")
            break
    return f"{p}\n" + "\n".join(lignes)


def simple(s):
    return "".join(c for c in unicodedata.normalize("NFD", s.lower()) if not unicodedata.combining(c))


def chercher(mots, racines, dossiers):
    mots = [m for m in re.split(r"\W+", simple(mots)) if len(m) > 1][:8]
    if not mots:
        raise Refus("Donne au moins un mot.")
    fin, trouves, file = time.monotonic() + 15, [], collections.deque(map(str, racines))
    while file and time.monotonic() < fin:         # en largeur : les dossiers proches d'abord
        d = file.popleft()
        try:
            with os.scandir(d) as entrees:
                entrees = list(entrees)
        except OSError:
            continue
        noms = []
        for x in entrees:
            try:
                if x.is_dir(follow_symlinks=False):
                    if x.name.lower() not in INTERDITS | IGNORES and not x.name.startswith("."):
                        file.append(x.path)
                else:
                    noms.append(x.name)
            except OSError:
                pass
        if noms:
            for n in noms:
                if time.monotonic() > fin:
                    break
                p = Path(d) / n
                nom = simple(n)
                score, extrait = 4 * sum(m in nom for m in mots), ""
                try:
                    if p.suffix.lower() in TEXTE and p.stat().st_size < 1_000_000 and visible(p, dossiers):
                        t = p.read_text("utf-8", "replace")
                        s = simple(t)
                        presents = [m for m in mots if m in s]
                        score += 2 * len(presents) + min(3, sum(s.count(m) for m in presents) / 5)
                        if presents:
                            i = max(0, s.find(presents[0]) - 100)
                            extrait = " ".join(t[i:i + 300].split())
                except OSError:
                    continue
                if score and visible(p, dossiers):
                    trouves.append((score, str(p), extrait))
    trouves.sort(key=lambda x: -x[0])
    if not trouves:
        return "Aucun fichier trouvé. Essaie d'autres mots."
    coupe = "\n[Recherche arrêtée après 15 s, résultats partiels]" if time.monotonic() > fin else ""
    return "\n\n".join(p + ("\n" + e if e else "") for _, p, e in trouves[:12]) + coupe


# ---------- Internet ----------
class Texte(HTMLParser):
    SAUTE = {"script", "style", "noscript", "svg", "nav", "footer", "template", "form"}
    BLOC = {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "pre", "section", "article", "table"}

    def __init__(self):
        super().__init__()
        self.out, self.saut, self.titre, self.dans_titre = [], 0, "", False

    def handle_starttag(self, t, a):
        self.saut += t in self.SAUTE
        self.dans_titre = t == "title"
        if t in self.BLOC:
            self.out.append("\n")

    def handle_endtag(self, t):
        if t in self.SAUTE and self.saut:
            self.saut -= 1
        self.dans_titre = False
        if t in self.BLOC:
            self.out.append("\n")

    def handle_data(self, d):
        if self.dans_titre:
            self.titre += d
        elif not self.saut:
            self.out.append(d)


def adresse_publique(hote, port):
    try:
        ips = {x[4][0] for x in socket.getaddrinfo(hote, port, type=socket.SOCK_STREAM)}
    except (OSError, UnicodeError):
        raise Refus("Site introuvable.")
    for ip in ips:
        a = ipaddress.ip_address(ip.split("%")[0])
        a = getattr(a, "ipv4_mapped", None) or a
        if not a.is_global or a.is_multicast:      # box, réseau local, services du PC
            raise Refus("Les adresses du réseau local sont interdites.")
    return sorted(ips, key=lambda i: ":" in i)[0]


def telecharger(url, limite=4_000_000):
    for _ in range(5):
        u = urllib.parse.urlsplit(url)
        if u.scheme not in ("http", "https") or not u.hostname or u.username or u.port not in (None, 80, 443):
            raise Refus("Adresse web invalide.")
        port = u.port or (443 if u.scheme == "https" else 80)
        ip = adresse_publique(u.hostname, port)
        try:
            c = http.client.HTTPConnection(u.hostname, port, timeout=15)
            c.sock = socket.create_connection((ip, port), 15)      # l'IP vérifiée est celle utilisée
            if u.scheme == "https":
                c.sock = ssl.create_default_context().wrap_socket(c.sock, server_hostname=u.hostname)
            chemin = urllib.parse.quote(u.path or "/", safe="/%:@!$&'()*+,;=~-._") + ("?" + urllib.parse.quote(u.query, safe="=&%+/:,;?@!$'()*~-._[]") if u.query else "")
            c.request("GET", chemin, headers={"User-Agent": "Mozilla/5.0 (LiaS, assistant personnel)", "Accept-Encoding": "identity",
                                              "Accept": "text/html,text/plain,application/pdf,application/json,application/rss+xml,application/atom+xml,application/xml;q=0.9,*/*;q=0.5",
                                              **({"Cookie": "SOCS=CAI"} if u.hostname.endswith("youtube.com") else {})})      # répond « tout refuser » à la page de cookies de YouTube
            r = c.getresponse()
            if r.status in (301, 302, 303, 307, 308) and r.getheader("Location"):
                url = urllib.parse.urljoin(url, r.getheader("Location"))
                c.close()
                continue
            if r.status != 200:
                raise Refus(f"Le site a répondu {r.status}.")
            brut, fin = b"", time.monotonic() + 30
            while len(brut) < limite and time.monotonic() < fin and (bout := r.read(65536)):
                brut += bout
            return url, r.getheader("Content-Type", ""), brut
        except (OSError, http.client.HTTPException, UnicodeError):
            raise Refus("Le site ne répond pas.")
    raise Refus("Trop de redirections.")


def lire_page(url, debut, limite):
    url, genre, brut = telecharger(url)
    if "pdf" in genre:
        t = lire_pdf(io.BytesIO(brut), debut, limite)
    else:
        if not re.search(r"text|json|xml", genre or "text"):
            raise Refus("Cette page n'est pas du texte.")
        jeu = re.search(r"charset=[\"']?([\w-]+)", genre + brut[:2000].decode("latin-1"), re.I)
        try:
            t = brut.decode(jeu[1] if jeu else "utf-8", "replace")
        except LookupError:
            t = brut.decode("utf-8", "replace")
        if "html" in genre or "<html" in t[:1000].lower():
            h = Texte()
            h.feed(t)
            t = h.titre.strip() + "\n" + "".join(h.out)
        t = re.sub(r"\n\s*\n+", "\n\n", re.sub(r"[ \t]+", " ", t)).strip()
    return f"Page : {url}\n\n" + tranche(t, debut, limite)


def resultats_web(requete, cles, ouvrir):
    import recherche
    return recherche.chercher(requete, cles, ouvrir)


def chercher_web(requete, cles, ouvrir):
    res = resultats_web(requete, cles, ouvrir)
    return "\n\n".join(f"{x.get('title', '')}\n{x.get('url', '')}\n{x.get('content', '')[:900]}" for x in res) or "Aucun résultat."


# ---------- actions : chacune renvoie (titre, détail affiché, fonction à lancer après accord) ----------
def sauvegarder(p):
    d = CORBEILLE / time.strftime("%Y-%m-%d_%H-%M-%S")
    n = 0
    while (cible := d.with_name(d.name + (f"_{n}" if n else ""))).exists():
        n += 1
    cible.mkdir(parents=True)
    return cible / p.name


def avertir(p):
    return "Attention : ce type de fichier peut s'exécuter.\n\n" if p.suffix.lower() in EXECUTABLES else ""


def action(nom, a, dossiers):
    if nom == "creer_fichier":
        p, texte = verifier(a["chemin"], dossiers, existe=False), str(a["contenu"])
        if p.exists():
            raise Refus("Ce fichier existe déjà. Utilise modifier_fichier.")

        def faire():
            verifier(p, dossiers, existe=False)
            p.parent.mkdir(parents=True, exist_ok=True)
            with p.open("x", encoding="utf-8", newline="") as f:
                f.write(texte)
            return f"Fichier créé : {p}"
        return f"Créer {p}", avertir(p) + texte, faire
    if nom == "commande":
        texte = str(a["texte"]).strip()
        if not texte:
            raise Refus("Commande vide.")

        def faire():
            ligne = (["powershell", "-NoProfile", "-NonInteractive", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + texte]
                     if os.name == "nt" else ["sh", "-c", texte])
            try:
                r = subprocess.run(ligne, capture_output=True, stdin=subprocess.DEVNULL, timeout=120, cwd=Path.home(),
                                   creationflags=0x08000000 if os.name == "nt" else 0)
            except subprocess.TimeoutExpired:
                raise Refus("Commande arrêtée après 2 minutes.")
            sortie = (r.stdout + b"\n" + r.stderr).decode("utf-8", "replace").strip()
            return f"Code de sortie {r.returncode}\n{sortie[:8000]}"
        return "Lancer cette commande", texte + "\n\nElle s'exécute avec tes droits, sans annulation possible.", faire
    p = verifier(a["chemin"], dossiers)
    if nom == "ouvrir":
        if p.suffix.lower() in EXECUTABLES:
            raise Refus("LiaS n'ouvre pas les programmes ni les scripts.")

        def faire():
            verifier(p, dossiers)
            if os.name == "nt":
                os.startfile(p)
            else:
                subprocess.Popen(["xdg-open", str(p)])
            return f"Ouvert : {p}"
        return f"Ouvrir {p}", "Il s'ouvrira dans ton application habituelle.", faire
    if any(p == Path(d).resolve() for d in dossiers):
        raise Refus("Un dossier autorisé ne peut pas être déplacé ni supprimé.")
    if nom == "modifier_fichier":
        if not p.is_file():
            raise Refus("Ce n'est pas un fichier.")
        brut = p.read_bytes()
        try:
            avant = brut.decode("utf-8")
        except UnicodeDecodeError:
            raise Refus("Seuls les fichiers texte UTF-8 sont modifiables.")
        vieux, neuf = str(a["ancien"]).replace("\r\n", "\n"), str(a["nouveau"]).replace("\r\n", "\n")
        if "\r\n" in avant:
            vieux, neuf = vieux.replace("\n", "\r\n"), neuf.replace("\n", "\r\n")
        if not vieux or avant.count(vieux) != 1:
            raise Refus("Le texte à remplacer doit apparaître exactement une fois. Relis le fichier.")
        apres = avant.replace(vieux, neuf)
        diff = "\n".join(list(difflib.unified_diff(avant.splitlines(), apres.splitlines(), lineterm="", n=2))[2:])

        def faire():
            verifier(p, dossiers)
            if p.read_bytes() != brut:
                raise Refus("Le fichier a changé entre-temps. Rien n'a été modifié.")
            shutil.copy2(p, sauvegarder(p))
            p.write_bytes(apres.encode("utf-8"))
            return f"Fichier modifié : {p}. L'ancienne version est dans la corbeille de LiaS."
        return f"Modifier {p}", avertir(p) + diff, faire
    if nom == "deplacer":
        q = verifier(a["destination"], dossiers, existe=False)
        if q.is_dir():
            q = verifier(q / p.name, dossiers, existe=False)

        def faire():
            verifier(p, dossiers), verifier(q, dossiers, existe=False)
            if q.exists():
                raise Refus("La destination existe déjà. Rien n'a été déplacé.")
            q.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(p), str(q))
            return f"Déplacé vers {q}"
        return f"Déplacer {p}", f"Vers : {q}", faire
    if nom == "supprimer":
        def faire():
            verifier(p, dossiers)
            shutil.move(str(p), str(sauvegarder(p)))
            return "Mis dans la corbeille de LiaS."
        nature = "Ce dossier et tout son contenu iront" if p.is_dir() else "Ce fichier ira"
        return f"Supprimer {p}", f"{nature} dans la corbeille de LiaS : {CORBEILLE}", faire
    raise Refus("Outil inconnu.")


# ---------- description pour les modèles ----------
def schema(nom, description, **champs):
    facultatifs = {"debut", "dossier", "ajouter", "jusqua", "colonne", "filtre", "grouper", "feuille"}
    return {"name": nom, "description": description, "parameters": {
        "type": "object", "properties": {k: {"type": "integer" if k == "debut" else "string", "description": v} for k, v in champs.items()},
        "required": [k for k in champs if k not in facultatifs]}}


SUITE = "Position de départ pour lire la suite, 0 par défaut"
WEB = [schema("chercher_web", "Cherche sur Internet des informations récentes.", requete="Mots à chercher"),
       schema("lire_page", "Lit le texte d'une page web.", url="Adresse complète", debut=SUITE)]
PC = [schema("chercher_fichiers", "Cherche dans les noms et le contenu des fichiers de l'utilisateur.", mots="Mots importants", dossier="Dossier où chercher, tous par défaut"),
      schema("lister_dossier", "Liste le contenu d'un dossier.", chemin="Chemin complet"),
      schema("lire_fichier", "Lit un fichier texte, PDF, Word, PowerPoint ou Excel.", chemin="Chemin complet", debut=SUITE),
      schema("creer_fichier", "Crée un nouveau fichier texte. L'utilisateur doit accepter.", chemin="Chemin complet", contenu="Contenu entier"),
      schema("modifier_fichier", "Remplace un passage exact d'un fichier texte. Lis le fichier avant. L'utilisateur doit accepter.",
             chemin="Chemin complet", ancien="Texte exact à remplacer, présent une seule fois", nouveau="Nouveau texte"),
      schema("deplacer", "Déplace ou renomme un fichier ou un dossier. L'utilisateur doit accepter.", chemin="Chemin complet", destination="Nouveau chemin complet"),
      schema("supprimer", "Met un fichier ou un dossier à la corbeille. L'utilisateur doit accepter.", chemin="Chemin complet")]
PC.append(schema("ouvrir", "Ouvre un document ou un dossier à l'écran de l'utilisateur, qui doit accepter.", chemin="Chemin complet"))
COMMANDES = [schema("commande", "Exécute une commande PowerShell sur Windows. À n'utiliser que si aucun autre outil ne convient. L'utilisateur doit accepter.", texte="Commande complète")]
LECTURES, NOMS_WEB = {"chercher_fichiers", "lister_dossier", "lire_fichier"}, {"chercher_web", "lire_page"}


def preparer(nom, a, ctx):
    """Renvoie (résumé, accord nécessaire ou None, fonction). ctx : dossiers, prive, cloud, limite, moteurs, ouvrir."""
    d, lim = ctx["dossiers"], ctx["limite"]
    if nom not in {o["name"] for o in ctx["outils"]}:
        raise Refus("Cet outil n'est pas activé.")
    if nom in NOMS_WEB:
        cible = str(a["requete" if nom == "chercher_web" else "url"])
        if nom == "chercher_web":
            resume, faire = f"Recherche web : {cible}", lambda: chercher_web(cible, ctx["moteurs"], ctx["ouvrir"])
            titre = "Lancer cette recherche sur Internet ?"
        else:
            resume, faire = f"Page lue : {cible}", lambda: lire_page(cible, int(a.get("debut") or 0), lim)
            titre = "Ouvrir cette page web ?"
        # après une lecture privée, une adresse ou une recherche pourrait emporter des données
        accord = (titre, f"{cible}\n\nCette conversation contient des données de ton PC. Vérifie que rien de privé n'apparaît dans cette ligne.", "Autoriser") if ctx["prive"] else None
        return montrer(resume), accord, faire
    if nom in LECTURES:
        if nom == "chercher_fichiers":
            racines = [verifier(a["dossier"], d)] if a.get("dossier") else [Path(x) for x in d]
            resume, faire = f"Fichiers cherchés : {a['mots']}", lambda: chercher(str(a["mots"]), racines, d)
        else:
            p = verifier(a["chemin"], d)
            if nom == "lister_dossier":
                resume, faire = f"Dossier consulté : {p}", lambda: lister(p, d)
            else:
                if not p.is_file():
                    raise Refus("Ce n'est pas un fichier.")
                debut = int(a.get("debut") or 0)
                resume, faire = f"Fichier lu : {p}", lambda: tranche(contenu(p, debut, lim), debut, lim)
        accord = (f"Envoyer ce résultat à {ctx['cloud']} ?", f"{resume}\n\nLe contenu quittera ton PC.", "Autoriser") if ctx["cloud"] else None
        return montrer(resume), accord, faire
    titre, detail, faire = action(nom, a, d)
    if ctx.get("web"):
        detail += "\n\nCette conversation a lu des pages web. Vérifie que cette action vient bien de ta demande."
    return montrer(titre), (titre + " ?", detail, "Autoriser"), faire
