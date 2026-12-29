"""Moteurs de recherche web pour l'IA locale. Seule la requête quitte le PC, jamais la conversation."""
import concurrent.futures, json, re, time, urllib.error, urllib.request

import outils

NOMS = {"exa": "Exa", "tavily": "Tavily", "perplexity": "Perplexity"}
ORDRE = ("exa", "perplexity", "tavily")            # du plus précis au moins précis dans les tests publics


def demande(moteur, requete, cle, depuis=None, domaines=None):
    hotes = list(dict.fromkeys(d.split("/")[0] for d in domaines or []))
    if moteur == "exa":
        return "https://api.exa.ai/search", {"query": requete, "type": "auto", "numResults": 8, "contents": {"highlights": True}, **({"startPublishedDate": time.strftime("%Y-%m-%dT00:00:00.000Z", time.gmtime(depuis))} if depuis else {}), **({"includeDomains": list(domaines)} if domaines else {})}, {"x-api-key": cle}
    if moteur == "perplexity":
        return "https://api.perplexity.ai/search", {"query": requete, "max_results": 8, **({"search_domain_filter": hotes} if hotes else {})}, {"Authorization": "Bearer " + cle}
    return "https://api.tavily.com/search", {"query": requete, "max_results": 6, **({"time_range": "week" if time.time() - depuis < 8 * 86400 else "month"} if depuis else {}), **({"include_domains": hotes} if hotes else {})}, {"Authorization": "Bearer " + cle}


def un_moteur(moteur, requete, cle, ouvrir, depuis=None, domaines=None):
    url, corps, tete = demande(moteur, requete, cle, depuis, domaines)
    nom = NOMS[moteur]
    try:
        with ouvrir(urllib.request.Request(url, json.dumps(corps).encode(), {"Content-Type": "application/json", "User-Agent": "LiaS", **tete}), timeout=20) as r:
            bruts = json.load(r).get("results") or []
    except urllib.error.HTTPError as e:
        raise outils.Refus(f"{nom} refuse la clé." if e.code in (401, 403) else f"Quota de recherche {nom} atteint." if e.code in (402, 429, 432, 433) else f"{nom} a répondu {e.code}.")
    except (OSError, ValueError, AttributeError):
        raise outils.Refus("Recherche web impossible. Vérifie la connexion.")
    sortie = []
    for x in bruts:
        if isinstance(x, dict) and re.match(r"https?://", str(x.get("url", ""))):
            extrait = " […] ".join(h for h in x.get("highlights") or [] if isinstance(h, str)) or x.get("content") or x.get("snippet") or x.get("text") or ""
            date = str(x.get("publishedDate") or x.get("published_date") or x.get("date") or "")[:10]
            sortie.append({"url": x["url"], "title": str(x.get("title") or x["url"])[:200], "content": (f"(publié le {date}) " if re.match(r"\d{4}-\d\d-\d\d", date) else "") + str(extrait)[:3000]})
    return sortie


def chercher(requete, cles, ouvrir, depuis=None, domaines=None):
    """Interroge les deux meilleurs moteurs connectés et mélange leurs classements. Une panne de l'un ne gêne pas l'autre."""
    choisis = [m for m in ORDRE if cles.get(m)][:2]
    if not choisis:
        raise outils.Refus("Aucun moteur de recherche connecté.")
    notes, fiches, erreurs, par = {}, {}, [], {}
    with concurrent.futures.ThreadPoolExecutor(len(choisis)) as pool:
        taches = [pool.submit(un_moteur, m, requete, cles[m], ouvrir, **({"depuis": depuis} if depuis else {}), **({"domaines": domaines} if domaines else {})) for m in choisis]
        for m, poids, t in zip(choisis, (1.0, .85), taches):
            try:
                l = t.result()
            except outils.Refus as e:
                erreurs.append(str(e))
                continue
            for rang, x in enumerate(l):
                k = re.sub(r"^https?://(www\.)?|[#?]utm_.*$|/$", "", x["url"])
                notes[k] = notes.get(k, 0) + poids / (10 + rang)
                par.setdefault(k, []).append(NOMS[m])
                if k not in fiches or len(x["content"]) > len(fiches[k]["content"]):
                    fiches[k] = x
    if not fiches and erreurs:
        raise outils.Refus(erreurs[0])
    return [{**fiches[k], "par": par[k]} for k in sorted(notes, key=notes.get, reverse=True)][:8]
