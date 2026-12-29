"""Skills (méthodes réutilisables), assistants, et export d'une réponse. Tout est en texte simple, un fichier par élément."""
import io, json, re, zipfile
from xml.sax.saxutils import escape

import documents, outils

DEPART = [
    {"id": "fiche", "nom": "Fiche de révision", "commande": "fiche", "aide": "Le sujet, par exemple : pare-feu", "cerveau": True, "reflechir": "non", "creativite": .3,
     "note": {"genre": "fiche", "dossier": "60 Ressources/Fiches de révision", "prefixe": "Fiche — "},
     "texte": """Écris une fiche de révision sur le sujet demandé. Elle tient sur une page et se relit en cinq minutes.
Suis exactement ces titres, dans cet ordre :

## En une phrase
La définition la plus simple et la plus juste.

## Pourquoi ça existe
Le problème que ça règle, en deux phrases.

## Comment ça marche
Les étapes numérotées. Chaque étape dit aussi pourquoi.

## Exemple
Un seul exemple concret, avec des valeurs.

## Pièges à éviter
Trois points au plus : l'erreur, puis ce qu'il faut faire.

## Pour me tester
Trois questions. Les réponses viennent à la fin, après la ligne « Réponses ».

N'invente aucun chiffre. S'il te manque une information, écris « À compléter ». En cybersécurité, reste sur les concepts et la défense."""},
    {"id": "quiz", "nom": "Quiz", "commande": "quiz", "aide": "Le sujet et le niveau, par exemple : TLS, facile", "cerveau": True, "reflechir": "non", "creativite": .5,
     "texte": """LiaS mène le quiz : une question à la fois, dix au plus, avec le score. Écris ici ce que tu veux pour les questions.

Interroge sur ce qui tombe à l'examen : définitions, rôles, ordre des étapes, différences, erreurs classiques.
Reste sur les concepts et la défense."""},
    {"id": "rapporttp", "nom": "Rapport de TP", "commande": "tp", "aide": "Colle ici tes notes, mesures et commandes", "cerveau": False, "reflechir": "auto", "creativite": .3,
     "note": {"genre": "tp", "dossier": "", "prefixe": ""},
     "texte": """Transforme les notes de l'utilisateur en rapport de TP clair, à la première personne.
Suis ces titres :

## Objectif
## Environnement
## Démarche
Les étapes dans l'ordre. Pour chacune : ce qui est fait, pourquoi, et ce qui est observé.
## Résultats
Compare la théorie et ce qui a été mesuré. Un tableau s'il y a plusieurs valeurs.
## Problèmes rencontrés
Le problème, sa cause, la solution.
## Ce que j'ai appris

Utilise seulement ses notes. N'invente ni mesure, ni commande, ni résultat : écris « À compléter » et liste à la fin ce qui manque.
Garde ses commandes telles quelles. Ne laisse aucun mot de passe ni donnée personnelle."""},
    {"id": "simple", "nom": "Explique simplement", "commande": "simple", "aide": "Ce que tu veux comprendre", "cerveau": False, "reflechir": "auto", "creativite": .6,
     "texte": """Explique le sujet à quelqu'un d'intelligent qui le découvre.
1. Commence par une comparaison avec la vie de tous les jours, en deux phrases.
2. Donne ensuite la vraie explication, pas à pas, en définissant chaque mot technique.
3. Dis où la comparaison s'arrête d'être juste.
4. Termine par une question courte pour vérifier que c'est compris.
Si tu n'es pas sûr d'un point, dis-le."""},
    {"id": "corriger", "nom": "Corriger mon texte", "commande": "corrige", "aide": "Colle ton texte ici", "cerveau": False, "reflechir": "non", "creativite": .2,
     "texte": """Corrige l'orthographe, la grammaire, les accords et la ponctuation du texte de l'utilisateur.
Garde ses mots, son ton et ses idées : ne réécris pas ce qui est déjà juste, n'ajoute rien.
Réponds en deux parties :

## Texte corrigé
Le texte entier.

## Ce que j'ai corrigé
Un tableau : avant, après, la règle en quelques mots. Regroupe les erreurs identiques. Dix lignes au plus."""},
]
VIEUX_QUIZ = """Fais réviser l'utilisateur avec un quiz sur le sujet demandé.
Pose une seule question à la fois, puis arrête-toi et attends sa réponse. Ne donne jamais la réponse avant.
Après chaque réponse :
1. Dis « Juste », « Presque » ou « Faux ».
2. Explique pourquoi en une ou deux phrases.
3. Donne le score, par exemple 3 sur 4.
4. Pose la question suivante, un peu plus difficile si c'était juste, plus simple sinon.
Varie : définition, choix entre quatre réponses, cas concret. Après dix questions, ou s'il écrit « stop », donne le score final et les deux points à revoir."""
CHAMPS = {"id", "nom", "commande", "aide", "cerveau", "reflechir", "creativite", "texte", "regles", "note", "date", "contexte"}


def nettoyer(s):
    s = {k: v for k, v in s.items() if k in CHAMPS}
    s["id"] = documents.ident(s["id"])
    s["nom"] = re.sub(r"\s+", " ", str(s.get("nom") or "")).strip()[:50]
    if not s["nom"] or not str(s.get("texte") or "").strip():
        raise outils.Refus("Donne un nom et une méthode au skill.")
    s["commande"] = re.sub(r"[^a-z0-9-]", "", outils.simple(str(s.get("commande") or s["nom"])).replace(" ", "-"))[:24] or s["id"][:12]
    s["texte"], s["aide"] = str(s["texte"])[:8000], str(s.get("aide") or "")[:120]
    s["regles"] = [re.sub(r"\s+", " ", str(r)).strip()[:240] for r in s.get("regles") or [] if str(r).strip()][-20:]
    s["reflechir"] = s.get("reflechir") if s.get("reflechir") in ("auto", "oui", "non") else "auto"
    c = s.get("creativite")
    s["creativite"] = max(0.0, min(1.2, float(c))) if isinstance(c, (int, float)) and not isinstance(c, bool) else None
    s["cerveau"] = s.get("cerveau") is True
    s["contexte"] = s.get("contexte") if s.get("contexte") in (4096, 8192, 16384, 32768) else 0
    return s


def consigne(s):
    t = f"Méthode à suivre, « {s['nom']} » :\n{s['texte'].strip()}"
    if s.get("regles"):
        t += "\n\nRègles ajoutées par l'utilisateur, prioritaires sur la méthode :\n" + "\n".join("- " + r for r in s["regles"])
    return t


# ---------- apprendre d'une correction ----------
CORRECTION = re.compile(r"^\W*(non|plutot|plus |moins |trop |fais|refais|raccourcis|rallonge|developpe|simplifie|reformule|ajoute|enleve|retire|supprime|remplace|corrige|change|mets|evite|arrete|garde|il manque|manque|c'est trop|ce n'est pas|pas de |sans |je veux|je prefere|je voudrais|toujours|jamais)\b"
                        r"|\b(la prochaine fois|a chaque fois|desormais|dorenavant|toujours|jamais plus)\b")
AJOUT = re.compile(r"^\W*(ajoute|developpe|rallonge|il manque|manque|detaille)\b")
SEUL = re.compile(r"^\W*(continue|suite|suivant|stop|merci|ok|oui)\b", re.I)


def est_correction(message):
    m = outils.simple(message).replace("’", "'")
    return 6 < len(m) < 400 and not SEUL.search(m) and bool(CORRECTION.search(m)) and "?" not in m


REGLE = """L'utilisateur vient de corriger une réponse. Transforme sa demande en une règle courte pour les prochaines fois, valable pour n'importe quel sujet.
La règle commence par un verbe à l'impératif et tient en une phrase. N'ajoute rien qu'il n'a pas demandé.
Si la demande ne vaut que pour ce sujet précis, réponds seulement : RIEN

Demande : fais plus court, 5 lignes max par partie
Écris cinq lignes au plus par partie.
Demande : ajoute la date de création de TCP
RIEN
Demande : mets un tableau pour comparer
Utilise un tableau pour les comparaisons."""


def proposer(d, demander):
    message, regles = str(d.get("message") or "").strip(), d.get("regles") or []
    if not est_correction(message):
        yield {"regle": ""}
        return
    if d.get("fournisseur") != "ollama":
        yield {"regle": message[:240] if len(message) < 160 else ""}
        return
    r = (yield from demander(REGLE, "Demande : " + message, 80)).strip().split("\n")[0].strip(" -*\"«»")
    if not r or re.match(r"rien\b", r, re.I) or len(r) > 240:
        r = ""
    if r:
        a = set(documents.racines(r))
        if any(len(a & (b := set(documents.racines(x)))) >= .8 * max(1, len(a | b)) for x in regles):
            r = ""                                 # déjà connue
    yield {"regle": r}


# ---------- export ----------
W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"'


def _suite(t, liens, base=""):
    """Gras, italique, code et liens d'une ligne Markdown, en morceaux Word."""
    sortie = []
    for m in re.finditer(r"\*\*(.+?)\*\*|__(.+?)__|(?<![\w*])\*([^*\n]+?)\*(?![\w*])|`([^`\n]+)`|\[([^\]\n]+)\]\((https?://[^)\s]+)\)|\[\[([^\]|\n]+\|)?([^\]\n]+)\]\]|((?:[^*_`\[]|[*_`\[])+?)(?=\*\*|__|\*|`|\[|$)", t):
        gras, ital, code = m[1] or m[2], m[3], m[4]
        texte = gras or ital or code or m[5] or m[8] or m[9] or ""
        texte = "".join(c for c in texte if c in "\t" or ord(c) >= 32)
        style = base + ("<w:b/>" if gras else "") + ("<w:i/>" if ital else "") + ('<w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:shd w:val="clear" w:fill="F0F0F0"/>' if code else "")
        if m[5]:
            liens.append(m[6])
            sortie.append(f'<w:hyperlink r:id="lien{len(liens)}"><w:r><w:rPr><w:color w:val="1F5FBF"/><w:u w:val="single"/></w:rPr><w:t xml:space="preserve">{escape(texte)}</w:t></w:r></w:hyperlink>')
        elif texte:
            sortie.append(f'<w:r>{f"<w:rPr>{style}</w:rPr>" if style else ""}<w:t xml:space="preserve">{escape(texte)}</w:t></w:r>')
    return "".join(sortie)


def word(md, titre):
    corps, liens, l, i, numeros = [], [], md.replace("\r\n", "\n").split("\n"), 0, 0
    par = lambda x, prop="": corps.append(f"<w:p>{f'<w:pPr>{prop}</w:pPr>' if prop else ''}{x}</w:p>")
    par(_suite(titre, liens), '<w:pStyle w:val="Title"/>')
    numero = None
    while i < len(l):
        x = l[i]
        if x.lstrip().startswith("```"):
            i += 1
            while i < len(l) and not l[i].lstrip().startswith("```"):
                propre = "".join(c for c in l[i] if c == "\t" or ord(c) >= 32)
                par(f'<w:r><w:rPr><w:rFonts w:ascii="Consolas" w:hAnsi="Consolas"/><w:sz w:val="19"/></w:rPr><w:t xml:space="preserve">{escape(propre)}</w:t></w:r>', '<w:shd w:val="clear" w:fill="F3F3F3"/><w:spacing w:before="0" w:after="0"/>')
                i += 1
        elif h := re.match(r"(#{1,6})\s+(.+)", x):
            par(_suite(h[2].strip("# "), liens), f'<w:pStyle w:val="Heading{min(3, max(1, len(h[1]) - 1))}"/>')
            numero = None
        elif x.strip().startswith("|") and i + 1 < len(l) and re.fullmatch(r"\s*\|?[\s:|-]+\|?\s*", l[i + 1]) and "-" in l[i + 1]:
            lignes = []
            while i < len(l) and l[i].strip().startswith("|"):
                lignes.append([c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", l[i].strip().strip("|"))])
                i += 1
            lignes, n = [lignes[0], *lignes[2:]], len(lignes[0])
            larg = 9300 // n
            cel = lambda t, tete: f'<w:tc><w:tcPr><w:tcW w:w="{larg}" w:type="dxa"/>{"<w:shd w:val=\"clear\" w:fill=\"E8EEF0\"/>" if tete else ""}</w:tcPr><w:p>{_suite(t, liens, "<w:b/>" if tete else "")}</w:p></w:tc>'
            bords = "".join(f'<w:{b} w:val="single" w:sz="4" w:color="B8C2C6"/>' for b in ("top", "left", "bottom", "right", "insideH", "insideV"))
            corps.append(f'<w:tbl><w:tblPr><w:tblW w:w="{larg * n}" w:type="dxa"/><w:tblBorders>{bords}</w:tblBorders><w:tblCellMar><w:left w:w="100" w:type="dxa"/><w:right w:w="100" w:type="dxa"/></w:tblCellMar></w:tblPr><w:tblGrid>{f"<w:gridCol w:w=\"{larg}\"/>" * n}</w:tblGrid>'
                         + "".join("<w:tr>" + "".join(cel(t, j == 0) for t in (r + [""] * n)[:n]) + "</w:tr>" for j, r in enumerate(lignes)) + "</w:tbl><w:p/>")
            continue
        elif m := re.match(r"(\s*)(?:([-*+])|(\d+)[.)])\s+(.*)", x):
            niveau = min(2, len(m[1].replace("\t", "  ")) // 2)
            if m[3]:
                if niveau == 0 and (numero is None or m[3] == "1"):
                    numeros += 1
                    numero = numeros + 1
                ident = numero or 2
            else:
                ident = 1
            texte = re.sub(r"^\[( |x|X)\]\s", lambda c: "☑ " if c[1].strip() else "☐ ", m[4])
            par(_suite(texte, liens), f'<w:numPr><w:ilvl w:val="{niveau}"/><w:numId w:val="{ident}"/></w:numPr><w:spacing w:after="60"/>')
        elif re.fullmatch(r"\s*([-*_])(\s*\1){2,}\s*", x):
            par("", '<w:pBdr><w:bottom w:val="single" w:sz="6" w:color="C0C0C0"/></w:pBdr>')
        elif x.strip():
            cite = x.lstrip().startswith(">")
            par(_suite(re.sub(r"^\s*>\s?", "", x) if cite else x.strip(), liens), '<w:ind w:left="400"/>' if cite else "")
            if not x.startswith((" ", "\t")):
                numero = None
        i += 1
    style = lambda i, n, t, av, ap, coul="1F2A2E": f'<w:style w:type="paragraph" w:styleId="{i}"><w:name w:val="{n}"/><w:basedOn w:val="Normal"/><w:next w:val="Normal"/><w:qFormat/><w:pPr><w:keepNext/><w:spacing w:before="{av}" w:after="{ap}"/></w:pPr><w:rPr><w:b/><w:color w:val="{coul}"/><w:sz w:val="{t}"/></w:rPr></w:style>'
    styles = f'<w:styles {W}><w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:cs="Calibri"/><w:sz w:val="22"/><w:lang w:val="fr-FR"/></w:rPr></w:rPrDefault><w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="276" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults><w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/></w:style>' \
        + style("Title", "Title", 40, 0, 240) + style("Heading1", "heading 1", 30, 320, 100) + style("Heading2", "heading 2", 26, 240, 80) + style("Heading3", "heading 3", 23, 200, 60) + "</w:styles>"
    niv = lambda n, fmt, txt: f'<w:lvl w:ilvl="{n}"><w:start w:val="1"/><w:numFmt w:val="{fmt}"/><w:lvlText w:val="{txt}"/><w:lvlJc w:val="left"/><w:pPr><w:ind w:left="{500 * (n + 1)}" w:hanging="300"/></w:pPr></w:lvl>'
    puces = "".join(niv(n, "bullet", c) for n, c in enumerate("•–•"))
    chiffres = "".join(niv(n, f, f"%{n + 1}.") for n, f in enumerate(("decimal", "lowerLetter", "lowerRoman")))
    nums = f'<w:numbering {W}><w:abstractNum w:abstractNumId="0">{puces}</w:abstractNum><w:abstractNum w:abstractNumId="1">{chiffres}</w:abstractNum><w:num w:numId="1"><w:abstractNumId w:val="0"/></w:num>' \
        + "".join(f'<w:num w:numId="{n + 2}"><w:abstractNumId w:val="1"/><w:lvlOverride w:ilvl="0"><w:startOverride w:val="1"/></w:lvlOverride></w:num>' for n in range(numeros + 1)) + "</w:numbering>"
    doc = f'<w:document {W}><w:body>{"".join(corps)}<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1300" w:right="1300" w:bottom="1300" w:left="1300" w:header="700" w:footer="700" w:gutter="0"/></w:sectPr></w:body></w:document>'
    P, R = "http://schemas.openxmlformats.org/package/2006/", "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
    ct = "application/vnd.openxmlformats-officedocument.wordprocessingml."
    x = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    s = io.BytesIO()
    with zipfile.ZipFile(s, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", x + f'<Types xmlns="{P}content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/word/document.xml" ContentType="{ct}document.main+xml"/><Override PartName="/word/styles.xml" ContentType="{ct}styles+xml"/><Override PartName="/word/numbering.xml" ContentType="{ct}numbering+xml"/></Types>')
        z.writestr("_rels/.rels", x + f'<Relationships xmlns="{P}relationships"><Relationship Id="r1" Type="{R}officeDocument" Target="word/document.xml"/></Relationships>')
        z.writestr("word/_rels/document.xml.rels", x + f'<Relationships xmlns="{P}relationships"><Relationship Id="s1" Type="{R}styles" Target="styles.xml"/><Relationship Id="n1" Type="{R}numbering" Target="numbering.xml"/>'
                   + "".join(f'<Relationship Id="lien{n}" Type="{R}hyperlink" Target="{escape(u, {chr(34): "&quot;"})}" TargetMode="External"/>' for n, u in enumerate(liens, 1)) + "</Relationships>")
        z.writestr("word/document.xml", x + doc)
        z.writestr("word/styles.xml", x + styles)
        z.writestr("word/numbering.xml", x + nums)
    return s.getvalue()
