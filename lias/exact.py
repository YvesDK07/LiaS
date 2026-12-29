"""Outils exacts : calcul, calendrier, tableaux. Et relecture des calculs écrits par l'IA.
Une IA devine des mots, elle ne compte pas : tout ce qui se calcule passe par ici."""
import ast, csv, datetime, math, operator, re, statistics
from decimal import Decimal, DivisionByZero, InvalidOperation, getcontext

import outils, reseau
from outils import Refus, simple

getcontext().prec = 40
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]


# ---------- calcul ----------
def nombre(v):
    """Écriture française, sans zéros inutiles."""
    if isinstance(v, str):
        return v
    v = Decimal(repr(v)) if isinstance(v, float) else Decimal(v)
    if not v.is_finite():
        raise Refus("Résultat impossible.")
    if v and (abs(v) >= Decimal(10) ** 30 or abs(v) < Decimal(10) ** -12):
        return f"{v:.10E}".replace(".", ",")
    v = v.quantize(Decimal(1)) if v == v.to_integral_value() else round(v, 10).normalize()
    e, _, d = f"{abs(v):f}".partition(".")
    e = re.sub(r"(?<=\d)(?=(\d{3})+$)", " ", e)
    return ("-" if v < 0 else "") + e + ("," + d if d else "")


def entier(x):
    if x != x.to_integral_value():
        raise Refus("Il faut un nombre entier.")
    return int(x)


def puissance(a, b):
    if abs(b) > 1000 or (a and abs(b) * Decimal(max(1, abs(a.adjusted()) + 1)) > 3000):
        raise Refus("Puissance trop grande.")
    return a ** b


def factorielle(n):
    if not 0 <= n <= 200:
        raise Refus("Factorielle possible de 0 à 200.")
    return Decimal(math.factorial(entier(n)))


def par_float(f):
    return lambda *a: Decimal(repr(f(*map(float, a))))


FONCTIONS = {"racine": Decimal.sqrt, "sqrt": Decimal.sqrt, "abs": abs, "min": min, "max": max, "somme": lambda *a: sum(a, Decimal(0)), "sum": lambda *a: sum(a, Decimal(0)),
             "moyenne": lambda *a: sum(a, Decimal(0)) / len(a), "mediane": lambda *a: Decimal(statistics.median(a)), "arrondi": lambda x, n=Decimal(0): round(x, entier(n)),
             "round": lambda x, n=Decimal(0): round(x, entier(n)), "log": par_float(math.log10), "log10": par_float(math.log10), "log2": par_float(math.log2), "ln": par_float(math.log),
             "exp": par_float(math.exp), "sin": par_float(math.sin), "cos": par_float(math.cos), "tan": par_float(math.tan), "factorielle": factorielle,
             "pgcd": lambda a, b: Decimal(math.gcd(entier(a), entier(b))), "hex": lambda x: hex(entier(x)), "bin": lambda x: bin(entier(x))}
OPERATIONS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod, ast.Pow: puissance}


def evaluer(n):
    if isinstance(n, ast.Expression):
        return evaluer(n.body)
    if isinstance(n, ast.Constant) and type(n.value) in (int, float):
        return Decimal(repr(n.value))
    if isinstance(n, ast.BinOp) and type(n.op) in OPERATIONS:
        return OPERATIONS[type(n.op)](evaluer(n.left), evaluer(n.right))
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.USub, ast.UAdd)):
        return -evaluer(n.operand) if isinstance(n.op, ast.USub) else evaluer(n.operand)
    if isinstance(n, ast.Name) and n.id in ("pi", "e"):
        return Decimal(repr(getattr(math, n.id)))
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FONCTIONS and not n.keywords:
        return FONCTIONS[n.func.id](*map(evaluer, n.args))
    raise Refus("Calcul non reconnu. Utilise des nombres, + - * / ** et des fonctions comme racine, somme ou moyenne.")


def calculer(expression):
    s = simple(str(expression)).strip().rstrip("= ")
    if not s or len(s) > 4000:
        raise Refus("Donne un calcul.")
    s = re.sub(r"(?<=\d)[\s\u00a0\u202f](?=\d{3}(?!\d))", "", s)
    s = re.sub(r"€|\$|\beuros?\b", "", s)
    for a, b in (("×", "*"), ("÷", "/"), ("−", "-"), ("–", "-"), ("^", "**"), ("√", "racine")):
        s = s.replace(a, b)
    s = re.sub(r"(?<=\d),(?=\d)", ".", s).replace(";", ",")
    if re.search(r"[+-]\s*\d+(\.\d+)?\s*%(?!\s*[\d(a-z])", s):
        raise Refus("Pour ajouter ou retirer un pourcentage, multiplie : 100 * 1,2 pour +20 %, 100 * 0,8 pour -20 %.")
    s = re.sub(r"%(?!\s*[\d(a-z])", "*0.01", s)       # « 20 % » ; « 7 % 3 » reste un modulo
    try:
        return nombre(evaluer(ast.parse(s.strip(), mode="eval")))
    except (DivisionByZero, ZeroDivisionError):
        raise Refus("Division par zéro.")
    except (SyntaxError, InvalidOperation, ValueError, TypeError, OverflowError, RecursionError, MemoryError):
        raise Refus("Calcul illisible. Écris par exemple : (12,5 + 30) * 2, ou somme(3; 4; 5).")


# ---------- calendrier ----------
def lire_date(s):
    s = simple(str(s)).strip()
    jour = datetime.date.today()
    if s in ("", "aujourd'hui", "aujourd’hui", "maintenant"):
        return jour
    if s in ("demain", "hier"):
        return jour + datetime.timedelta(1 if s == "demain" else -1)
    s = re.sub(r"^(" + "|".join(JOURS) + r")\s+", "", s)
    try:
        if m := re.fullmatch(r"(\d{4})-(\d\d?)-(\d\d?)(?:[t ].*)?", s):
            return datetime.date(*map(int, m.groups()))
        if m := re.fullmatch(r"(\d\d?)[/.-](\d\d?)[/.-](\d{4}|\d\d)", s):
            a = int(m[3])
            return datetime.date(a + 2000 if a < 100 else a, int(m[2]), int(m[1]))
        if (m := re.fullmatch(r"(\d\d?)(?:er)?\s+([a-z]+)(?:\s+(\d{4}))?", s)) and m[2] in (noms := [simple(x) for x in MOIS]):
            return datetime.date(int(m[3] or jour.year), noms.index(m[2]) + 1, int(m[1]))
    except ValueError:
        raise Refus("Cette date n'existe pas.")
    raise Refus("Date illisible. Écris-la comme 19/12/2026.")


def dire_date(d):
    return f"{JOURS[d.weekday()]} {'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]} {d.year}"


def calendrier(date, ajouter="", jusqua=""):
    d = lire_date(date)
    lignes = [dire_date(d) + f" (semaine {d.isocalendar()[1]})"]
    if ajouter:
        m = re.fullmatch(r"([+-]?)\s*(\d{1,5})\s*(jour|semaine|mois|an)\w*", simple(str(ajouter)).replace("annee", "an").strip())
        if not m:
            raise Refus("Écris la durée comme : 30 jours, 2 semaines, 3 mois ou -1 an.")
        n = int(m[2]) * (-1 if m[1] == "-" else 1)
        try:
            if m[3] in ("jour", "semaine"):
                r = d + datetime.timedelta(n * (7 if m[3] == "semaine" else 1))
            else:
                t = d.year * 12 + d.month - 1 + n * (12 if m[3] == "an" else 1)
                a, mo = divmod(t, 12)
                fin = (datetime.date(a + mo // 11, (mo + 1) % 12 + 1, 1) - datetime.timedelta(1)).day
                r = datetime.date(a, mo + 1, min(d.day, fin))
        except (ValueError, OverflowError):
            raise Refus("Date hors du calendrier.")
        lignes.append(f"Après ajout de {ajouter} : {dire_date(r)}")
    if jusqua:
        f = lire_date(jusqua)
        n = (f - d).days
        ouvres = sum((min(d, f) + datetime.timedelta(i)).weekday() < 5 for i in range(1, min(abs(n), 40000) + 1))
        lignes.append(f"Jusqu'au {dire_date(f)} : {n} jours, soit {abs(n) // 7} semaines et {abs(n) % 7} jours, dont {ouvres} du lundi au vendredi")
    return "\n".join(lignes)


# ---------- tableaux ----------
def valeur(s):
    """« 1 234,50 € » -> Decimal, sinon None."""
    t = re.sub(r"[\s\u00a0\u202f€$%]|eur\b", "", str(s).lower())
    neg = t.startswith("(") and t.endswith(")")
    t = t.strip("()")
    if re.fullmatch(r"[+-]?\d{1,3}(,\d{3})+\.\d+", t):
        t = t.replace(",", "")
    elif "," in t:
        t = t.replace(".", "").replace(",", ".")
    if not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", t):
        return None
    return -Decimal(t) if neg else Decimal(t)


def lire_tableau(texte, feuille=""):
    if "[feuille " in texte[:4000]:
        parts = re.split(r"^\[feuille (.+)\]$", texte, flags=re.M)[1:]
        feuilles = {parts[i]: parts[i + 1] for i in range(0, len(parts) - 1, 2)}
        nom = next((n for n in feuilles if feuille and simple(feuille) in simple(n)), None) or next((n for n in feuilles if feuilles[n].strip()), None)
        if not nom:
            raise Refus("Ce classeur est vide.")
        texte = feuilles[nom]
    texte = texte.strip("\n\ufeff")
    tete = texte.split("\n", 1)[0]
    lignes = [r for r in csv.reader(texte.splitlines(), delimiter=max(";\t,|", key=tete.count)) if any(c.strip() for c in r)]
    if len(lignes) < 2:
        raise Refus("Ce document ne contient pas de tableau.")
    entete = [c.strip() or f"colonne {i + 1}" for i, c in enumerate(lignes[0])]
    return entete, [[*r, *[""] * (len(entete) - len(r))][:len(entete)] for r in lignes[1:]]


def colonne_de(entete, nom):
    n = simple(str(nom)).strip()
    noms = [simple(c) for c in entete]
    i = next((i for i, c in enumerate(noms) if c == n), None)
    i = i if i is not None else next((i for i, c in enumerate(noms) if n and (n in c or c in n)), None)
    if i is None:
        raise Refus(f"Colonne « {nom} » introuvable. Colonnes : {', '.join(entete)}")
    return i


def garde(entete, filtre):
    tests = []
    for bout in re.split(r"\s+et\s+", str(filtre).strip()) if filtre else []:
        m = re.fullmatch(r"(.+?)\s*(>=|<=|!=|=|>|<|\bcontient\b)\s*(.*)", bout, re.I)
        if not m:
            raise Refus("Écris le filtre comme : Ville = Paris et Montant > 100, ou Libellé contient uber.")
        tests.append((colonne_de(entete, m[1]), m[2].lower(), m[3].strip(" '\"«»")))

    def compare(cell, op, ref):
        if op == "contient":
            return simple(ref) in simple(cell)
        a, b = valeur(cell), valeur(ref)
        if a is None or b is None:
            try:
                a, b = lire_date(cell or "?"), lire_date(ref or "?")
            except Refus:
                a, b = simple(cell).strip(), simple(ref).strip()
        return {"=": a == b, "!=": a != b, ">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}[op]
    return lambda r: all(compare(r[i], op, ref) for i, op, ref in tests)


def tableau(texte, operation, colonne="", filtre="", grouper="", feuille=""):
    entete, lignes = lire_tableau(texte, feuille)
    ok = garde(entete, filtre)
    choix = [r for r in lignes if ok(r)]
    op = simple(str(operation)).strip()
    base = f"{len(choix)} lignes sur {len(lignes)}" + (f", filtre : {filtre}" if filtre else "")
    if op in ("colonnes", "apercu"):
        return f"Colonnes : {', '.join(entete)}\n{len(lignes)} lignes\n" + "\n".join(" ; ".join(r) for r in lignes[:5])
    if op == "liste":
        cols = [colonne_de(entete, c) for c in str(colonne).split(",")] if colonne else range(len(entete))
        return base + "\n" + "\n".join(" ; ".join(r[i] for i in cols) for r in choix[:60]) + ("\n[Liste coupée à 60 lignes]" if len(choix) > 60 else "")
    calculs = {"somme": lambda v: sum(v, Decimal(0)), "moyenne": lambda v: sum(v, Decimal(0)) / len(v), "min": min, "max": max, "mediane": lambda v: Decimal(statistics.median(v))}
    if op not in calculs and op != "compte":
        raise Refus("Opérations possibles : somme, moyenne, min, max, mediane, compte, liste, colonnes.")
    if op != "compte" and not colonne:
        raise Refus(f"Donne la colonne à calculer. Colonnes : {', '.join(entete)}")
    i = colonne_de(entete, colonne) if op != "compte" else None

    def resultat(rs):
        if op == "compte":
            return str(len(rs)), 0
        v = [valeur(r[i]) for r in rs]
        bons = [x for x in v if x is not None]
        return (nombre(calculs[op](bons)) if bons else "aucun nombre"), sum(x is None and bool(r[i].strip()) for x, r in zip(v, rs))
    if grouper:
        g, groupes = colonne_de(entete, grouper), {}
        for r in choix:
            groupes.setdefault(r[g].strip() or "(vide)", []).append(r)
        lus = [(k, *resultat(rs)) for k, rs in groupes.items()]
        illisibles = sum(x[2] for x in lus)
        corps = "\n".join(f"{k} : {v}" for k, v, _ in lus[:80])
    else:
        corps, illisibles = resultat(choix)
        corps = f"{op} de {entete[i]} : {corps}" if i is not None else f"compte : {corps}"
    return f"{corps}\n({base}" + (f" ; {illisibles} cellules non numériques ignorées" if illisibles else "") + ")"


OUTILS = [outils.schema("calculer", "Fait un calcul exact. À utiliser pour toute addition, tout total, pourcentage ou conversion.", expression="Le calcul, par exemple : somme(231; 99; 1651) ou 1200 * 20 %"),
          outils.schema("calendrier", "Donne le jour de la semaine, ajoute une durée ou compte les jours entre deux dates.", date="Date, comme 19/12/2026 ou aujourd'hui",
                        ajouter="Durée à ajouter, comme 30 jours ou -2 mois", jusqua="Seconde date, pour compter les jours")]
TABLEAU = outils.schema("tableau", "Calcule sur un tableau CSV ou Excel en lisant toutes ses lignes.", document="Nom du fichier", operation="somme, moyenne, min, max, mediane, compte, liste ou colonnes",
                        colonne="Colonne à calculer", filtre="Condition, comme : Ville = Paris et Montant > 100", grouper="Colonne de regroupement", feuille="Feuille du classeur")
NOMS = {"calculer", "calendrier", "tableau", "reseau"}


def preparer(nom, a, tableaux):
    if nom == "reseau":
        return f"Sous-réseau : {a['adresse']}", reseau.calculer(a["adresse"], a.get("decouper") or "", a.get("hotes") or "")
    if nom == "calculer":
        r = calculer(a["expression"])
        return f"Calcul : {a['expression']} = {r}", r
    if nom == "calendrier":
        return f"Calendrier : {a['date']}", calendrier(a["date"], a.get("ajouter") or "", a.get("jusqua") or "")
    n = simple(str(a["document"])).strip()
    doc = next((k for k in tableaux if simple(k) == n), None) or next((k for k in tableaux if n and (n in simple(k) or simple(k) in n)), None) or (next(iter(tableaux)) if len(tableaux) == 1 else None)
    if not doc:
        raise Refus("Tableaux disponibles : " + (", ".join(tableaux) or "aucun"))
    return f"Tableau lu : {doc}, {a['operation']}", tableau(tableaux[doc], a["operation"], *(a.get(k) or "" for k in ("colonne", "filtre", "grouper", "feuille")))


# ---------- relecture : refait les calculs et vérifie les jours écrits dans la réponse ----------
NB = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d+)?|\d+(?:[.,]\d+)*"
UNITE = r"(?:[ \u00a0\u202f]?(?:€|\$|euros?|Go|Mo|kg|km|h|points?|jours?|heures?))?"
CALCUL = re.compile(rf"(?<![\w.,)^*/+=−-])(?<![*/+=−-] )((?:{NB}){UNITE}(?:(?:\s[+\-−–/x]\s|\s?[+×*÷]\s?)(?:{NB}){UNITE})+)\s*=\s*([-−]?(?:{NB}))(?![\w%^]|[.,]\d|\s?[%*/×+(\[]|\s[-−–x]\s|\s*(?:mod|modulo)\b)")
JOUR = re.compile(r"\b(" + "|".join(JOURS) + r")\s+(\d{1,2})(?:er)?\s+(" + "|".join(MOIS) + r")\s+(\d{4})\b", re.I)


def lire_nb(s, milliers):
    s = re.sub(r"[ \u00a0\u202f]", "", s).replace("−", "-")
    if milliers and re.fullmatch(r"-?\d{1,3}([.,]\d{3})+", s):
        return Decimal(re.sub(r"[.,]", "", s))
    if s.count(",") + s.count(".") > 1:
        s = re.sub(r"[.,](?=.*[.,])", "", s)
    return Decimal(s.replace(",", "."))


def relire(texte):
    """Liste des erreurs sûres. En cas de doute, ne dit rien."""
    t = re.sub(r"```.*?(```|$)|`[^`\n]*`", " ", texte, flags=re.S).replace("**", "")
    erreurs = []
    for m in CALCUL.finditer(t):
        jetons = re.findall(rf"{NB}|[+\-−–/x×*÷]", re.sub(r"€|\$|euros?|Go|Mo|kg|km|points?|jours?|heures?|\bh\b", "", m[1]))
        if all(j in "01" for j in jetons[::2]):       # binaire ou logique
            continue
        justes = []
        for milliers in (False, True):
            try:
                e = " ".join(str(lire_nb(j, milliers)) if j[0].isdigit() else {"−": "-", "–": "-", "x": "*", "×": "*", "÷": "/"}.get(j, j) for j in jetons)
                r, dit = evaluer(ast.parse(e, mode="eval")), lire_nb(m[2], milliers)
            except (ArithmeticError, SyntaxError, Refus):
                continue
            dec = max(0, -dit.as_tuple().exponent)
            justes.append((abs(r - dit) <= (Decimal(1) if dec == 0 and r != r.to_integral_value() else Decimal("0.51") * Decimal(10) ** -dec if dec else Decimal(0)), r))
        if justes and not any(j[0] for j in justes):
            erreurs.append(f"{' '.join(m[1].split())} = {nombre(round(justes[0][1], 2))}, pas {m[2].strip()}")
    for m in JOUR.finditer(t):
        try:
            d = datetime.date(int(m[4]), [x.lower() for x in MOIS].index(m[3].lower()) + 1, int(m[2]))
        except ValueError:
            erreurs.append(f"le {m[2]} {m[3]} {m[4]} n'existe pas")
            continue
        if JOURS[d.weekday()] != m[1].lower():
            erreurs.append(f"le {m[2]} {m[3]} {m[4]} est un {JOURS[d.weekday()]}, pas un {m[1].lower()}")
    return list(dict.fromkeys(erreurs + reseau.relire(t)))[:5]
