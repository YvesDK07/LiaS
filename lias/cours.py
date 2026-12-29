"""Cours : compare un dossier de cours aux liens file:/// de MyBrain, et prépare ce qui manque.
Lecture seule du dossier de cours. Les écritures passent par rangement.py, après le clic de l'utilisateur."""
import hashlib, os, re, unicodedata
from collections import Counter, defaultdict
from pathlib import Path
from urllib.parse import quote, unquote

import cerveau, documents, outils, rangement

LISIBLES = {".pdf", ".docx", ".pptx", ".xlsx"}
ANCIENS = {".doc", ".ppt", ".xls", ".odt", ".odp"}      # LiaS ne les lit pas, mais peut les relier
FICHIER = re.compile(r"file:///([^\s)>\]\"]+)", re.I)
AUTRES = re.compile(r"autres? [ée]tudiants?|^exemples?\b|cmake-build|__macosx", re.I)
TP = re.compile(r"(?<![a-z])(tp|lab|labo)[ _-]?\d*(?![a-z])", re.I)
PROJET = re.compile(r"(?<![a-z])projet", re.I)


def net(p):
    return unicodedata.normalize("NFC", str(p).replace("\\", "/")).casefold().rstrip("/")


def lien(p):
    return "file:///" + quote(Path(p).as_posix().lstrip("/") if os.name != "nt" else Path(p).as_posix(), safe="/:")


def notes(c):
    base, sortie = cerveau.racine(c), {}
    for k in cerveau.fichiers(c):
        try:
            sortie[k] = (base / k).read_text("utf-8", "replace")
        except OSError:
            pass
    return sortie


def cites(textes):
    """{fichier normalisé: [notes]}"""
    d = defaultdict(list)
    for k, t in textes.items():
        for x in FICHIER.findall(t):
            d[net(("" if re.match(r"[A-Za-z](:|%3A)", x) else "/") + unquote(x))].append(k)
    return d


def deviner(c):
    """Dossier de cours probable : le plus profond qui contient presque tous les fichiers cités."""
    compte, vrais, total = Counter(), {}, 0
    for t in notes(c).values():
        for x in FICHIER.findall(t):
            p = Path(("" if re.match(r"[A-Za-z](:|%3A)", x) else "/") + unquote(x))
            total += 1
            for q in p.parents:
                compte[net(q)] += 1
                vrais[net(q)] = q
    bons = [q for q, n in compte.items() if n >= .9 * total and len(vrais[q].parts) > 1]
    q = vrais[max(bons, key=len)] if bons else None
    return str(q) if q and q.is_dir() else ""


def valider(chemin):
    p = Path(outils.dossier_acceptable(chemin))
    if len(p.parts) < 2 or p == Path.home():
        raise outils.Refus("Choisis le dossier de tes cours, pas un disque entier.")
    return str(p)


def somme(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        while b := f.read(1 << 20):
            h.update(b)
    return h.digest()


def matieres(textes):
    """Notes de type matière, avec leurs propriétés."""
    return {k: p for k, t in textes.items() if re.sub("è", "e", (p := rangement.proprietes(t[:4000])).get("type", "").strip("\"' ").lower()) == "matiere"}


def bilan(c):
    base = Path(c.get("cours") or "")
    if not c.get("cours") or not base.is_dir():
        raise outils.Refus("Le dossier de cours est introuvable. Choisis-le de nouveau.")
    textes = notes(c)
    connus, mats = cites(textes), matieres(textes)
    par_nom = {Path(k).stem.casefold(): k for k in mats}
    tous, laisses, ecartes = [], set(c.get("cours_laisses") or []), 0
    for d, sous, noms in os.walk(base):
        sous[:] = [s for s in sous if not s.startswith((".", "$")) and s.lower() not in outils.IGNORES and not AUTRES.search(s)]
        if any(net(p) in connus for p in [Path(d), *Path(d).parents] if len(p.parts) > len(base.parts)):
            sous[:] = []                           # dossier déjà cité en entier par une note
            continue
        for n in noms:
            e = Path(n).suffix.lower()
            if n.startswith(("~$", ".")):
                continue
            if e in LISIBLES or e in ANCIENS:
                if (Path(d) / n).relative_to(base).as_posix() in laisses:
                    ecartes += 1
                else:
                    tous.append(Path(d) / n)
    faits = {p for p in tous if net(p) in connus}
    # même contenu, ou même nom en Word et en PDF : déjà connu
    tailles = defaultdict(list)
    for p in tous:
        try:
            tailles[p.stat().st_size].append(p)
        except OSError:
            pass
    empreintes, doubles = {}, set()
    for l in tailles.values():
        if len(l) > 1:
            for p in sorted(l, key=lambda p: (p not in faits, len(str(p)))):
                try:
                    e = somme(p)
                except OSError:
                    continue
                if e in empreintes and p not in faits:
                    doubles.add(p)
                empreintes.setdefault(e, p)
    souches = {(p.parent, p.stem.casefold()) for p in faits}
    vus = set()
    for p in sorted((p for p in tous if p not in faits and p not in doubles), key=lambda p: p.suffix.lower() != ".pdf"):
        s = (p.parent, p.stem.casefold())
        if s in souches or s in vus:
            doubles.add(p)
        vus.add(s)
    # matière de chaque dossier, d'après les notes qui citent déjà ses fichiers
    votes = defaultdict(Counter)
    for f, l in connus.items():
        for k in l:
            m = k if k in mats else next((par_nom[x[1].strip().rsplit("/", 1)[-1].casefold()] for x in rangement.LIEN.findall(rangement.proprietes(textes[k][:4000]).get("matiere", "")) if x[1].strip().rsplit("/", 1)[-1].casefold() in par_nom), None)
            if m:
                votes[f.rpartition("/")[0]][m] += 1

    def matiere(p):
        for q in p.parents:
            if len(q.parts) <= len(base.parts):
                break
            v = votes.get(net(q))
            if v and v.most_common(1)[0][1] >= .6 * sum(v.values()):
                return v.most_common(1)[0][0]
            mots = set(documents.racines(re.sub(r"[_-]", " ", q.name)))
            if mots and not re.fullmatch(r"(semestre|annee|s|p|i)?\s*\d?", outils.simple(q.name)):
                notes_ = sorted(((len(mots & x) / len(mots | x), k) for k, pr in mats.items() if (x := set(documents.racines(Path(k).stem)))), reverse=True)
                if notes_ and notes_[0][0] >= .6 and (len(notes_) < 2 or notes_[0][0] > notes_[1][0]):
                    return notes_[0][1]
        return ""
    groupes, faits_par = defaultdict(list), Counter(matiere(p) for p in faits)
    for p in tous:
        if p in faits or p in doubles:
            continue
        r = p.relative_to(base).as_posix()
        genre = "tp" if TP.search(p.stem) else "projet" if PROJET.search(p.stem) or any(PROJET.search(x) for x in p.relative_to(base).parts[:-1]) else "document"
        groupes[(matiere(p), "" if "/" not in r else r.rpartition("/")[0])].append({"chemin": r, "nom": p.name, "genre": genre, "taille": p.stat().st_size, "ancien": p.suffix.lower() in ANCIENS})
    liste = [{"matiere": m, "dossier": d, "fichiers": sorted(l, key=lambda f: outils.simple(f["nom"]))} for (m, d), l in groupes.items()]
    liste.sort(key=lambda g: (g["matiere"] == "", g["dossier"].casefold()))
    return {"cours": str(base), "groupes": liste, "total": len(tous), "connus": len(faits), "doubles": len(doubles), "manquants": sum(len(g["fichiers"]) for g in liste), "laisses": ecartes, "faits": dict(faits_par),
            "matieres": sorted(mats, key=outils.simple), "copie": bool(rangement.copies())}


def fichier(c, rel):
    if not c.get("cours"):
        raise outils.Refus("Choisis d'abord ton dossier de cours.")
    p = outils.verifier(str(Path(c["cours"]) / str(rel)), [c["cours"]])
    if not p.is_file():
        raise outils.Refus("Ce fichier a été déplacé.")
    return Path(c["cours"]) / str(rel)             # nom exact de l'explorateur, sans le résoudre


def relier(c, choix):
    """Actions qui ajoutent les fichiers choisis à leur matière, là où elle cite déjà ses fichiers."""
    par, base = defaultdict(list), cerveau.racine(c)
    for x in choix:
        p = fichier(c, x["chemin"])
        nom = re.sub(r"([\[\]])", r"\\\1", p.name)
        par[x["matiere"]].append(f"- [{nom}]({lien(p)})")
    actions = []
    for m, l in par.items():
        rangement.cible(c, m)
        if len(l) != len(set(l)):
            l = list(dict.fromkeys(l))
        actions.append({"type": "inserer", "chemin": m, "lignes": l, "ancre": "file:///", "section": r"fichiers|documents|ressources", "titre": "Fichiers originaux"})
    return actions


# ---------- brouillon de note ----------
RELEVER = """Tu lis une partie d'un document de cours. Relève en français ce qu'il faut retenir : notions définies, étapes, résultats, chiffres, pièges.
Écris des points courts. N'ajoute rien qui n'est pas dans le texte. S'il n'y a rien d'utile (sommaire, page de garde), réponds seulement : RIEN"""
COMMUN = """Tu rédiges une note de cours en français, à la première personne, à partir d'un relevé. Règles :
- Utilise seulement le relevé. N'invente aucun fait, aucun chiffre, aucun ressenti. Si une partie manque, écris « À compléter ».
- Phrases claires. Chaque point dit pourquoi, pas seulement quoi.
- En cybersécurité : la méthode, les concepts et la défense. Jamais de commande offensive, de charge utile ni de procédure d'attaque.
- Aucun nom d'étudiant, identifiant, mot de passe, téléphone ou e-mail.
- Pas de deux-points dans un titre. Réponds seulement avec la note, sans titre principal ni introduction.
Suis exactement ces titres :
"""
PLANS = {"tp": "## Objectif\n## Environnement\n## Ce que j'ai fait, étape par étape\n## Résultats\n## Ce que j'ai appris",
         "projet": "## Objectif\n## Méthode\n## Résultats\n## Ce que j'ai appris",
         "document": "## En une phrase\n## Ce qu'il faut retenir\n## Les notions importantes\n## Les pièges à éviter"}


def rediger(c, rel, genre, demander, taille):
    p = fichier(c, rel)
    if p.stat().st_size > 60e6:
        raise outils.Refus("Ce fichier dépasse 60 Mo.")
    texte = outils.contenu(p)
    lots = documents.parts(texte, taille)
    vus, releves = lots[:14], []
    for i, l in enumerate(vus):
        yield {"fait": i, "total": len(vus) + 1}
        r = yield from demander(RELEVER, f"Document « {p.name} », partie {i + 1} sur {len(lots)}.\n\n{l}", 900)
        if r and not re.match(r"\W*rien\b", r, re.I):
            releves.append(r)
    if not releves:
        raise outils.Refus("L'IA n'a rien trouvé à retenir dans ce fichier. Relie-le simplement à sa matière.")
    yield {"fait": len(vus), "total": len(vus) + 1}
    note = yield from demander(COMMUN + PLANS.get(genre, PLANS["document"]), "Relevé :\n" + "\n\n".join(releves)[:int(taille * 1.3)], 1800)
    nombres = lambda t: set(re.findall(r"\d+(?:[.,:/]\d+)*", t))
    inconnus = sorted(nombres(re.sub(r"^\s*\d+[.)]", "", note, flags=re.M)) - nombres(texte))[:10]
    yield {"fin": True, "note": note, "inconnus": inconnus, "coupe": len(lots) - len(vus)}
