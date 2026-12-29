"""Écrire et ranger dans MyBrain. Aucune IA n'appelle ce fichier : seuls les clics de l'utilisateur le font.
Avant chaque lot, les fichiers touchés sont gardés dans l'historique : tout s'annule."""
import base64, difflib, hashlib, json, os, re, secrets, shutil, time, zipfile
from collections import Counter, defaultdict
from pathlib import Path

import cerveau, documents, outils

LIEN = re.compile(r"(!?)\[\[([^\[\]|#^\n]*?)(\\?)((?:[#^][^\[\]|\n]*?)?)((?:\\?\|[^\[\]\n]*)?)\]\]")
CODE = re.compile(r"```.*?```|~~~.*?~~~|`[^`\n]*`", re.S)
MDLIEN = re.compile(r"\]\((?!https?:|obsidian:|mailto:|file:|#)[^)\s]+")
A_PART = re.compile(r"journal|daily|quotidien|syst[eè]me|system|template|mod[eè]le|^lias$|claude outputs", re.I)
INBOX = re.compile(r"inbox|bo[iî]te|a trier|à trier", re.I)
NOM_INTERDIT = re.compile(r'[\\/:*?"<>|#^\[\]\x00-\x1f]')
somme = lambda b: hashlib.sha256(b).hexdigest()


# ---------- chemins ----------
def cible(c, rel, nouveau=False):
    rel = str(rel).replace("\\", "/").strip("/")
    bouts = rel.split("/")
    if not rel.lower().endswith(".md") or any(not b.strip() or b.startswith(".") or b.endswith((" ", ".")) or re.search(r'[:*?"<>|\x00-\x1f]', b) for b in bouts):
        raise outils.Refus(f"Nom de note invalide : {rel}")
    base = cerveau.racine(c).resolve()
    p = outils.verifier(str(base / rel), [str(base)], existe=not nouveau)
    if nouveau and p.exists():
        raise outils.Refus(f"Une note porte déjà ce nom : {rel}")
    if not nouveau and not p.is_file():
        raise outils.Refus(f"Note introuvable : {rel}")
    return p


def lire(p):
    b = p.read_bytes()
    try:
        return b, b.decode("utf-8")
    except UnicodeDecodeError:
        raise outils.Refus(f"{p.name} n'est pas en UTF-8 : LiaS n'y touche pas.")


def poser(p, b):
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(f".{p.name}.{secrets.token_hex(3)}.lias")
    try:
        tmp.write_bytes(b)
        os.replace(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)


# ---------- copie complète ----------
def copies():
    d = cerveau.DOSSIER.parent / "copies"
    return sorted(d.glob("*.zip"), key=lambda p: p.stat().st_mtime, reverse=True) if d.is_dir() else []


def copier(c):
    """Copie tout le vault, historique Git et dossiers privés compris, dans un fichier zip hors du vault."""
    base, dest = cerveau.racine(c), cerveau.DOSSIER.parent / "copies"
    fichiers = [(Path(d) / n) for d, _, noms in os.walk(base) for n in noms]
    poids = 0
    for f in fichiers:
        try:
            poids += f.stat().st_size
        except OSError:
            pass
    dest.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(dest).free < poids + 500_000_000:
        raise outils.Refus(f"Pas assez de place pour la copie : il faut {poids / 1e9:.1f} Go.".replace(".", ",", 1))
    nom = re.sub(r"[^\w -]", "", base.name) or "vault"
    fin, tmp, rates = dest / f"{nom} {time.strftime('%Y-%m-%d %Hh%M%S')}.zip", dest / "en-cours.tmp", 0
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, compresslevel=1, strict_timestamps=False) as z:
            for i, f in enumerate(fichiers):
                try:
                    z.write(f, f"{nom}/{f.relative_to(base).as_posix()}")
                except OSError:
                    if f.suffix.lower() == ".md":
                        raise outils.Refus(f"La copie a échoué sur {f.name}. Rien n'a été rangé.")
                    rates += 1
                if i % 25 == 0:
                    yield {"fait": i, "total": len(fichiers)}
        with zipfile.ZipFile(tmp) as z:
            if z.testzip():
                raise outils.Refus("La copie est abîmée. Rien n'a été rangé.")
        os.replace(tmp, fin)
    finally:
        tmp.unlink(missing_ok=True)
    for vieux in [p for p in copies() if p.name.startswith(nom + " ")][3:]:
        vieux.unlink(missing_ok=True)
    ailleurs, souci = c.get("copies_vers") or "", ""
    if ailleurs:                                   # deuxième exemplaire, sans bloquer si le disque est débranché
        yield {"fait": len(fichiers), "total": len(fichiers)}
        d2 = Path(ailleurs)
        tmp2 = d2 / (fin.name + ".part")
        try:
            if not d2.is_dir():
                raise OSError
            shutil.copyfile(fin, tmp2)
            if tmp2.stat().st_size != fin.stat().st_size:
                raise OSError
            os.replace(tmp2, d2 / fin.name)
            for vieux in sorted((p for p in d2.glob(f"{nom} ????-??-?? ??h????.zip")), key=lambda p: p.name, reverse=True)[3:]:
                vieux.unlink(missing_ok=True)
        except OSError:
            souci = "Le deuxième exemplaire n'a pas pu être écrit : disque débranché ou plein."
            try:
                tmp2.unlink(missing_ok=True)
            except OSError:
                pass
    yield {"fin": True, "copie": str(fin), "rates": rates, "souci": souci}


def autre_disque(c, chemin):
    p = Path(outils.dossier_acceptable(chemin))
    base = cerveau.racine(c).resolve()
    if p == base or base in p.parents:
        raise outils.Refus("Choisis un dossier hors de MyBrain.")
    return str(p)


def etat_copies(c):
    l, vers = copies(), c.get("copies_vers") or ""
    lecteur = lambda p: os.path.splitdrive(str(p))[0].lower()
    return {"derniere": int(l[0].stat().st_mtime) if l else 0, "ou": str(l[0].parent) if l else "", "vers": vers, "present": bool(vers) and Path(vers).is_dir(),
            "meme": bool(vers) and lecteur(vers) == lecteur(cerveau.racine(c))}


# ---------- lots et historique ----------
def dossier_histo():
    return cerveau.DOSSIER / "historique"


def preparer(c, actions):
    """Calcule l'état final de chaque fichier sans rien écrire : {chemin: (avant ou None, après ou None)}."""
    etats, base, lus = {}, cerveau.racine(c).resolve(), {}

    def brut(k):
        if k not in lus:
            lus[k] = (base / k).read_text("utf-8", "replace")
        return lus[k]

    def courant(rel):
        if rel not in etats:
            b, _ = lire(cible(c, rel))
            etats[rel] = [b, b]
        if etats[rel][1] is None:
            raise outils.Refus(f"Deux changements se contredisent sur {rel}.")
        return etats[rel][1].decode("utf-8")

    def naitre(rel, b):
        if rel in etats and etats[rel][1] is not None or rel not in etats and cible(c, rel, True) is None:
            raise outils.Refus(f"Une note porte déjà ce nom : {rel}")
        etats[rel] = [etats[rel][0] if rel in etats else None, b]

    toutes = list(cerveau.fichiers(c)) if any(a["type"] == "deplacer" for a in actions) else []
    for a in sorted(actions, key=lambda a: a["type"] == "deplacer"):     # les déplacements en dernier : les chemins restent justes avant
        t, rel = a["type"], str(a["chemin"]).replace("\\", "/")
        if t == "creer":
            naitre(rel, str(a["contenu"]).replace("\r\n", "\n").encode())
        elif t == "ajouter":
            texte = courant(rel)
            nl = "\r\n" if "\r\n" in texte else "\n"
            ajout = str(a["contenu"]).replace("\r\n", "\n").strip("\n")
            serre = a.get("suite") and re.search(r"(^|\n)[ \t]*[-*] [^\n]*$", texte.rstrip())
            etats[rel][1] = (texte.rstrip("\r\n") + nl * (1 if serre else 2) + ajout.replace("\n", nl) + nl).encode()
        elif t == "inserer":
            etats[rel][1] = inserer(courant(rel), a).encode() if courant(rel) is not None else None
        elif t == "lien":
            texte, n = remplacer_liens(courant(rel), lambda x: a["vers"] if x == a["de"] else None, a.get("alias", False))
            if not n:
                raise outils.Refus(f"Le lien « {a['de']} » n'est plus dans {rel}. Relance le bilan.")
            etats[rel][1] = texte.encode()
        elif t == "corbeille":
            courant(rel)
            etats[rel][1] = None
        elif t == "deplacer":
            vers = str(a["vers"]).replace("\\", "/")
            texte = courant(rel)
            if MDLIEN.search(CODE.sub("", texte)) and not a.get("archive"):
                raise outils.Refus(f"{Path(rel).name} contient des liens Markdown vers des fichiers. Déplace-la dans Obsidian, qui les corrigera.")
            etats[rel][1] = None
            naitre(vers, texte.encode())
            for k in toutes:    # liens écrits avec le dossier
                if k in (rel, vers) or k in etats and etats[k][1] is None:
                    continue
                t2 = etats[k][1].decode() if k in etats else brut(k)
                if rel[:-3] in t2:
                    t3, n = remplacer_liens(t2, lambda x: vers[:-3] if x.removesuffix(".md") == rel[:-3] else None)
                    if n:
                        courant(k)
                        t3, _ = remplacer_liens(etats[k][1].decode(), lambda x: vers[:-3] if x.removesuffix(".md") == rel[:-3] else None)
                        etats[k][1] = t3.encode()
        else:
            raise ValueError
    return {k: tuple(v) for k, v in etats.items() if v[0] != v[1]}


def inserer(texte, a):
    """Ajoute des lignes de liste à la bonne place : près d'une ancre, sinon dans une section, sinon à la fin."""
    nl = "\r\n" if "\r\n" in texte else "\n"
    l = texte.replace("\r\n", "\n").split("\n")
    neuves = [x for x in a["lignes"] if x not in l]
    if not neuves:
        return texte
    titre = lambda x: re.match(r"#{1,6}\s", x)
    code, hors = False, []
    for x in l:
        code ^= x.lstrip().startswith("```")
        hors.append(not code)
    place, liste = None, r"\s*(?:[-*]|\d+[.)]) "
    if a.get("ancre"):
        place = next((i for i in range(len(l) - 1, -1, -1) if hors[i] and a["ancre"] in l[i] and re.match(liste, l[i])), None)
    if place is None and a.get("section"):
        i = next((i for i, x in enumerate(l) if hors[i] and titre(x) and re.search(a["section"], x, re.I)), None)
        if i is not None:
            j = next((j for j in range(i + 1, len(l)) if hors[j] and titre(l[j])), len(l))
            while j > i + 1 and not l[j - 1].strip():
                j -= 1
            place = j - 1
            if j - 1 > i and re.fullmatch(r"\s*[-*]\s*(\[\[\s*\]\])?\s*", l[j - 1]):      # puce vide du modèle
                l.pop(j - 1)
                place -= 1
            elif j - 1 > i and not re.match(liste, l[j - 1]):
                neuves = ["", *neuves]
    if place is None and a.get("suite"):
        i = max((i for i, x in enumerate(l) if x.strip()), default=0)
        place = i if hors[i] and re.match(liste, l[i]) else None
    if place is None:
        while l and not l[-1].strip():
            l.pop()
        l += ["", f"## {a['titre']}", *neuves, ""]
    else:
        l[place + 1:place + 1] = neuves
    return nl.join(l)


def remplacer_liens(texte, choix, alias=False):
    n, sortie, i = 0, [], 0

    def un(m):
        nonlocal n
        neuf = choix(m[2].strip())
        if neuf is None:
            return m[0]
        n += 1
        fin = m[5] or (f"{m[3]}|{m[2].strip()}" if alias and not m[1] else m[3])
        return f"{m[1]}[[{neuf}{m[4]}{fin}]]"
    for m in CODE.finditer(texte):                 # jamais dans un bloc de code
        sortie += [LIEN.sub(un, texte[i:m.start()]), m[0]]
        i = m.end()
    return "".join([*sortie, LIEN.sub(un, texte[i:])]), n


def difference(avant, apres):
    a, b = ((x or b"").decode("utf-8", "replace").splitlines() for x in (avant, apres))
    l = [x for x in difflib.unified_diff(a, b, lineterm="", n=2) if not x.startswith(("---", "+++"))]
    return [("…" if x.startswith("@@") else x)[:400] for x in l][:160]


def apercu(c, actions):
    with cerveau.VERROU:
        return {"fichiers": [{"chemin": k, "etat": "nouvelle" if a is None else "retiree" if b is None else "modifiee", "lignes": difference(a, b)} for k, (a, b) in preparer(c, actions).items()]}


def appliquer(c, actions, titre, ecrire):
    if not isinstance(actions, list) or not 0 < len(actions) <= 300:
        raise outils.Refus("Choisis entre 1 et 300 changements.")
    if not copies() and any(a["type"] != "creer" for a in actions):
        raise outils.Refus("Fais d'abord une copie complète de MyBrain.")
    with cerveau.VERROU:
        etats, base = preparer(c, actions), cerveau.racine(c).resolve()
        if not etats:
            raise outils.Refus("Rien à changer.")
        ident = f"{int(time.time() * 1000):014d}" + secrets.token_hex(2)
        code = lambda b: None if b is None else base64.b64encode(b).decode()
        lot = {"id": ident, "vault": c["chemin"], "titre": str(titre)[:120], "date": int(time.time() * 1000), "nombre": len(actions), "annule": False,
               "fichiers": [{"chemin": k, "avant": code(a), "apres": None if b is None else somme(b)} for k, (a, b) in etats.items()]}
        ecrire(dossier_histo() / f"{ident}.json", json.dumps(lot, ensure_ascii=False))       # d'abord l'historique, ensuite les notes
        faits = []
        try:
            for k, (a, b) in sorted(etats.items(), key=lambda x: x[1][1] is None):           # les nouvelles notes avant les retraits
                p = base / k
                if (p.read_bytes() if p.exists() else None) != a:
                    raise outils.Refus(f"{k} vient de changer. Relance le bilan.")
                faits.append((p, a))
                p.unlink() if b is None else poser(p, b)
        except (OSError, outils.Refus) as e:
            for p, a in reversed(faits):
                try:
                    p.unlink(missing_ok=True) if a is None else poser(p, a)
                except OSError:
                    pass
            (dossier_histo() / f"{ident}.json").unlink(missing_ok=True)
            raise e if isinstance(e, outils.Refus) else outils.Refus("Un fichier est bloqué par un autre logiciel. Rien n'a été changé.")
        cerveau.actualiser(c)
        cerveau.sauver(c, ecrire)
    return {"id": ident, "fichiers": len(etats)}


def historique(c):
    l = []
    for p in sorted(dossier_histo().glob("*.json"), reverse=True)[:60] if dossier_histo().is_dir() else []:
        try:
            d = json.loads(p.read_text("utf-8"))
        except (OSError, ValueError):
            continue
        if d["vault"] == c["chemin"]:
            l.append({k: d[k] for k in ("id", "titre", "date", "nombre", "annule")} | {"notes": [f["chemin"] for f in d["fichiers"]][:12]})
    return l


def annuler(c, ident, ecrire):
    if not re.fullmatch(r"\d{14}[0-9a-f]{4}", str(ident)):
        raise ValueError
    f = dossier_histo() / f"{ident}.json"
    with cerveau.VERROU:
        try:
            lot = json.loads(f.read_text("utf-8"))
        except (OSError, ValueError):
            raise outils.Refus("Ce changement n'est plus dans l'historique.")
        if lot["annule"] or lot["vault"] != c["chemin"]:
            raise outils.Refus("Ce changement est déjà annulé.")
        base, plan = cerveau.racine(c).resolve(), []
        for x in lot["fichiers"]:
            p = base / x["chemin"]
            reel = p.read_bytes() if p.exists() else None
            if (None if reel is None else somme(reel)) != x["apres"]:
                raise outils.Refus(f"« {x['chemin']} » a changé depuis. Annule d'abord les changements plus récents, ou corrige cette note à la main : rien n'a été touché.")
            plan.append((p, None if x["avant"] is None else base64.b64decode(x["avant"]), reel))
        faits = []
        try:
            for p, a, reel in sorted(plan, key=lambda x: x[1] is None):
                faits.append((p, reel))
                p.unlink() if a is None else poser(p, a)
        except OSError:
            for p, reel in reversed(faits):
                p.unlink(missing_ok=True) if reel is None else poser(p, reel)
            raise outils.Refus("Un fichier est bloqué par un autre logiciel. Rien n'a été changé.")
        ecrire(f, json.dumps({**lot, "annule": True}, ensure_ascii=False))
        cerveau.actualiser(c)
        cerveau.sauver(c, ecrire)
    return {"ok": True}


# ---------- habitudes du vault ----------
def proprietes(texte):
    m = re.match(r"\ufeff?---\r?\n(.*?)\r?\n---", texte, re.S)
    sortie = {}
    for x in re.finditer(r"^([\w-]+)[ \t]*:[ \t]*(.*(?:\r?\n[ \t]*-[ \t].*)*)", m[1], re.M) if m else []:
        sortie[x[1].lower()] = x[2].replace("\r", "").rstrip()
    return sortie


def habitudes(c):
    """Apprend le format des notes en les lisant : types par dossier, parent, étiquettes, date."""
    base, types, haut, cles, total = cerveau.racine(c), defaultdict(Counter), defaultdict(Counter), Counter(), 0
    formes, etiq = Counter(), Counter()
    for k in cerveau.fichiers(c):
        try:
            p = proprietes((base / k).read_text("utf-8", "replace")[:4000])
        except OSError:
            continue
        total += 1
        cles.update(p.keys())
        d, t = k.rpartition("/")[0], p.get("type", "").strip("\"' ")
        if t and "\n" not in t:
            types[d][t] += 1
            etiq["type/" + t in p.get("tags", "")] += 1
        if p.get("up"):
            formes["liste" if "\n" in p["up"] else "crochets" if p["up"].startswith("[") and not p["up"].startswith("[[") else "texte"] += 1
            for x in LIEN.findall(p["up"]):
                haut[d][x[1].strip()] += 1
    frequent = lambda n: total and cles[n] >= .5 * total
    return {"type": bool(frequent("type")), "up": bool(frequent("up")), "forme": formes.most_common(1)[0][0] if formes else "texte", "etiquette": etiq[True] > etiq[False],
            "date": next((n for n in ("date", "created", "créé", "cree", "creation") if frequent(n)), ""),
            "types": [t for t, _ in sum(types.values(), Counter()).most_common(40)],
            "par_dossier": {d: {"type": types[d].most_common(1)[0][0] if types[d] else "", "up": haut[d].most_common(1)[0][0] if haut[d] else ""} for d in set(types) | set(haut)}}


def archives(c):
    return next((d for d in cerveau.sous_dossiers(c) if re.search("archive", d, re.I) and d not in c.get("prives", [])), None)


def boite(c):
    return next((d for d in cerveau.sous_dossiers(c) if INBOX.search(d) and d not in c.get("prives", [])), None)


# ---------- bilan ----------
def moyenne(n):
    v = [m["v"] for m in n["morceaux"] if m.get("v")]
    if not v or len({len(x) for x in v}) > 1:
        return None
    return cerveau.normer([sum(x) for x in zip(*v)])


def bilan(c, ecrire):
    """Propositions de rangement calculées sans IA qui rédige : liens, doublons, notes vides, notes à classer."""
    with cerveau.VERROU:
        if cerveau.actualiser(c):
            cerveau.sauver(c, ecrire)
        notes, base = cerveau._cache["notes"], cerveau.racine(c)
        tous = set()                               # noms connus, privés compris, pour ne pas croire un lien cassé
        for d, sous, noms in os.walk(base):
            sous[:] = [s for s in sous if not s.startswith(".")]
            r = Path(d).relative_to(base).as_posix()
            for n in noms:
                plein = (n if r == "." else f"{r}/{n}").lower()
                tous |= {n.lower(), plein}
        connu = lambda x: x.lower() in tous or x.lower() + ".md" in tous
        par_nom, alias_tous, textes, sortants, entrants, casses = defaultdict(list), [], {}, {}, Counter(), defaultdict(list)
        for k in notes:
            par_nom[Path(k).stem.lower()].append(k)
        for k in notes:
            try:
                textes[k] = (base / k).read_bytes().decode("utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            m = re.match(r"\ufeff?---\r?\n(.*?)\r?\n---", textes[k], re.S)
            if m:
                a = re.search(r"^alias(?:es)?\s*:[ \t]*(.*(?:\r?\n[ \t]*-.*)*)", m[1], re.M | re.I)
                for x in re.split(r"[\n,\[\]]", a[1]) if a else []:
                    x = x.strip().lstrip("-").strip(" \"'\r")
                    if len(x) > 1:
                        alias_tous.append((x.lower(), k))
            sortants[k] = {m[2].strip() for m in LIEN.finditer(CODE.sub("", textes[k])) if m[2].strip()}
        for k, l in sortants.items():
            for x in l:
                y = x.lower().removesuffix(".md")
                for cible_ in par_nom.get(y.rsplit("/", 1)[-1], []):
                    entrants[cible_] += cible_ != k
                if not connu(x) and not A_PART.search(k.split("/")[0]):
                    casses[k].append(x)
        rebut, pris_archives = archives(c), set()

        def retirer(k, suffixe=""):
            """Une note écartée part dans les archives du vault. Sans dossier d'archives, dans l'historique de LiaS."""
            if not rebut:
                return {"type": "corbeille", "chemin": k}
            for i in range(1, 100):
                vers = f"{rebut}/{Path(k).stem}{suffixe}{'' if i == 1 else f' {i}'}.md"
                if vers.lower() not in pris_archives and not (base / vers).exists():
                    pris_archives.add(vers.lower())
                    return {"type": "deplacer", "chemin": k, "vers": vers}
        ecarte = lambda k: "/" not in k or bool(A_PART.search(k.split("/")[0]))
        props, infos = [], []
        empreinte, jetees = defaultdict(list), set()
        for k, t in textes.items():
            corps = re.sub(r"\s+", " ", re.sub(r"\A\ufeff?---\r?\n.*?\r?\n---\r?\n?", "", t, flags=re.S)).strip()
            if ecarte(k) or rebut and k.startswith(rebut + "/"):
                continue
            if not corps:
                if not entrants[k] and len(t) < 400:
                    jetees.add(k)
                    props.append({"genre": "vides", "titre": Path(k).stem, "detail": k.rpartition("/")[0] or "À la racine", "actions": [retirer(k)]})
            elif len(corps) > 40:
                empreinte[corps].append(k)
        vises = {x.lower().removesuffix('.md') for l in sortants.values() for x in l if '/' in x}
        for l in empreinte.values():
            if len(l) > 1:                         # on garde la plus liée, hors boîte de réception, au chemin le plus court
                l.sort(key=lambda k: (bool(INBOX.search(k.split("/")[0])), -entrants[k], len(k)))
                for k in l[1:]:
                    if k[:-3].lower() in vises:
                        continue
                    if not entrants[k] or Path(k).stem.lower() == Path(l[0]).stem.lower():
                        jetees.add(k)
                        props.append({"genre": "doublons", "titre": Path(k).stem, "detail": f"{k} est identique à {l[0]}", "actions": [retirer(k, " (doublon)")]})
        for k in jetees:                           # jamais un lien vers une note qu'on propose de retirer
            par_nom[Path(k).stem.lower()].remove(k)
        alias = {a: k for a, k in alias_tous if k not in jetees}
        noms = [n for n, l in par_nom.items() if l]
        absents = Counter()
        for k, l in casses.items():
            if k in jetees:
                continue
            for x in l:
                bout = x.lower().removesuffix(".md").rsplit("/", 1)[-1]
                if bout in alias:
                    neuf, al = alias[bout], True
                else:
                    pr = par_nom.get(bout) or [q for n in difflib.get_close_matches(bout, noms, 1, .88) if re.findall(r"\d+", n) == re.findall(r"\d+", bout) for q in par_nom[n]]
                    neuf, al = (pr[0] if len(pr) == 1 else None), False
                if neuf and not re.search(r"\.\w{2,4}$", x.removesuffix(".md")):
                    props.append({"genre": "liens", "titre": Path(k).stem, "detail": f"« {x} » devient « {Path(neuf).stem} »", "actions": [{"type": "lien", "chemin": k, "de": x, "vers": Path(neuf).stem if len(par_nom[Path(neuf).stem.lower()]) == 1 else neuf[:-3], "alias": al}]})
                else:
                    absents[x] += 1
        vecteurs = {k: v for k, n in notes.items() if k in textes and k not in jetees and (v := moyenne(n))}
        # une note à la racine y est exprès (accueil, consignes) : seule la boîte de réception est à classer
        a_ranger = [k for k in textes if k not in jetees and "/" in k and INBOX.search(k.split("/")[0])]
        places = {k: v for k, v in vecteurs.items() if "/" in k and k not in a_ranger and not ecarte(k) and not re.search("archive", k.split("/")[0], re.I)}
        sans, prises = 0, set()
        for k in a_ranger:
            if k not in vecteurs:
                sans += 1
                continue
            voisins = sorted(((cerveau.produit(vecteurs[k], v), q) for q, v in places.items()), reverse=True)[:7]
            votes = Counter()
            for s, q in voisins:
                votes[q.rpartition("/")[0]] += max(0, s) ** 3
            if not votes or voisins[0][0] < .45:
                sans += 1
                continue
            d, v = votes.most_common(1)[0]
            part, vers = v / (sum(votes.values()) or 1), f"{d}/{Path(k).name}"
            if part < .42 or vers.lower() in prises or (base / vers).exists() or MDLIEN.search(CODE.sub("", textes[k])):
                sans += 1
                continue
            prises.add(vers.lower())
            props.append({"genre": "classer", "titre": Path(k).stem, "detail": f"Vers {d}, près de « {Path(voisins[0][1]).stem} »", "sur": part >= .7, "actions": [{"type": "deplacer", "chemin": k, "vers": vers}]})
        seules = [k for k in textes if not entrants[k] and not sortants.get(k) and not ecarte(k) and k not in a_ranger and k not in jetees and len(textes[k]) > 80]
        for k in seules:
            if k not in vecteurs:
                continue
            l = sorted(((cerveau.produit(vecteurs[k], v), q) for q, v in places.items() if q != k), reverse=True)[:3]
            l = [q for s, q in l if s >= .6 and len(par_nom[Path(q).stem.lower()]) == 1]
            if l:
                props.append({"genre": "seules", "titre": Path(k).stem, "detail": "Relier à " + ", ".join(f"« {Path(q).stem} »" for q in l),
                              "actions": [{"type": "ajouter", "chemin": k, "contenu": "## Voir aussi\n\n" + "\n".join(f"- [[{Path(q).stem}]]" for q in l)}]})
        cles = [k for k in vecteurs if not ecarte(k) and len(textes[k]) > 200]
        if len(cles) <= 1200:
            for i, a in enumerate(cles):
                for b in cles[i + 1:]:
                    v = cerveau.produit(vecteurs[a], vecteurs[b])
                    if v >= .97:
                        infos.append({"note": v, "a": a, "b": b})
        infos.sort(key=lambda x: -x["note"])
        h, sans_prop = habitudes(c), []
        for k, t in textes.items():
            if not ecarte(k) and k not in jetees and not re.search("archive", k.split("/")[0], re.I):
                p = proprietes(t)
                manque = [x for x in ("type", "up") if h[x] and not p.get(x)]
                if manque:
                    sans_prop.append({"chemin": k, "manque": manque})
        for i, p in enumerate(props):
            p["id"] = i
        return {"props": props, "proches": infos[:30], "nb_proches": len(infos), "archives": rebut or "", "sans_prop": sans_prop[:60], "nb_sans_prop": len(sans_prop), "absents": [{"nom": k, "fois": v} for k, v in absents.most_common(40)], "nb_absents": len(absents), "sans": sans,
                "notes": len(notes), "sens": bool(vecteurs), "seules": len(seules), "copie": copies()[0].name if copies() else "", "historique": historique(c)}


def nom_libre(c, dossier, titre):
    titre = re.sub(r"\s+", " ", NOM_INTERDIT.sub(" ", titre)).strip(" .")[:90] or "Note de LiaS"
    base = cerveau.racine(c)
    for i in range(1, 100):
        rel = f"{dossier}/{titre}{'' if i == 1 else f' {i}'}.md".lstrip("/")
        if not (base / rel).exists():
            return rel
    raise outils.Refus("Choisis un autre titre.")


def dossiers(c):
    return sorted({k.rpartition("/")[0] for k in cerveau.fichiers(c)} - {""} | set(cerveau.sous_dossiers(c)) - set(c.get("prives", [])) | (set() if boite(c) else {"LiaS"}), key=outils.simple)


def noter(c, d, ecrire):
    """Garde une réponse : nouvelle note, ou ajout à la fin d'une note choisie."""
    texte = str(d["contenu"]).strip()
    if not texte:
        raise outils.Refus("La note est vide.")
    jour = time.strftime("%Y-%m-%d")
    if d.get("note"):
        a = {"type": "ajouter", "chemin": d["note"], "contenu": f"## {re.sub(r'\s+', ' ', str(d['titre'])).strip()[:120]}\n\n{texte}\n\n*Ajouté avec LiaS le {jour}, à vérifier.*"}
        appliquer(c, [a], f"Note complétée : {Path(d['note']).stem}", ecrire)
        return {"chemin": d["note"]}
    dossier = str(d.get("dossier") or boite(c) or "LiaS").strip("/")
    if dossier not in dossiers(c):
        raise outils.Refus("Ce dossier n'existe pas dans MyBrain.")
    rel, h = nom_libre(c, dossier, str(d["titre"])), habitudes(c)
    net = lambda x: re.sub(r'["\n\\]', "", str(x or "")).strip()[:120]
    genre, parent = net(d.get("genre")), str(d.get("parent") or "")
    tete, etiquettes = [], ["lias", "à-vérifier"]
    if genre:
        tete.append(f"type: {genre}" if re.fullmatch(r"[\w /-]+", genre) else f'type: "{genre}"')
        if h["etiquette"] and re.fullmatch(r"[\w/-]+", genre):
            etiquettes.insert(0, "type/" + genre)
    actions, base = [], cerveau.racine(c)
    if parent:
        if parent not in cerveau.fichiers(c):
            raise outils.Refus("La note parente est introuvable. Choisis-la dans la liste.")
        p = proprietes((base / parent).read_text("utf-8", "replace")[:4000])
        nom = Path(parent).stem if sum(Path(k).stem.lower() == Path(parent).stem.lower() for k in cerveau.fichiers(c)) == 1 else parent[:-3]
        forme = lambda x: {"liste": f"up:\n  - {x}", "crochets": f"up: [{x}]"}.get(h["forme"], f"up: {x}")
        matiere, seul = p.get("type", "").strip("\"' ").lower() in ("matiere", "matière"), lambda x: p.get(x) and "\n" not in p[x]
        # un concept dépend de la carte de son domaine, pas de la matière où il est vu
        tete.append(forme(p["up"]) if matiere and genre == "concept" and seul("up") and p["up"].startswith('"[[') else forme(f'"[[{nom}]]"'))
        if matiere or p.get("matiere") and genre != "concept":
            if seul("domaine"):
                tete.append(f"domaine: {p['domaine']}")
            if genre == "concept":
                tete.append(f"annees: [\"{net(p['annee'])}\"]" if seul("annee") else "annees: []")
            else:
                tete += [f"{x}: {p[x]}" for x in ("annee", "semestre") if seul(x)]
            tete.append(f'matiere: ["[[{nom}]]"]' if matiere else f"matiere: {p['matiere']}")
            etiquettes[1 if genre else 0:0] = [x for x in re.findall(r"(?:domaine|annee)/[^\s,\]\"']+", p.get("tags", ""))]
        if genre == "concept":
            tete.append("statut: à revoir")
            if matiere and not re.search(r"^#+\s.*vu dans", texte, re.M | re.I):
                texte += f"\n\n## Vu dans\n- [[{nom}]]"
        elif genre in ("tp", "projet"):
            tete.append("statut: en cours")
        if d.get("retour"):
            ou = {"concept": (r"concepts", "Concepts clés"), "tp": (r"\btp\b|projets", "TP & projets"), "projet": (r"\btp\b|projets", "TP & projets")}.get(genre, (r"ressources|documents|voir aussi", "Documents"))
            actions.append({"type": "inserer", "chemin": parent, "lignes": [f"- [[{Path(rel).stem}]]"], "section": ou[0], "titre": ou[1], "suite": True})
    if d.get("fichier"):
        import cours
        q = cours.fichier(c, d["fichier"])
        texte += f"\n\n## Fichier original\n- [{re.sub(r'([\[\]])', r'\\\1', q.name)}]({cours.lien(q)})"
    if re.match(r"https?://[^\s<>()\[\]\"]+$", str(d.get("adresse") or "")):
        texte += f"\n\n## Source\n- [{re.sub(r'([\[\]])', r'\\\1', re.sub(r'\s+', ' ', str(d.get('adresse_titre') or d['adresse']))[:120])}]({d['adresse']}), consultée le {jour}"
    tete.append(f"tags: [{', '.join(dict.fromkeys(etiquettes))}]")
    if h["date"]:
        tete.append(f"{h['date']}: {jour}")
    elif genre == "concept":
        tete.append(f"created: {jour}")
    tete.append(f'source: "LiaS, {net(d.get("ia"))}"')
    actions.insert(0, {"type": "creer", "chemin": rel, "contenu": "---\n" + "\n".join(tete) + f"\n---\n\n{texte}\n"})
    appliquer(c, actions, f"Note créée : {Path(rel).stem}", ecrire)
    return {"chemin": rel}


# ---------- style ----------
def note_style(c):
    k = next((k for k in cerveau.fichiers(c) if re.search(r"style d.?[ée]criture", k, re.I)), None)
    if not k:
        return None
    t = (cerveau.racine(c) / k).read_text("utf-8", "replace")
    return re.sub(r"\A\ufeff?---\r?\n.*?\r?\n---\r?\n?", "", t, flags=re.S)[:7000]


STYLE = """Tu réécris un texte pour qu'il suive le style d'écriture décrit ci-dessous.
Change seulement la façon d'écrire. N'ajoute, ne retire et ne corrige aucune information : chaque chiffre, nom, commande et réserve reste.
Les exemples du style montrent une manière d'écrire : ne reprends jamais leur contenu, leurs anecdotes ni leurs avis.
N'invente aucun ressenti, aucun avis et aucun souvenir : pas de « j'ai aimé », « m'a déçu » ou « m'a surpris » si le texte ne le dit pas.
Retire les tournures comme « Les notes indiquent que » ou « il est souligné que » : dis directement l'information.
Garde tels quels les liens entre doubles crochets comme [[Note]], les blocs de code et les titres.
Réponds seulement avec le texte réécrit, sans introduction.

Style :
"""


def copies_du_style(avant, apres, style):
    """Phrases de la réécriture qui viennent des exemples du style, ou qui prêtent un ressenti à l'utilisateur."""
    mots = lambda t: re.findall(r"\w+", outils.simple(t))
    suites = lambda t, n: {tuple(m[i:i + n]) for m in [mots(t)] for i in range(len(m) - n + 1)}
    s, a = suites(style, 5), suites(avant, 5)
    ressenti = re.compile(r"\b(m'a|m'ont|je suis|j'ai ete|je me suis)\s+(\w+\s+)?(decu\w*|surpris\w*|marque\w*|plu\w*|frustre\w*|impressionne\w*|etonne\w*|interesse\w*|aide\w*|appris\w*|content\w*|fier\w*)|\bj'ai (adore|aime|deteste|trouve|appris|compris)\b")
    sortie = []
    for p in re.split(r"(?<=[.!?:])\s+|\n+", apres):
        q = outils.simple(p).replace("’", "'")
        if suites(p, 5) & s - a or ressenti.search(q) and not ressenti.search(outils.simple(avant).replace("’", "'")):
            sortie.append(p.strip()[:140])
    return sortie[:4]


def verifier_style(avant, apres):
    """Ce qui a disparu ou est apparu pendant la réécriture : liens, nombres, commandes."""
    pieces = lambda t: Counter(re.findall(r"\[\[[^\]]+\]\]|`[^`\n]+`|\d+(?:[.,:/]\d+)*", t))
    a, b = pieces(avant), pieces(apres)
    # une phrase à la première personne apparue toute seule est peut-être un avis inventé
    moi = re.compile(r"(?<![\w-])(je|j['’]|m['’]|me|moi|mon|ma|mes)(?![\w-])|(?<![\w-])[jm]['’](?=\w)", re.I)
    connus = set(documents.racines(avant))
    phrases = [p.strip() for p in re.split(r"(?<=[.!?])\s+|\n+", apres)]
    avis = [p for p in phrases if moi.search(p) and (l := [x for x in documents.racines(p) if not x.isdigit()]) and sum(x in connus for x in l) < .75 * len(l)]
    return {"avis": avis[:4], "perdus": [x for x in a if x not in b][:8], "ajoutes": [x for x in b if x not in a][:8]}
