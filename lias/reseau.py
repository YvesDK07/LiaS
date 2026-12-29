"""Adresses IP exactes : adresse réseau, diffusion, hôtes, découpage, exercices corrigés et relecture.
Un petit modèle explique bien un masque, mais se trompe souvent dans le calcul : ici, c'est Python qui compte."""
import ipaddress, math, random, re

import outils
from outils import Refus

IP = r"(?:\d{1,3}\.){3}\d{1,3}"
CIDR = re.compile(rf"(?<![\d.])({IP})\s?/\s?(\d{{1,2}})(?![\d.]*\d)")
SUJET = re.compile(r"sous[- ]?r[ée]seau|adress\w* ip|\bcidr\b|\bvlsm\b|\bflsm\b|masque (de |r[ée]seau)|\bipv4\b|broadcast|adresse de diffusion", re.I)
SCHEMA = outils.schema("reseau", "Calcule exactement un sous-réseau IPv4 : masque, adresse réseau, diffusion, hôtes, découpage. À utiliser pour tout calcul d'adresse IP.",
                       adresse="Adresse avec son préfixe, comme 192.168.1.37/26", decouper="Nombre de sous-réseaux égaux voulus", hotes="Besoins en hôtes séparés par des virgules, pour un découpage VLSM")


def concerne(t):
    return bool(SUJET.search(t) or CIDR.search(t))


def lire(adresse):
    s = re.sub(r"\s+", " ", str(adresse)).strip().replace(" /", "/").replace("/ ", "/").replace(" ", "/")
    try:
        return ipaddress.IPv4Interface(s)
    except ValueError:
        raise Refus("Donne une adresse IPv4 avec son préfixe, comme 192.168.1.37/26.")


def hotes(prefixe):
    return 2 ** (32 - prefixe) - 2 if prefixe < 31 else 2 if prefixe == 31 else 1


def bornes(r):
    return (r[1], r[-2]) if r.prefixlen < 31 else (r[0], r[-1])


def milliers(n):
    return f"{n:,}".replace(",", " ")


def fiche(adresse):
    i = lire(adresse)
    r = i.network
    a, b = bornes(r)
    return [f"Adresse : {i.ip}/{r.prefixlen}", f"Masque : {r.netmask}", f"Adresse réseau : {r.network_address}", f"Adresse de diffusion : {r.broadcast_address}" if r.prefixlen < 31 else "Pas d'adresse de diffusion en /31 ou /32",
            f"Hôtes utilisables : {milliers(hotes(r.prefixlen))}, de {a} à {b}"]


def tableau(reseaux, noms=None):
    tete = "| " + ("Besoin | " if noms else "") + "Sous-réseau | Masque | Premier hôte | Dernier hôte | Diffusion | Hôtes |"
    lignes = [tete, "|" + "---|" * (7 if noms else 6)]
    for k, r in enumerate(reseaux):
        a, b = bornes(r)
        lignes.append("| " + (f"{noms[k]} hôtes | " if noms else "") + f"{r} | {r.netmask} | {a} | {b} | {r.broadcast_address} | {milliers(hotes(r.prefixlen))} |")
    return "\n".join(lignes)


def egaux(reseau, n):
    bits = math.ceil(math.log2(n)) if n > 1 else 0
    if not 1 <= n <= 256 or reseau.prefixlen + bits > 30:
        raise Refus("Ce bloc est trop petit pour autant de sous-réseaux.")
    return list(reseau.subnets(prefixlen_diff=bits))


def vlsm(reseau, besoins):
    """Le plus grand besoin d'abord, chaque bloc étant aligné sur sa taille."""
    besoins, suite, sortie = sorted(besoins, reverse=True), int(reseau.network_address), []
    for h in besoins:
        p = 32 - max(2, math.ceil(math.log2(h + 2)))
        r = ipaddress.IPv4Network((suite, p)) if p >= reseau.prefixlen and suite <= int(reseau.broadcast_address) else None
        if not r or not r.subnet_of(reseau):
            raise Refus("Le bloc est trop petit pour tous ces besoins.")
        sortie.append(r)
        suite = int(r.broadcast_address) + 1
    return besoins, sortie


def calculer(adresse, decouper="", besoins=""):
    r = lire(adresse).network
    texte = "\n".join(fiche(adresse))
    if str(besoins).strip():
        l = [int(x) for x in re.findall(r"\d+", str(besoins))][:16]
        if not l or min(l) < 1:
            raise Refus("Donne les besoins en hôtes, comme 50, 20, 10.")
        noms, blocs = vlsm(r, l)
        texte += "\n\nDécoupage VLSM :\n" + tableau(blocs, noms)
    elif str(decouper).strip():
        n = int(re.search(r"\d+", str(decouper) + " 0")[0])
        blocs = egaux(r, n)
        texte += f"\n\n{len(blocs)} sous-réseaux égaux :\n" + tableau(blocs[:32])
    return texte


def deviner(question):
    """Les adresses écrites dans la question, calculées d'avance pour l'IA."""
    faits = []
    for ip, p in list(dict.fromkeys(CIDR.findall(question)))[:3]:
        try:
            faits.append("\n".join(fiche(f"{ip}/{p}")))
        except Refus:
            continue
    return "\n\n".join(faits)


def modele():
    """Un exemple de découpage exact, à placer dans une fiche."""
    r = ipaddress.IPv4Network("192.168.10.0/24")
    return "Découper 192.168.10.0/24 en 4 sous-réseaux égaux : il faut 2 bits de plus (2² = 4), donc des /26, qui avancent de 64 en 64.\n\n" + tableau(egaux(r, 4))


def exercices(graine=None):
    """Quatre exercices et leurs corrigés. Renvoie (énoncés, réponses)."""
    h = random.Random(graine)
    p1, p2 = h.sample([25, 26, 27, 28, 29], 2)
    def machine(debut, p):                         # toujours une vraie machine, jamais l'adresse réseau ni la diffusion
        r = ipaddress.IPv4Interface(f"{debut}/{p}").network
        x = r[h.randint(2, r.num_addresses - 3)]
        while int(x) % 256 in (0, 255):
            x = r[h.randint(2, r.num_addresses - 3)]
        return f"{x}/{p}"
    a = machine(f"192.168.{h.randint(1, 250)}.{h.randint(0, 255)}", p1)
    b = machine(f"172.{h.randint(16, 31)}.{h.randint(1, 250)}.0", h.choice([20, 21, 22, 23]))
    besoin = h.choice([12, 25, 40, 50, 100, 200])
    pb = 32 - math.ceil(math.log2(besoin + 2))
    bloc, n = ipaddress.IPv4Network(f"10.{h.randint(0, 250)}.{h.randint(0, 250)}.0/24"), h.choice([4, 8])
    parts, veut = egaux(bloc, n), h.randint(2, 4)
    v = ipaddress.IPv4Network(f"192.168.{h.randint(1, 250)}.0/24")
    noms, blocs = vlsm(v, h.choice([[100, 50, 20], [60, 28, 12], [120, 30, 10], [50, 25, 10, 2]]))

    def corrige(x):
        r = lire(x).network
        d, f = bornes(r)
        return f"masque {r.netmask}, réseau {r.network_address}, diffusion {r.broadcast_address}, hôtes de {d} à {f}, soit {milliers(hotes(r.prefixlen))}."
    enonces = [f"Une machine a l'adresse {a}. Donne le masque, l'adresse réseau, l'adresse de diffusion, la plage d'hôtes et le nombre d'hôtes.",
               f"Même question pour {b}.",
               f"Quel est le plus petit sous-réseau qui accueille {besoin} machines ? Donne le préfixe et le masque.",
               f"Découpe {bloc} en {n} sous-réseaux égaux. Quel est le nouveau préfixe, et quelle est la plage d'hôtes du sous-réseau numéro {veut} ?",
               f"Découpe {v} en VLSM pour des réseaux de {', '.join(map(str, noms[:-1]))} et {noms[-1]} machines."]
    d, f = bornes(parts[veut - 1])
    reponses = [f"{a} : {corrige(a)}", f"{b} : {corrige(b)}",
                f"/{pb}, masque {ipaddress.IPv4Network((0, pb)).netmask} : 2^{32 - pb} − 2 = {milliers(hotes(pb))} hôtes. Un /{pb + 1} n'en donnerait que {milliers(hotes(pb + 1))}.",
                f"/{parts[0].prefixlen}, car 2^{parts[0].prefixlen - 24} = {n}. Le numéro {veut} est {parts[veut - 1]}, hôtes de {d} à {f}.",
                "Du plus grand au plus petit : " + " ; ".join(f"{k} machines, {x}" for k, x in zip(noms, blocs)) + "."]
    return enonces, reponses


def relire(texte):
    """Erreurs sûres seulement : une phrase avec une seule adresse/préfixe, et une valeur fausse annoncée juste après."""
    erreurs = []
    for phrase in re.split(r"\n|(?<=[a-zé)])\.\s|;", texte.replace("**", "").replace("`", "")):
        if phrase.lstrip().startswith("|") or re.search(r"d[ée]coup|vlsm|sous-r[ée]seaux|chacun|besoin|\b(pas|faux|erreur|au lieu)\b", phrase, re.I):
            continue
        blocs = set(CIDR.findall(phrase))
        if len(blocs) == 1:
            ip, p = blocs.pop()
            try:
                r = lire(f"{ip}/{p}").network
            except Refus:
                continue
            for mot, juste, nom in ((r"(?:broadcast|diffusion)", r.broadcast_address, "adresse de diffusion"), (r"adresse (?:de |du )?r[ée]seau", r.network_address, "adresse réseau"), (r"masque", r.netmask, "masque")):
                if r.prefixlen < 31 and (m := re.search(mot + rf"(?:[^\d\n/]{{0,18}})({IP})(?!\s?/|[\d.]*\d)", phrase, re.I)) and m[1] != str(juste):
                    erreurs.append(f"{nom} de {ip}/{p} : {juste}, pas {m[1]}")
        prefixes = {int(x) for x in re.findall(r"(?<![\w.])(?:" + IP + r")?\s?/(\d{1,2})(?!\d|/)", phrase) if 8 <= int(x) <= 30}
        if len(prefixes) == 1:
            p = prefixes.pop()
            m = re.findall(r"(?<![\d.,/])(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)\s+(?:h[ôo]tes|machines) (?:utilisables|disponibles|possibles|maximum)", phrase, re.I) + re.findall(r"(\d{1,3}(?:[ \u00a0\u202f]\d{3})+|\d+)\s+adresses utilisables", phrase, re.I)
            if len(m) == 1 and (n := int(re.sub(r"\D", "", m[0]))) != hotes(p):
                erreurs.append(f"un /{p} a {milliers(hotes(p))} hôtes utilisables, pas {m[0]}")
    return list(dict.fromkeys(erreurs))
