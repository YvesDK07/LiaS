"""Retrouver un fichier en le décrivant : « le pdf de crypto de la semaine dernière ».
L'index reste sur le PC et ne couvre que les dossiers autorisés. Les emplacements protégés et privés n'y entrent jamais."""
import datetime, os, re, sqlite3, threading, time
from pathlib import Path

import outils

BASE = None                                        # fixé par lias.py
VERROU = threading.RLock()
ETAT = {"encours": False, "fichiers": 0}
MAXI, EXTRAIT = 150_000, 6000
LUS = outils.TEXTE | {".pdf", ".docx", ".pptx", ".xlsx"}
TYPES = {"pdf": ("pdfs?", {".pdf"}), "word": ("word|docx?|rapports?", {".docx", ".doc", ".odt", ".pdf"}), "diapo": ("powerpoint|pptx?|diapos?|diaporamas?|presentations?|slides?", {".pptx", ".ppt", ".odp", ".pdf"}),
         "tableau": ("excel|xlsx?|tableurs?|csv", {".xlsx", ".xls", ".csv", ".ods"}), "image": ("captures? d ecran|images?|photos?|captures?|screens?|screenshots?|png|jpe?g", {".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp", ".heic"}),
         "video": ("videos?|films?|mp4|mkv|clips?", {".mp4", ".mkv", ".mov", ".avi", ".webm"}), "son": ("musiques?|audios?|mp3|wav|enregistrements? audio", {".mp3", ".wav", ".flac", ".ogg", ".m4a"}),
         "code": ("scripts?|code|python|java", {".py", ".java", ".js", ".ts", ".lua", ".luau", ".c", ".cpp", ".cs", ".sh", ".ps1", ".sql", ".vhd", ".vhdl", ".html"}), "note": ("notes?|markdown", {".md", ".txt"}),
         "archive": ("zip|archives?|rar", {".zip", ".rar", ".7z"}), "blender": ("blender|blend", {".blend"})}
VIDES = set("""le la les l un une des de du d mon ma mes ton ta tes son sa ses ce cet cette ces je j tu il elle on nous vous ai as a avais fait faite faits ecrit ecrite sur dans pour par avec sans qui que quoi dont ou et est etait
sont en au aux fichier fichiers document documents dossier trouve trouver retrouve retrouver cherche chercher ouvre ouvrir montre moi parle parlait parlant quand quel quelle truc quelque chose il y date datant depuis vers environ me se s n ne pas plus dernier derniere derniers dernieres recent recente recents recentes""".split())
MOIS = "janvier fevrier mars avril mai juin juillet aout septembre octobre novembre decembre".split()


def ouvrir():
    BASE.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(BASE, timeout=20)
    c.execute("PRAGMA journal_mode=WAL")
    c.execute("CREATE TABLE IF NOT EXISTS f(id INTEGER PRIMARY KEY, chemin TEXT UNIQUE, ext TEXT, date REAL, lu INTEGER)")
    c.execute("CREATE VIRTUAL TABLE IF NOT EXISTS t USING fts5(nom, dossier, texte, tokenize='unicode61 remove_diacritics 2')")
    return c


def nommer(nom):
    """« TP3_CryptoRSA.pdf » se cherche par tp, 3, crypto ou rsa."""
    n = Path(nom).stem
    return n + " " + re.sub(r"[_\-.]+|(?<=[a-zà-ÿ])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])|(?<=[A-Za-z])(?=\d)|(?<=\d)(?=[A-Za-z])", " ", n)


def parcourir(racines, arret):
    vus, file = 0, list(dict.fromkeys(str(r) for r in racines))
    fait = set()
    while file and not arret():
        d = file.pop(0)
        cle = os.path.normcase(os.path.abspath(d))
        if cle in fait or any(Path(d) == p or p in Path(d).parents for p in outils.PRIVES):
            continue
        fait.add(cle)
        try:
            with os.scandir(d) as l:
                for x in l:
                    bas = x.name.lower()
                    if x.name.startswith((".", "~$")) or x.is_symlink():
                        continue
                    if x.is_dir(follow_symlinks=False):
                        if bas not in outils.INTERDITS | outils.IGNORES and not getattr(x, "is_junction", lambda: False)():
                            file.append(x.path)
                    elif not outils.SECRETS.match(x.name):
                        s = x.stat(follow_symlinks=False)
                        yield x.path, s.st_mtime, s.st_size
                        vus += 1
                        if vus >= MAXI:
                            return
        except OSError:
            continue


def actualiser(racines, arret=lambda: False, attendre=lambda: None):
    """Les noms d'abord, donc tout se trouve en quelques secondes. Le contenu suit, sans se presser."""
    with VERROU:
        if ETAT["encours"]:
            return
        ETAT["encours"] = True
    c = ouvrir()
    try:
        connus = {p: (i, d) for i, p, d in c.execute("SELECT id, chemin, date FROM f")}
        ici, n = set(), 0
        for p, date, taille in parcourir([r for r in racines if outils.visible(r, [str(r)])], arret):
            ici.add(p)
            if p in connus and abs(connus[p][1] - date) < 1:
                continue
            if p in connus:
                c.execute("DELETE FROM f WHERE id=?", (connus[p][0],))
                c.execute("DELETE FROM t WHERE rowid=?", (connus[p][0],))
            ext = Path(p).suffix.lower()
            lire = ext in LUS and 0 < taille < (20_000_000 if ext in (".pdf", ".docx", ".pptx", ".xlsx") else 1_000_000)
            i = c.execute("INSERT INTO f(chemin, ext, date, lu) VALUES(?,?,?,?)", (p, ext, date, 0 if lire else 1)).lastrowid
            c.execute("INSERT INTO t(rowid, nom, dossier, texte) VALUES(?,?,?,'')", (i, nommer(p), " ".join(nommer(x) for x in Path(p).parts[-4:-1])))
            n += 1
            if n % 500 == 0:
                c.commit()
        if arret():
            return
        for p in set(connus) - ici:
            c.execute("DELETE FROM f WHERE id=?", (connus[p][0],))
            c.execute("DELETE FROM t WHERE rowid=?", (connus[p][0],))
        c.commit()
        ETAT["fichiers"] = len(ici)
        for i, p in c.execute("SELECT id, chemin FROM f WHERE lu=0 ORDER BY date DESC").fetchall():
            if arret():
                break
            attendre()
            try:
                texte = outils.contenu(Path(p), 0, EXTRAIT)[:EXTRAIT] if outils.visible(p, [str(Path(p).parent)]) else ""
            except Exception:                      # un document abîmé garde au moins son nom
                texte = ""
            c.execute("UPDATE t SET texte=? WHERE rowid=?", (texte, i))
            c.execute("UPDATE f SET lu=1 WHERE id=?", (i,))
            c.commit()
            time.sleep(.01)
    finally:
        c.commit()
        c.close()
        ETAT["encours"] = False


def comprendre(demande, maintenant=None):
    """Sépare le type, la période et les mots."""
    s = " " + re.sub(r"[^\w]+", " ", outils.simple(demande)).strip() + " "
    jour = (maintenant or datetime.datetime.now()).replace(hour=0, minute=0, second=0, microsecond=0)
    j = lambda n: datetime.timedelta(days=n)
    debut = fin = None

    def prendre(motif):
        nonlocal s
        m = re.search(r"(?<= )(?:" + motif + r")(?= )", s)
        if m:
            s = s[:m.start()] + s[m.end():]
        return m
    lundi, premier = jour - j(jour.weekday()), jour.replace(day=1)
    avant = (premier - j(1)).replace(day=1)
    for motif, a, b in (("avant hier", jour - j(2), jour - j(1)), ("hier", jour - j(1), jour), ("aujourd hui|ce matin", jour, jour + j(1)), ("(?:la )?semaine (?:derniere|passee)", lundi - j(7), lundi), ("cette semaine", lundi, lundi + j(7)),
                        ("(?:le )?mois (?:dernier|passe)", avant, premier), ("ce mois(?: ci)?", premier, jour + j(1)), ("l an (?:dernier|passe)|(?:l )?annee (?:derniere|passee)", jour.replace(year=jour.year - 1, month=1, day=1), jour.replace(month=1, day=1)), ("cette annee", jour.replace(month=1, day=1), jour + j(1))):
        if prendre(motif):
            debut, fin = a, b
            break
    else:
        if m := prendre(r"il y a (\d+|un|une|deux|trois|quatre) (jours?|semaines?|mois)"):
            n = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4}.get(m[1]) or min(int(m[1]) if m[1].isdigit() else 1, 400)
            n *= 1 if m[2][0] == "j" else 7 if m[2][0] == "s" else 30
            marge = 1 if m[2][0] == "j" else 4 if m[2][0] == "s" else 16
            debut, fin = jour - j(n + marge), jour - j(n - marge)
        elif m := prendre(r"(?:en |de |d |du mois de |debut |mi |fin )(" + "|".join(MOIS) + r")(?: (20\d\d))?"):
            k = MOIS.index(m[1]) + 1
            an = int(m[2]) if m[2] else jour.year - (k > jour.month)
            debut = datetime.datetime(an, k, 1)
            fin = datetime.datetime(an + (k == 12), k % 12 + 1, 1)
    exts, nom = set(), ""
    for k, (motif, e) in TYPES.items():
        if prendre(motif):
            exts, nom = e, k
            break
    recent = bool(re.search(r" (dernier|derniere|recente?s?) ", s))
    mots = [m for m in dict.fromkeys(s.split()) if m not in VIDES and (len(m) > 1 or m.isdigit())][:10]
    return {"mots": mots, "exts": exts, "type": nom, "debut": debut and debut.timestamp(), "fin": fin and fin.timestamp(), "recent": recent}


def racine(m):
    """« chiffrements » trouve « chiffrement »."""
    return m[:-1] if len(m) > 4 and m[-1] in "sx" else m


def chercher(demande, racines, plus=(), combien=6, maintenant=None):
    """Les meilleurs fichiers. sur : tous les mots de la demande ont été trouvés dans le premier."""
    q = comprendre(demande, maintenant)
    groupes = [[racine(m)] for m in q["mots"]] + ([[racine(x) for x in plus]] if plus else [])
    if BASE is None or not BASE.exists() or not (groupes or q["exts"] or q["debut"]):
        return {"fichiers": [], "sur": False, "compris": q}
    ou = lambda l: " OR ".join(f'"{m}"*' for m in l)
    c = ouvrir()
    try:
        filtre, v = "", []
        if q["exts"]:
            filtre += f" AND f.ext IN ({','.join('?' * len(q['exts']))})"
            v += sorted(q["exts"])
        if q["debut"]:
            filtre += " AND f.date >= ? AND f.date < ?"
            v += [q["debut"], q["fin"]]
        brut = []
        if groupes:
            sql = "SELECT f.id, f.chemin, f.date, bm25(t, 9, 3, 1), snippet(t, 2, '', '', '…', 14) FROM t JOIN f ON f.id = t.rowid WHERE t MATCH ?{} ORDER BY 4 LIMIT 250"
            brut = c.execute(sql.format(filtre), [ou([m for g in groupes for m in g]), *v]).fetchall()
        if not brut and filtre:                    # aucun mot trouvé : le type et la période guident quand même
            l = [(0, p, d, "", 0 if groupes else 1) for p, d in c.execute("SELECT chemin, date FROM f WHERE 1" + filtre + " ORDER BY date DESC LIMIT 60", v)]
        else:
            dans = [{i for i, in c.execute("SELECT rowid FROM t WHERE t MATCH ?", (ou(g),))} for g in groupes]
            nom = [{i for i, in c.execute("SELECT rowid FROM t WHERE t MATCH ?", ("{nom dossier} : (" + ou(g) + ")",))} for g in groupes]
            l, mnt = [], (maintenant or datetime.datetime.now()).timestamp()
            for i, p, d, b, extrait in brut:
                part = sum(i in x for x in dans) / len(dans)
                note = 10 * part + 4 * sum(i in x for x in nom) / len(nom) + min(3, -b / 4) + (2.5 if q["recent"] else 1) * 2 ** (-max(0, mnt - d) / 86400 / 60)
                l.append((note, p, d, extrait, part))
            l.sort(key=lambda x: -x[0])
        sortie = []
        for note, p, d, extrait, part in l:
            if os.path.isfile(p) and any(outils.visible(p, [str(r)]) for r in racines):       # effacé ou retiré des dossiers autorisés depuis
                sortie.append({"chemin": p, "nom": Path(p).name, "dossier": str(Path(p).parent), "date": d, "extrait": " ".join(extrait.split())[:140], "part": round(part, 2)})
            if len(sortie) == combien:
                break
        return {"fichiers": sortie, "sur": bool(sortie and sortie[0]["part"] == 1), "compris": q}
    finally:
        c.close()
