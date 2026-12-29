"""Quiz mené par LiaS : l'IA écrit une question et sa réponse, LiaS garde la réponse cachée, corrige, compte et enchaîne."""
import random, re

import documents, outils

TOTAL = 10
FORMES = ("une question ouverte dont la réponse tient en une phrase", "un choix entre quatre réponses", "un petit cas concret en deux phrases, suivi d'une question dont la réponse tient en une phrase")
ANGLES = ("ce que c'est et à quoi ça sert", "la différence entre deux types ou deux notions proches", "une erreur classique et sa conséquence", "le fonctionnement, étape par étape", "un terme technique à définir",
          "une limite : ce que ça ne protège pas ou ne fait pas", "un choix à faire dans une situation réelle", "pourquoi une règle ou une bonne pratique existe", "le lien avec une autre notion du cours", "un exemple précis donné dans le cours")
NIVEAU = re.compile(r"[,;(]?\s*\b(niveau\s+)?(tr[eè]s\s+)?(facile|simple|d[ée]butant|moyen|interm[ée]diaire|difficile|dur|avanc[ée]|expert)s?\b\)?", re.I)
PASSE = re.compile(r"^\W*(je (ne )?sais? pas|j ?sais pas|jsp|aucune idee|passe|suivante?|je passe|joker|la reponse|donne la reponse)\b")
FIN = re.compile(r"^\W*(stop|fin|arrete|on arrete|termine|c'est bon|bilan)\W*$")

QUESTION = """Tu prépares UNE question de révision en français sur le sujet donné. Tu n'écris ni fiche, ni résumé, ni conseil.
La question porte sur un seul point important du sujet. Elle est claire toute seule, ne contient pas sa réponse et ne se répond pas par oui ou non.
La réponse contient une seule idée : exactement ce que la question demande, rien de plus.
Réponds exactement sous cette forme, sans rien d'autre :
QUESTION : la question
REPONSE : la bonne réponse, en une phrase
POURQUOI : une phrase qui explique pourquoi c'est la bonne réponse"""
ESSENTIEL = """
ESSENTIEL : l'idée qu'une bonne réponse doit contenir, en moins de dix mots, sans détail ni exemple. S'il en faut vraiment deux, sépare-les par un point-virgule"""
CHOIX = """
FAUX : une mauvaise réponse crédible
FAUX : une autre mauvaise réponse crédible
FAUX : une troisième mauvaise réponse crédible"""
IDEES = """Tu vérifies quelles idées sont présentes dans la réponse d'un étudiant.
Une idée est présente si le sens y est, même avec des mots simples, une phrase courte ou des fautes d'orthographe.
Une erreur est une affirmation fausse. Une réponse courte, simple ou incomplète n'est pas une erreur.
Réponds exactement sous cette forme, sans rien d'autre :
{lignes}
ERREUR : non, ou une phrase qui corrige l'affirmation fausse en tutoyant l'étudiant"""
CORRIGER = """Tu corriges la réponse d'un étudiant. Compare le sens de sa réponse à la réponse attendue, pas les mots ni l'orthographe.
Juge seulement ce que la question demande. Si la réponse attendue contient un détail que la question ne demande pas, son absence ne compte pas.
juste : l'idée principale est là. presque : une partie importante manque ou est inexacte. faux : l'idée est absente ou contraire.
Parle-lui directement en le tutoyant : « tu », jamais « l'étudiant ». Ne le félicite pas et ne pose pas de question. Réponds exactement sous cette forme :
VERDICT : juste, presque ou faux
POURQUOI : une ou deux phrases qui expliquent le point important"""


def champ(texte, nom):
    return [x.strip(" *\t") for x in re.findall(rf"^\W*{nom}\W*?\s*:\s*\**\s*(.+)$", texte, re.M | re.I) if x.strip(" *\t")]


def sujet_de(message):
    n = NIVEAU.search(message)
    mot = outils.simple(n[3]) if n else ""
    niveau = 1 if re.match("facile|simple|debutant", mot) else 3 if re.match("difficile|dur|avance|expert", mot) else 2
    sujet = re.sub(r"\s+", " ", NIVEAU.sub("", message) if n else message).strip(" ,.;:!?\n")
    return (sujet or message.strip())[:200], niveau


def points(verdicts):
    return sum({"juste": 1, "presque": .5}.get(v, 0) for v in verdicts)


def nombre(x):
    return f"{x:g}".replace(".", ",")


def poser(sujet, niveau, passees, notes, consignes, demander):
    """Une nouvelle question. LiaS la refuse si elle répète, dévoile sa réponse ou sort des notes."""
    k = len(passees)
    forme = FORMES[k % 3]
    systeme = QUESTION + (CHOIX if k % 3 == 1 else ESSENTIEL) + (f"\n\nConsignes de l'utilisateur :\n{consignes}" if consignes else "")
    dur = {1: "facile, pour quelqu'un qui débute", 2: "moyen", 3: "difficile, qui demande de raisonner"}[niveau]
    connu, secours = set(documents.racines(notes)), None
    for essai in range(3):
        demande = (f"{notes}\n\nTire la question et la réponse seulement de ces notes.\n\n" if notes else "") + f"Sujet : {sujet}\nAngle : {ANGLES[(k + essai) % len(ANGLES)] if essai else ANGLES[k % len(ANGLES)]}\nForme : {forme}\nNiveau : {dur}"
        if passees:
            demande += "\nQuestions déjà posées, choisis un autre point :\n" + "\n".join(f"- {p['question']} (réponse : {p['attendu']})" for p in passees[-10:])
        r = yield from demander(systeme, demande, 420, .4 + .2 * essai)
        q, a, faux = champ(r, "question"), champ(r, r"r[ée]ponse"), champ(r, "faux")
        if not q or not a:
            continue
        note = re.findall(r"\[(\d+)\]", q[0] + a[0])
        q, a = (re.sub(r"\s*\[\d+(?:, ?\d+)*\]", "", x).strip() for x in (q[0], a[0]))
        x = {"question": q[:600], "attendu": a[:500], "note": int(note[0]) if note else None}
        if m := champ(r, "pourquoi"):
            x["pourquoi"] = re.sub(r"\s*\[\d+\]", "", m[0])[:400]
        if k % 3 != 1 and (m := champ(r, "essentiel")):    # une idée étrangère à la réponse ne compte pas
            ra = set(documents.racines(a))
            x["essentiel"] = [i for i in (re.sub(r"\s*\[\d+\]", "", i).strip(" .*") for i in m[0].split(";")) if i and len(set(documents.racines(i)) & ra) >= .5 * max(1, len(set(documents.racines(i))))][:2]
        if k % 3 == 1:
            a = x["attendu"] = x["attendu"].rstrip(" .")     # un point en trop ne doit pas trahir la bonne réponse
            choix = list(dict.fromkeys([a, *(re.sub(r"\s*\[\d+\]", "", f)[:300].rstrip(" .") for f in faux)]))[:4]
            if len(choix) < 3:
                continue
            random.shuffle(choix)
            x["choix"], x["bon"] = choix, choix.index(a)
        ma, mq = set(documents.racines(a)), set(documents.racines(q))
        repete = any(len(mq & (b := set(documents.racines(p["question"])))) > .7 * max(1, len(mq | b)) for p in passees)
        repete = repete or any(len(ma) >= 2 and len(ma & (b := set(documents.racines(p["attendu"])))) > .6 * max(1, len(ma | b)) for p in passees)
        ouinon = bool(re.match(r"\W*(oui|non)\b", a, re.I))
        devoile = len(ma) >= 3 and len(ma & mq) >= .9 * len(ma)
        hors = notes and len(ma) >= 3 and len(ma & connu) < .5 * len(ma)
        if not (repete or devoile or hors or ouinon):
            return x
        secours = secours or (None if repete or devoile or ouinon else x)
    return secours


def indice(q):
    """Indice sans IA, donc jamais faux : deux mauvais choix en moins, ou la réponse à trous."""
    if q.get("choix"):
        faux = random.Random(q["question"]).choice([i for i in range(len(q["choix"])) if i != q["bon"]])   # toujours le même pour une question
        return "la bonne réponse est " + " ou ".join("ABCD"[i] for i in sorted((q["bon"], faux))) + "."
    dits = set(documents.racines(q["question"]))

    def trou(m):
        r = documents.racines(m[0])
        return m[0][0] + "…" if len(m[0]) > 3 and r and r[0] not in dits else m[0]
    return "complète la phrase. « " + re.sub(r"[^\W\d_]+", trou, q["attendu"]) + " »"


def corriger(q, reponse, notes, demander):
    s = outils.simple(reponse).strip()
    if q.get("choix"):                             # choix multiple : correction exacte, sans IA
        m = re.match(r"^\W*(?:reponse |la |le )?([a-d])\b(?![' ’]\w)", s) or re.match(r"^\W*([1-4])\W*$", s)
        i = "abcd".find(m[1]) if m and m[1].isalpha() else int(m[1]) - 1 if m else next((i for i, c in enumerate(q["choix"]) if outils.simple(c).strip(" .") == s.strip(" .")), None)
        if i is not None and i < len(q["choix"]):
            return ("juste" if i == q["bon"] else "faux"), q.get("pourquoi", "")
    idees = q.get("essentiel")
    if idees:                                      # l'IA repère les idées, LiaS décide du verdict
        lignes = "\n".join(f"IDEE {i} : oui ou non" for i in range(1, len(idees) + 1))
        r = yield from demander(IDEES.format(lignes=lignes), f"Question : {q['question']}\nRéponse attendue : {q['attendu']}\n" + "\n".join(f"Idée {i} : {x}" for i, x in enumerate(idees, 1)) + f"\nRéponse de l'étudiant : {reponse[:1500]}", 160, .1)
        vues = [champ(r, rf"id[ée]e {i}") for i in range(1, len(idees) + 1)]
        if all(vues):
            vues = [outils.simple(v[0]).startswith("oui") for v in vues]
            e = (champ(r, "erreur") or [""])[0]
            if re.match(r"\W*(non|aucune?|rien|neant)\b", outils.simple(e)) or re.search(r"manqu|simpl|incompl|precis|oubli|vague|court|mentionn", outils.simple(e)):
                e = ""                             # un oubli n'est pas une erreur
            verdict = "faux" if not any(vues) else "presque" if e or not all(vues) else "juste"
            manque = " ; ".join(i for i, v in zip(idees, vues) if not v)
            dit = e[:400] if e else f"Il te manque : {manque}." if verdict == "presque" else q.get("pourquoi", "")
            return verdict, dit
    r = yield from demander(CORRIGER, (notes + "\n\n" if notes else "") + f"Question : {q['question']}\nRéponse attendue : {q['attendu']}\nRéponse de l'étudiant : {reponse[:1500]}", 260, .1)
    v, p = champ(r, "verdict"), champ(r, "pourquoi")
    m = re.search(r"juste|presque|faux", outils.simple(v[0] if v else r))
    if p:                                          # un petit modèle retombe vite dans « l'étudiant a… »
        p[0] = re.sub(r"\bL['’]étudiant(?:e)?\s+a\b", "Tu as", p[0], flags=re.I)
        p[0] = re.sub(r"\bL['’]étudiant(?:e)?\s+(?:n['’]a)\b", "Tu n'as", p[0], flags=re.I)
        p[0] = re.sub(r"\b(?:la réponse|la réponse donnée) de l['’]étudiant(?:e)?\b", "ta réponse", p[0], flags=re.I)
        p[0] = p[0][:1].upper() + p[0][1:]
    return (m[0] if m else None), re.sub(r"\n+", " ", p[0] if p else "")[:600]


def afficher(q, n):
    t = f"**Question {n} sur {TOTAL}**\n\n{q['question']}"
    if q.get("choix"):
        t += "\n\n" + "\n".join(f"- **{'ABCD'[i]}.** {c}" for i, c in enumerate(q["choix"]))
    return t


def mener(message, passees, notes, consignes, demander):
    """Un tour de quiz. passees : questions déjà posées, avec leur verdict. Produit le texte à afficher et l'état à garder."""
    s = outils.simple(message).replace("’", "'").strip()
    enc = passees[-1] if passees and not passees[-1].get("fini") else None
    if not enc:                                    # nouveau quiz
        sujet, niveau = sujet_de(message)
        yield {"encours": "Préparation de la première question"}
        q = yield from poser(sujet, niveau, [], notes, consignes, demander)
        if not q:
            raise outils.Refus("L'IA n'a pas réussi à préparer une question. Précise le sujet, par exemple « pare-feu, règles de filtrage ».")
        yield {"texte": afficher(q, 1) + "\n\n*Réponds avec tes mots. Écris « indice », « passe » ou « stop » quand tu veux.*", "quiz": {**q, "sujet": sujet, "niveau": niveau, "n": 1}}
        return
    sujet, niveau, faits = enc["sujet"], enc["niveau"], [p for p in passees if p.get("n")]
    faits = list({p["n"]: p for p in faits}.values())             # un indice garde la même question
    jugees = [p for p in faits if p.get("verdict")]
    if FIN.search(s):
        yield {"texte": bilan(jugees), "quiz": {"sujet": sujet, "niveau": niveau, "fini": True}}
        return
    if re.match(r"^\W*(un |donne(-moi)? un )?indice\b", s):
        r = indice(enc)
        yield {"texte": f"**Indice :** {r}\n\n{afficher(enc, enc['n'])}", "quiz": enc}
        return
    if s.endswith("?") and len(s) > 8 and not enc.get("choix") and re.match(r"^\W*(c'est quoi|qu'est|pourquoi|comment|je comprends pas|tu peux|peux-tu|que veut|ca veut)", s):
        yield {"encours": "Je t'explique"}
        r = yield from demander("Réponds en français en deux phrases à l'étudiant, sans donner la réponse du quiz.", (notes + "\n\n" if notes else "") + f"Quiz en cours : {enc['question']}\nRéponse à ne pas dire : {enc['attendu']}\nQuestion de l'étudiant : {message[:500]}", 200, .2)
        yield {"texte": f"{r}\n\nOn reprend.\n\n{afficher(enc, enc['n'])}", "quiz": enc}
        return
    yield {"encours": "Correction"}
    if PASSE.search(s):
        verdict, pourquoi = "passe", ""
    else:
        verdict, pourquoi = yield from corriger(enc, message, notes, demander)
        if not verdict:
            raise outils.Refus("L'IA n'a pas réussi à corriger cette réponse. Renvoie-la, ou écris « passe ».")
    source = f" [{enc['note']}]" if enc.get("note") else ""
    texte = {"juste": "**Juste.**", "presque": "**Presque.**", "faux": "**Faux.**", "passe": "**Passée.**"}[verdict] + (f" {pourquoi}" if pourquoi else "")
    if verdict != "juste" or enc.get("choix"):
        texte += f"\n\nRéponse attendue : {('ABCD'[enc['bon']] + '. ') if enc.get('choix') else ''}{enc['attendu']}{source}"
    elif source:
        texte += source
    jugees.append({**enc, "verdict": verdict})
    yield {"jugee": {"n": enc["n"], "verdict": verdict}}
    texte += f"\n\nScore : {nombre(points([p['verdict'] for p in jugees]))} sur {len(jugees)}"
    yield {"texte": texte}
    if len(jugees) >= TOTAL:
        yield {"texte": "\n\n---\n\n" + bilan(jugees), "quiz": {"sujet": sujet, "niveau": niveau, "fini": True}}
        return
    deux = [p["verdict"] for p in jugees[-2:]]
    niveau = min(3, niveau + 1) if deux == ["juste", "juste"] else max(1, niveau - 1) if len(deux) == 2 and not points(deux) else niveau
    yield {"encours": "Préparation de la question suivante"}
    q = yield from poser(sujet, niveau, jugees, notes, consignes, demander)
    if not q:
        yield {"texte": "\n\n---\n\nJe ne trouve plus de nouvelle question sur ce sujet.\n\n" + bilan(jugees), "quiz": {"sujet": sujet, "niveau": niveau, "fini": True}}
        return
    yield {"texte": "\n\n---\n\n" + afficher(q, len(jugees) + 1), "quiz": {**q, "sujet": sujet, "niveau": niveau, "n": len(jugees) + 1}}


def bilan(jugees):
    if not jugees:
        return "Quiz arrêté avant la première réponse."
    p = points([x["verdict"] for x in jugees])
    t = f"**Score final : {nombre(p)} sur {len(jugees)}**"
    rates = [x for x in jugees if x["verdict"] != "juste"]
    if not rates:
        return t + "\n\nTout est juste. Refais un quiz en ajoutant « difficile » pour aller plus loin."
    return t + "\n\nÀ revoir :\n\n" + "\n".join(f"- {x['question']}\n  - {x['attendu']}" for x in rates)
