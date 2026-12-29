"""Mémoire de LiaS : de courtes phrases validées par l'utilisateur, gardées dans un seul fichier sur son PC.
Rien n'y entre sans son accord. Vers une IA en ligne, seuls les souvenirs qu'il a autorisés partent."""
import json, re, secrets, threading, time

import documents, outils

FICHIER = None                                     # fixé par lias.py
GENRES = {"moi": "Lui", "cours": "Ses cours", "projets": "Ses projets", "preferences": "Ses préférences"}
MAXI, LONG = 400, 300
VERROU = threading.RLock()
SECRET = re.compile(r"(mots? de passe|\bmdp\b|password|passphrase|code pin|code secret|cl[ée]s? (api|secr[eè]te|priv[ée]e)|\btoken\b)[^.\n]{0,40}(\best\b|\bc'est\b|:|=)"
                    r"|\b(sk|pk|ghp|xox[bp]|tvly|AIza)[-_A-Za-z0-9]{14,}|(?<!\d)(?:\d[ -]?){13,19}(?!\d)|\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]{4}){4,}", re.I)
PERSO = re.compile(r"\b(je|j|mon|ma|mes|moi|m|appelle|retiens|souviens|memorise|prefere\w*|toujours|jamais|desormais|dorenavant|a partir de maintenant|evite|arrete de)\b")
EXPLICITE = re.compile(r"\b(?:retiens|souviens[- ]toi|n'oublie pas|m[ée]morise|garde en m[ée]moire|note)(?: bien)?(?:,)?(?: ceci| [çc]a)?(?:\s+que\s+|\s+qu['’]\s*|\s*:\s*)([^\n]+)", re.I)


def lire():
    try:
        d = json.loads(FICHIER.read_text("utf-8"))
        return {"liste": list(d["liste"]), "refus": list(d.get("refus", []))}
    except FileNotFoundError:
        return {"liste": [], "refus": []}
    except (OSError, ValueError, KeyError, TypeError):
        raise outils.Refus("Le fichier de la mémoire est illisible. LiaS n'y touche pas pour ne rien perdre.")


def propre(t):
    t = re.sub(r"\s+", " ", str(t)).strip(" -•*\"«»")[:LONG]
    if len(t) < 3:
        raise outils.Refus("Écris le souvenir en une phrase.")
    if SECRET.search(t):
        raise outils.Refus("LiaS ne garde pas les mots de passe, clés et numéros de carte. Utilise un gestionnaire de mots de passe.")
    return t


def gerer(d, ecrire):
    """Ajoute, modifie, supprime ou refuse un souvenir. Renvoie la liste à jour."""
    with VERROU:
        m = lire()
        if d.get("tout"):
            m = {"liste": [], "refus": []}
        elif d.get("refuser"):
            m["refus"] = [*m["refus"], re.sub(r"\s+", " ", str(d["refuser"]))[:LONG]][-200:]
        elif d.get("supprimer"):
            m["liste"] = [s for s in m["liste"] if s["id"] != d["supprimer"]]
        elif d.get("texte") is not None:
            projet = documents.ident(d["projet"]) if d.get("projet") else None
            s = {"id": documents.ident(d.get("id") or secrets.token_hex(6)), "texte": propre(d["texte"]), "genre": d["genre"] if d.get("genre") in GENRES else "moi",
                 "projet": projet, "ligne": d.get("ligne") is True, "date": int(d.get("date") or time.time() * 1000)}
            place = next((i for i, x in enumerate(m["liste"]) if x["id"] == s["id"]), None)
            if place is not None:
                m["liste"][place] = s
            elif len(m["liste"]) >= MAXI:
                raise outils.Refus(f"La mémoire est pleine : {MAXI} souvenirs. Efface ceux qui ne servent plus.")
            else:
                m["liste"].append(s)
        FICHIER.parent.mkdir(parents=True, exist_ok=True)
        ecrire(FICHIER, json.dumps(m, ensure_ascii=False, indent=1))
        return {"liste": m["liste"]}


def oublier_projet(projet, ecrire):
    with VERROU:
        m = lire()
        reste = [s for s in m["liste"] if s.get("projet") != projet]
        if len(reste) != len(m["liste"]):
            ecrire(FICHIER, json.dumps({**m, "liste": reste}, ensure_ascii=False, indent=1))


def utiles(projet, question, en_ligne, budget):
    """Souvenirs à montrer : ceux du projet ouvert et les généraux. S'il y en a trop, préférences puis plus proches de la question."""
    try:
        liste = [s for s in lire()["liste"] if s.get("projet") in (None, projet or None) and (s.get("ligne") or not en_ligne)]
    except outils.Refus:
        return []
    if sum(len(s["texte"]) + 3 for s in liste) > budget:
        mots = set(documents.racines(question))
        note = lambda s: (s["genre"] == "preferences", len(mots & set(documents.racines(s["texte"]))), bool(s.get("projet")), s["date"])
        gardes, reste = [], budget
        for s in sorted(liste, key=note, reverse=True):
            if len(s["texte"]) + 3 <= reste:
                gardes.append(s)
                reste -= len(s["texte"]) + 3
        liste = gardes
    return liste


def consigne(liste):
    if not liste:
        return ""
    blocs = []
    for g, titre in GENRES.items():
        l = [s["texte"] for s in liste if s["genre"] == g]
        if l:
            blocs.append(f"{titre} :\n" + "\n".join("- " + t for t in l))
    return ("Souvenirs écrits par l'utilisateur, où « je » le désigne. Applique ses préférences sans qu'il les répète. "
            "Sers-toi du reste seulement si la question s'y rapporte, sans le réciter. Son message actuel passe avant.\n" + "\n".join(blocs))


# ---------- propositions ----------
EXTRAIRE = """Tu repères ce qui mérite d'être retenu pour de futures conversations dans le message d'un utilisateur.
Garde seulement un fait durable sur lui (identité, études, projet, matériel, habitude) ou une préférence sur la façon de lui répondre.
Ignore la question elle-même, ce qui ne vaut que pour aujourd'hui, les suppositions, les autres personnes et tout mot de passe.
Une ligne par souvenir, deux au plus, au format : genre | phrase courte qui commence par « Je », « Mon », « Ma » ou un verbe à l'impératif.
Genres : moi, cours, projets, preferences.
S'il n'y a rien de durable, ce qui est le plus fréquent, réponds seulement : RIEN

Message : Comment marche ARP ?
RIEN
Message : Je suis en alternance chez Orange, tu peux m'expliquer le NAT ?
moi | Je suis en alternance chez Orange
Message : Fais plus court, je préfère toujours les listes. Et c'est quoi un VLAN ?
preferences | Réponds court, avec des listes"""


def explicite(message):
    m = EXPLICITE.search(message)
    return m[1].strip() if m else None


def concerne(message):
    return 8 < len(message) < 4000 and bool(PERSO.search(outils.simple(message)))


def deviner(t):
    s = outils.simple(t)
    if re.search(r"\b(prefere\w*|toujours|jamais|repon\w*|evite|tutoie\w*|vouvoie\w*|ecris|explique)\b", s):
        return "preferences"
    if re.search(r"\b(cours|examens?|partiels?|matieres?|profs?|professeurs?|tp|td|annee|semestre|revis\w*)\b", s):
        return "cours"
    return "projets" if re.search(r"\b(projets?|application|site|developpe\w*)\b", s) else "moi"


def proche(a, b):
    a, b = set(documents.racines(a)), set(documents.racines(b))
    return len(a & b) / len(a | b) if a and b else 0.0


def trier(brut, message, projet, ancre=True):
    """Garde les propositions fondées sur le message, ni déjà connues ni déjà refusées."""
    m, dits, sortie = lire(), set(documents.racines(message)), []
    connus = [s for s in m["liste"] if s.get("projet") in (None, projet or None)]
    for genre, texte in brut[:2]:
        try:
            texte = propre(texte)
        except outils.Refus:
            continue
        mots = documents.racines(texte)
        if not mots or (ancre and sum(x in dits for x in mots) < .6 * len(mots)):
            continue                               # l'IA a inventé
        if ancre and any(proche(texte, r) > .7 for r in m["refus"]):
            continue
        notes = sorted(((proche(texte, s["texte"]), s) for s in connus), key=lambda x: -x[0])
        if notes and notes[0][0] > .92 or any(proche(texte, s["texte"]) > .7 for s in sortie):
            continue
        s = {"texte": texte[0].upper() + texte[1:], "genre": genre if genre in GENRES else deviner(texte)}
        s["ici"] = bool(projet) and s["genre"] in ("cours", "projets")
        if notes and notes[0][0] >= .45:
            s["remplace"] = {"id": notes[0][1]["id"], "texte": notes[0][1]["texte"]}
        sortie.append(s)
    return sortie


def lignes(reponse):
    brut = []
    for l in reponse.split("\n"):
        m = re.match(r"\W*(moi|cours|projets?|pr[ée]f[ée]rences?)\W*\|\s*(.+)", l.strip(), re.I)
        if m:
            g = outils.simple(m[1])
            brut.append(({"projet": "projets", "preference": "preferences"}.get(g, g), m[2]))
    return brut


def proposer(d, demander):
    """Cherche un souvenir dans le seul message tapé : ni les fichiers, ni les pages web, ni la réponse de l'IA."""
    message, projet = str(d.get("message") or ""), d.get("projet") or None
    direct = explicite(message)
    if direct:
        yield {"souvenirs": trier([(deviner(direct), direct)], message, projet, ancre=False), "secret": bool(SECRET.search(direct))}
        return
    if d.get("fournisseur") != "ollama" or not concerne(message):
        yield {"souvenirs": []}
        return
    reponse = yield from demander(EXTRAIRE, "Message : " + message[:3000])
    yield {"souvenirs": trier(lignes(reponse), message, projet)}
