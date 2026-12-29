"""Plugins au format MCP : programmes lancés sur le PC ou services en ligne qui donnent de nouveaux outils à l'IA.
Un plugin est du code écrit par d'autres. Il est donc éteint tant qu'il n'est pas approuvé, chaque outil demande l'accord,
et un outil qui change de description se referme tout seul."""
import atexit, base64, hashlib, json, os, queue, re, shutil, subprocess, threading, time, urllib.error, urllib.parse, urllib.request

import documents, pilote
from outils import Refus, simple

NEUVE, ANCIENNE = "2026-07-28", "2025-11-25"       # version sans connexion, puis dernière version avec poignée de main
MODES = ("ferme", "demander", "libre")
PLACE_LOCALE, PLACE_ENLIGNE, MAXI_LOCAL, MAXI_ENLIGNE = 1800, 9000, 8, 24
CATALOGUE = [
    {"id": "roblox", "nom": "Roblox Studio", "auteur": "Roblox, officiel", "commande": ["cmd.exe", "/c", "%LOCALAPPDATA%\\Roblox\\mcp.bat"], "url": "", "local": True, "mots": "roblox, luau",
     "quoi": "Lit et modifie le jeu ouvert dans Studio : scripts, objets, console, test de jeu.",
     "avant": "Dans Roblox Studio, ouvre l'Assistant, clique sur … puis sur la gestion des serveurs MCP, et active Studio comme serveur MCP. Laisse Studio ouvert."},
    {"id": "mslearn", "nom": "Microsoft Learn", "auteur": "Microsoft, officiel", "commande": [], "url": "https://learn.microsoft.com/api/mcp", "local": False, "mots": "microsoft, azure, windows server, powershell, entra",
     "quoi": "Cherche dans la documentation officielle : Azure, Windows, PowerShell, sécurité.", "avant": "Gratuit et sans compte. Tes questions partent chez Microsoft."},
    {"id": "aws", "nom": "AWS Knowledge", "auteur": "Amazon Web Services, officiel", "commande": [], "url": "https://knowledge-mcp.global.api.aws", "local": False, "mots": "aws, amazon web services",
     "quoi": "Cherche dans la documentation officielle d'AWS.", "avant": "Gratuit et sans compte. Tes questions partent chez Amazon."},
]
ACTIFS, VERROU = {}, threading.RLock()


# ---------- parler à un plugin ----------
def meta(version):
    return {"io.modelcontextprotocol/protocolVersion": version, "io.modelcontextprotocol/clientInfo": {"name": "LiaS", "version": "1"}, "io.modelcontextprotocol/clientCapabilities": {}}


def moderne(erreur):
    """Une erreur que seuls les serveurs de la nouvelle version renvoient."""
    return isinstance(erreur, dict) and erreur.get("code") in (-32020, -32021, -32022)


def choisir_version(dispo):
    bonnes = [v for v in dispo or [] if isinstance(v, str) and v >= NEUVE]
    if not bonnes:
        raise Refus("Ce plugin parle une version du format MCP que LiaS ne connaît pas encore.")
    return NEUVE if NEUVE in bonnes else max(bonnes)


class Erreur(Refus):
    def __init__(self, e):
        self.brute = e if isinstance(e, dict) else {}
        super().__init__("Le plugin répond : " + str(self.brute.get("message") or e)[:300])


class Lien:
    """Ce qui est commun aux deux transports : version, liste et appel des outils."""

    def demander(self, methode, params=None, delai=60, schema=None):
        params = dict(params or {})
        if self.version >= NEUVE:
            params["_meta"] = meta(self.version)
        return self.envoyer(methode, params, delai, schema)

    def outils(self):
        liste, suite = [], None
        for _ in range(6):
            r = self.demander("tools/list", {"cursor": suite} if suite else {})
            liste += [o for o in r.get("tools") or [] if isinstance(o, dict) and isinstance(o.get("name"), str)]
            suite = r.get("nextCursor")
            if not suite:
                break
        return liste[:150]

    def appeler(self, nom, arguments, schema, delai=180):
        r = self.demander("tools/call", {"name": nom, "arguments": arguments}, delai, schema)
        if r.get("resultType") == "input_required":
            demande = next((str((x.get("params") or {}).get("message", "")) for x in (r.get("inputRequests") or {}).values() if isinstance(x, dict)), "")
            raise Refus("Ce plugin attend une réponse que LiaS ne sait pas encore lui donner" + (f" : {demande[:200]}" if demande else "") + ".")
        texte = lire_resultat(r)
        if r.get("isError"):
            raise Refus(texte[:1500] or "Le plugin a échoué.")
        return texte


class Programme(Lien):
    """Transport stdio : un programme du PC, un message JSON par ligne."""

    def __init__(self, commande, env, dossier):
        exe = shutil.which(commande[0])
        if not exe:
            raise Refus(f"Programme introuvable : {commande[0]}. " + ("Installe Node.js, puis relance LiaS." if re.match(r"(npx|node|npm)\b", commande[0]) else "Installe uv, puis relance LiaS." if re.match(r"uvx?\b", commande[0]) else "Vérifie qu'il est installé."))
        dossier.mkdir(parents=True, exist_ok=True)
        self.reponses, self.numero, self.verrou, self.traces, self.version = {}, 0, threading.Lock(), [], NEUVE
        try:
            self.p = subprocess.Popen([exe] + commande[1:], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=dossier, env={**propre(), **env},
                                      creationflags=pilote.SANS_FENETRE, start_new_session=os.name != "nt")
        except OSError as e:
            raise Refus(f"Ce plugin ne démarre pas : {e.strerror or e}")
        threading.Thread(target=self.lire, daemon=True).start()
        threading.Thread(target=self.lire_traces, daemon=True).start()
        try:
            self.accorder()
        except BaseException:
            self.fermer()
            raise

    def vivant(self):
        return self.p.poll() is None

    def lire(self):
        for ligne in self.p.stdout:
            try:
                m = json.loads(ligne.decode("utf-8", "replace"))
            except ValueError:
                continue
            for x in m if isinstance(m, list) else [m]:
                if not isinstance(x, dict):
                    continue
                if "method" in x:
                    if "id" in x:                  # ancienne version : le serveur peut poser une question, LiaS n'offre rien
                        self.ecrire({"jsonrpc": "2.0", "id": x["id"], **({"result": {}} if x["method"] == "ping" else {"error": {"code": -32601, "message": "Not supported"}})})
                elif x.get("id") in self.reponses:
                    self.reponses[x["id"]].put(x)
        for q in list(self.reponses.values()):
            q.put(None)

    def lire_traces(self):
        for ligne in self.p.stderr:
            self.traces = (self.traces + [ligne.decode("utf-8", "replace").strip()[:300]])[-8:]

    def ecrire(self, m):
        try:
            with self.verrou:
                self.p.stdin.write(json.dumps(m, ensure_ascii=False).encode() + b"\n")
                self.p.stdin.flush()
        except (OSError, ValueError):
            raise Refus(self.panne())

    def panne(self):
        time.sleep(.1)
        dit = next((t for t in reversed(self.traces) if t), "")
        return "Le plugin s'est arrêté." + (f" Son dernier message : {dit}" if dit else "")

    def poster(self, methode, params):
        with self.verrou:
            self.numero += 1
            n = self.numero
        self.reponses[n] = queue.Queue()
        self.ecrire({"jsonrpc": "2.0", "id": n, "method": methode, "params": params})
        return n

    def attendre(self, n, delai):
        try:
            r = self.reponses[n].get(timeout=delai)
        except queue.Empty:
            if self.version >= NEUVE or n > 2:
                self.ecrire({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": n, "reason": "timeout"}})
            raise TimeoutError
        finally:
            self.reponses.pop(n, None)
        if r is None:
            raise Refus(self.panne())
        if r.get("error"):
            raise Erreur(r["error"])
        return r.get("result") if isinstance(r.get("result"), dict) else {}

    def envoyer(self, methode, params, delai, schema=None):
        if not self.vivant():
            raise Refus(self.panne())
        try:
            return self.attendre(self.poster(methode, params), delai)
        except TimeoutError:
            raise Refus("Le plugin n'a pas répondu à temps.")

    def accorder(self):
        """Essaie la nouvelle version, puis l'ancienne. Le premier lancement peut télécharger le plugin : on laisse du temps."""
        n = self.poster("server/discover", {"_meta": meta(NEUVE)})
        fin = time.monotonic() + 8
        while time.monotonic() < fin and self.vivant() and self.reponses[n].empty():
            time.sleep(.05)
        if not self.reponses[n].empty() or not self.vivant():
            try:
                self.version = choisir_version(self.attendre(n, 1).get("supportedVersions"))
                return
            except Erreur as e:
                if moderne(e.brute):
                    self.version = choisir_version((e.brute.get("data") or {}).get("supported"))
                    return
        k = self.poster("initialize", {"protocolVersion": ANCIENNE, "capabilities": {}, "clientInfo": {"name": "LiaS", "version": "1"}})
        fin = time.monotonic() + 120
        while time.monotonic() < fin:
            if n in self.reponses and not self.reponses[n].empty():        # un serveur neuf, mais lent à démarrer
                try:
                    self.version = choisir_version(self.attendre(n, 1).get("supportedVersions"))
                    self.reponses.pop(k, None)
                    return
                except Erreur:
                    pass
            if not self.reponses[k].empty() or not self.vivant():
                r = self.attendre(k, 1)
                self.version = str(r.get("protocolVersion") or ANCIENNE)
                if self.version >= NEUVE:
                    self.version = ANCIENNE
                self.ecrire({"jsonrpc": "2.0", "method": "notifications/initialized"})
                return
            time.sleep(.05)
        raise Refus("Le plugin ne répond pas. Vérifie sa commande.")

    def fermer(self):
        try:
            self.p.stdin.close()
            self.p.wait(2)
        except (OSError, ValueError, subprocess.TimeoutExpired):
            pass
        pilote.tuer(self.p)


class SansRedirection(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a):                # une redirection emporterait la demande, et la clé, ailleurs
        return None


class Service(Lien):
    """Transport HTTP : chaque demande est un envoi, la réponse arrive en JSON ou en flux."""

    def __init__(self, url, cle):
        self.url, self.cle, self.session, self.version, self.numero = verifier_url(url), cle, "", NEUVE, 0
        self.ouvreur = urllib.request.build_opener(SansRedirection)
        self.accorder()

    def vivant(self):
        return True

    def poster(self, methode, params, delai, schema=None, notification=False):
        self.numero += 1
        corps = {"jsonrpc": "2.0", "method": methode, "params": params, **({} if notification else {"id": self.numero})}
        entetes = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream", "User-Agent": "LiaS"}
        if methode != "initialize":
            entetes["MCP-Protocol-Version"] = self.version
        if self.version >= NEUVE:
            entetes["Mcp-Method"] = methode
            if methode == "tools/call":
                entetes["Mcp-Name"] = entete(params["name"])
                for nom, v in miroirs(schema or {}, params.get("arguments") or {}):
                    entetes["Mcp-Param-" + nom] = entete(v)
        if self.session:
            entetes["Mcp-Session-Id"] = self.session
        if self.cle:
            entetes["Authorization"] = "Bearer " + self.cle
        r = self.ouvreur.open(urllib.request.Request(self.url, json.dumps(corps).encode(), entetes), timeout=delai)
        with r:
            self.session = r.headers.get("Mcp-Session-Id") or self.session if self.version < NEUVE else ""
            if notification:
                return {}
            if "event-stream" in (r.headers.get("Content-Type") or ""):
                donnees, fin = [], time.monotonic() + delai
                for ligne in r:
                    ligne = ligne.decode("utf-8", "replace").rstrip("\r\n")
                    if ligne.startswith("data:"):
                        donnees.append(ligne[5:].lstrip())
                    elif not ligne and donnees:
                        m, donnees = lire_json("\n".join(donnees)), []
                        if m.get("id") == self.numero and "method" not in m:
                            return self.resultat(m)
                    if time.monotonic() > fin:
                        break
                raise Refus("Le plugin n'a pas fini sa réponse.")
            return self.resultat(lire_json(r.read(8_000_000).decode("utf-8", "replace")))

    def resultat(self, m):
        if m.get("error"):
            raise Erreur(m["error"])
        return m.get("result") if isinstance(m.get("result"), dict) else {}

    def envoyer(self, methode, params, delai, schema=None):
        try:
            return self.poster(methode, params, delai, schema)
        except urllib.error.HTTPError as e:
            if e.code == 404 and self.session:     # ancienne version : la session a expiré
                self.session = ""
                self.saluer()
                return self.poster(methode, params, delai, schema)
            raise self.refus(e)
        except (urllib.error.URLError, OSError):
            raise Refus("Ce service ne répond pas. Vérifie ta connexion et son adresse.")

    def refus(self, e):
        if e.code in (401, 403):
            return Refus("Ce service demande une clé, ou refuse celle que tu as donnée." if not self.cle else "Ce service refuse ta clé.")
        if e.code in (301, 302, 307, 308):
            return Refus("Ce service a changé d'adresse. Mets la nouvelle dans le plugin.")
        if e.code == 429:
            return Refus("Trop de demandes pour ce service. Attends un peu.")
        erreur = lire_json(e.read(20000).decode("utf-8", "replace")).get("error")
        return Erreur(erreur) if erreur else Refus(f"Ce service répond par une erreur {e.code}.")

    def saluer(self):
        self.version = ANCIENNE
        r = self.poster("initialize", {"protocolVersion": ANCIENNE, "capabilities": {}, "clientInfo": {"name": "LiaS", "version": "1"}}, 30)
        self.version = min(str(r.get("protocolVersion") or ANCIENNE), ANCIENNE)
        self.poster("notifications/initialized", {}, 30, notification=True)

    def accorder(self):
        try:
            try:
                self.version = choisir_version(self.poster("server/discover", {"_meta": meta(NEUVE)}, 30).get("supportedVersions"))
                return
            except Erreur as e:
                if moderne(e.brute):
                    self.version = choisir_version((e.brute.get("data") or {}).get("supported"))
                    return
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 429, 301, 302, 307, 308) or e.code >= 500:
                    raise self.refus(e)
                erreur = lire_json(e.read(20000).decode("utf-8", "replace")).get("error")
                if moderne(erreur):
                    self.version = choisir_version((erreur.get("data") or {}).get("supported"))
                    return
            try:
                self.saluer()
            except urllib.error.HTTPError as e:
                raise self.refus(e)
        except (urllib.error.URLError, OSError):
            raise Refus("Ce service ne répond pas. Vérifie ta connexion et son adresse.")

    def fermer(self):
        pass


def lire_json(t):
    try:
        m = json.loads(t)
        return m if isinstance(m, dict) else {}
    except ValueError:
        return {}


def entete(v):
    v = str(v).lower() if isinstance(v, bool) else str(v)
    simple_ = re.fullmatch(r"[\x21-\x7e](?:[\x20-\x7e\t]*[\x21-\x7e])?", v) and not (v.startswith("=?base64?") and v.endswith("?="))
    return v if simple_ else "=?base64?" + base64.b64encode(v.encode()).decode() + "?="


def miroirs(schema, valeurs):
    """Paramètres que le service veut aussi voir dans les en-têtes (x-mcp-header)."""
    for k, s in (schema.get("properties") or {}).items():
        if not isinstance(s, dict) or not isinstance(valeurs, dict) or valeurs.get(k) is None:
            continue
        if "x-mcp-header" in s:
            yield s["x-mcp-header"], valeurs[k]
        elif s.get("properties"):
            yield from miroirs(s, valeurs[k])


def entetes_valides(schema):
    """Un outil dont les en-têtes sont mal décrits est écarté, comme le demande le format."""
    vus = []

    def voir(s, atteint):
        if isinstance(s, list):
            return all(voir(x, False) for x in s)
        if not isinstance(s, dict):
            return True
        if "x-mcp-header" in s:
            n = s["x-mcp-header"]
            if not atteint or not isinstance(n, str) or not re.fullmatch(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+", n) or s.get("type") not in ("string", "integer", "boolean") or n.lower() in vus:
                return False
            vus.append(n.lower())
        for k, v in s.items():
            if k == "properties" and isinstance(v, dict):
                if not all(voir(x, atteint) for x in v.values()):
                    return False
            elif isinstance(v, (dict, list)) and not voir(v, False):
                return False
        return True
    return voir(schema, True)


def lire_resultat(r):
    morceaux = []
    for c in r.get("content") or []:
        if not isinstance(c, dict):
            continue
        g = c.get("type")
        if g == "text":
            morceaux.append(str(c.get("text", "")))
        elif g in ("image", "audio"):
            morceaux.append("[Une image a été renvoyée, LiaS ne la transmet pas encore.]" if g == "image" else "[Un son a été renvoyé, LiaS ne le transmet pas.]")
        elif g == "resource_link":
            morceaux.append(f"Lien : {c.get('name', '')} {c.get('uri', '')}")
        elif g == "resource" and isinstance(c.get("resource"), dict):
            morceaux.append(str(c["resource"].get("text") or f"[Fichier : {c['resource'].get('uri', '')}]"))
    if not morceaux and r.get("structuredContent") is not None:
        morceaux.append(json.dumps(r["structuredContent"], ensure_ascii=False))
    texte = "\n".join(morceaux).strip()
    if isinstance(r.get("structuredContent"), dict) and "http" not in texte:       # les adresses ne sont que dans la version structurée
        riche = json.dumps(r["structuredContent"], ensure_ascii=False)
        texte = riche if pages(riche, 1000) else texte
    return texte


# ---------- ce qui est enregistré ----------
SECRET = re.compile(r"key|token|secret|passw|credential|cle\b", re.I)


def propre():
    """Le plugin ne reçoit ni les clés de LiaS ni les secrets présents dans Windows."""
    return {k: v for k, v in pilote.environnement().items() if not SECRET.search(k)}


def etendre(t):
    return re.sub(r"%([A-Za-z_()0-9]+)%", lambda m: os.environ.get(m[1]) or os.environ.get(m[1].upper()) or m[0], t)


def verifier_url(url):
    u = urllib.parse.urlsplit(str(url).strip())
    if u.scheme == "https" and u.hostname and not u.username or u.scheme == "http" and u.hostname in ("127.0.0.1", "localhost", "::1"):
        return u.geturl()
    raise Refus("Donne une adresse qui commence par https://, ou une adresse de ton PC.")


def couper(ligne):
    """Coupe une commande en gardant les chemins entre guillemets et les barres de Windows."""
    return [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', str(ligne))]


def empreinte(x):
    return hashlib.sha256(json.dumps(x, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def signature(p):
    """Ce que l'utilisateur approuve : la commande ou l'adresse exacte. Le moindre changement redemande l'accord."""
    return empreinte([p.get("commande") or [], p.get("url") or "", sorted(p.get("env") or {})])


def lire_ajout(d):
    """Accepte une fiche du catalogue, une commande, une adresse, ou la configuration JSON donnée par un éditeur."""
    if d.get("catalogue"):
        x = next((c for c in CATALOGUE if c["id"] == d["catalogue"]), None)
        if not x:
            raise Refus("Ce plugin n'est pas dans la liste.")
        return [{k: x[k] for k in ("id", "nom", "commande", "url", "local", "mots")}]
    brut = str(d.get("texte") or "").strip()
    if not brut:
        raise Refus("Colle une adresse, une commande ou une configuration.")
    if brut.startswith("{"):
        try:
            j = json.loads(brut)
        except ValueError:
            raise Refus("Cette configuration est mal écrite. Copie-la en entier, avec les accolades.")
        j = j.get("mcpServers") or j.get("servers") or j
        if "command" in j or "url" in j:
            j = {str(d.get("nom") or "Plugin"): j}
        sortie = []
        for nom, x in j.items():
            if isinstance(x, dict) and (x.get("command") or x.get("url") or x.get("httpUrl")):
                cle = next((str(v)[7:].strip() for k, v in (x.get("headers") or {}).items() if k.lower() == "authorization" and str(v).lower().startswith("bearer ")), "")
                c = [str(x["command"])] + [str(a) for a in x.get("args") or []] if x.get("command") else []
                sortie.append({"nom": nom.replace("_", " ")[:40], "commande": c, "url": "" if c else str(x.get("url") or x.get("httpUrl")), "env": {str(k): str(v) for k, v in (x.get("env") or {}).items()}, "cle": cle})
        if not sortie:
            raise Refus("Je n'ai trouvé aucun plugin dans cette configuration.")
        return sortie[:10]
    if re.match(r"https?://", brut):
        return [{"nom": str(d.get("nom") or urllib.parse.urlsplit(brut).hostname or "Plugin")[:40], "commande": [], "url": brut}]
    c = couper(brut)
    return [{"nom": str(d.get("nom") or re.sub(r"@latest$|\.\w+$", "", c[-1].replace("\\", "/").split("/")[-1]) or "Plugin")[:40], "commande": c, "url": ""}]


def ajouter(liste, d, chiffrer):
    for x in lire_ajout(d):
        if x.get("url"):
            verifier_url(x["url"])
        base = x.get("id") or re.sub(r"[^a-z0-9]+", "", simple(x["nom"]))[:16] or "plugin"
        if d.get("catalogue") and any(p["id"] == base for p in liste):
            raise Refus("Ce plugin est déjà là.")
        ident, n = base, 2
        while any(p["id"] == ident for p in liste):
            ident, n = f"{base}{n}", n + 1
        liste.append({"id": ident, "nom": x["nom"], "commande": x.get("commande") or [], "url": x.get("url") or "", "local": bool(x.get("local")), "mots": x.get("mots") or x["nom"].lower(),
                      "env": {k: chiffrer(v) for k, v in (x.get("env") or {}).items()}, "cle": chiffrer(x["cle"]) if x.get("cle") else "", "accord": "", "outils": {}})
    return liste


def montrable(p):
    """Ce que la page a le droit de voir : jamais une clé."""
    return {**{k: p.get(k) for k in ("id", "nom", "commande", "url", "local", "mots")}, "secrets": sorted(p.get("env") or {}), "cle": bool(p.get("cle")), "avant": next((c["avant"] for c in CATALOGUE if c["id"] == p["id"]), ""), "actif": actif(p), "erreur": p.get("erreur", ""),
            "signature": signature(p), "outils": [{"nom": n, **{k: o.get(k) for k in ("titre", "quoi", "mode", "jetons", "lecture", "change")}} for n, o in (p.get("outils") or {}).items()]}


def actif(p):
    return bool(p.get("accord")) and p["accord"] == signature(p)


# ---------- outils ----------
AGIT = re.compile(r"(^|[_\-. ])(create|write|delete|remove|update|edit|insert|upload|send|run|exec\w*|execute|set|save|start|stop|open|close|move|rename|post|put|patch|generate|install|publish|submit|click|type|input|navigat\w*)([_\-. ]|$)|(?<=[a-z])(Create|Write|Delete|Update|Edit|Insert|Send|Run|Execute|Save)", 0)


def alleger(s, fond=0):
    """Garde du schéma ce dont l'IA a besoin. Le reste remplit sa mémoire pour rien."""
    if isinstance(s, list):
        return [alleger(x, fond) for x in s[:40]]
    if not isinstance(s, dict):
        return s
    sortie = {}
    for k, v in s.items():
        if k == "properties" and isinstance(v, dict):
            sortie[k] = {n: alleger(x, fond + 1) for n, x in v.items()}
        elif k == "description":
            sortie[k] = re.sub(r"\s+", " ", str(v))[:160]
        elif k in ("type", "required", "enum", "items", "anyOf", "oneOf", "allOf", "default", "$ref", "$defs", "definitions", "additionalProperties", "minimum", "maximum"):
            sortie[k] = alleger(v, fond + 1) if isinstance(v, (dict, list)) else v
    return sortie


def fiche(ident, o):
    """Description courte donnée à l'IA."""
    s = o.get("inputSchema") if isinstance(o.get("inputSchema"), dict) else {}
    s = alleger(s)
    s.setdefault("type", "object")
    s.setdefault("properties", {})
    return {"name": re.sub(r"[^A-Za-z0-9_-]", "_", f"{ident}__{o['name']}")[:64], "description": re.sub(r"\s+", " ", str(o.get("description") or o.get("title") or o["name"]))[:320], "parameters": s}


def poids(f):
    return len(json.dumps(f, ensure_ascii=False)) // 3


def ranger_outils(p, liste):
    """Compare la liste reçue à celle déjà vue. Un nouvel outil demande l'accord ; un outil modifié se referme."""
    avant, apres = p.get("outils") or {}, {}
    for o in liste:
        s = o.get("inputSchema") if isinstance(o.get("inputSchema"), dict) else {}
        if p.get("url") and not entetes_valides(s):
            continue
        e = empreinte([o["name"], o.get("description"), s, o.get("annotations")])
        vieux = avant.get(o["name"])
        lecture = bool((o.get("annotations") or {}).get("readOnlyHint") is True and not AGIT.search(o["name"]))
        change = bool(vieux and vieux["empreinte"] != e) or bool(vieux and vieux.get("change") and vieux["mode"] == "ferme")
        mode = "ferme" if vieux and vieux["empreinte"] != e else vieux["mode"] if vieux else "demander"
        apres[o["name"]] = {"titre": str(o.get("title") or (o.get("annotations") or {}).get("title") or "")[:80], "quoi": re.sub(r"\s+", " ", str(o.get("description") or ""))[:300], "empreinte": e,
                            "mode": "demander" if mode == "libre" and not lecture else mode, "lecture": lecture, "jetons": poids(fiche(p["id"], o)), "change": change, "schema": s, "brut": {k: o.get(k) for k in ("name", "title", "description", "inputSchema")}}
    p["outils"] = apres


def demarrer(p, dossier, dechiffrer):
    """Lance un plugin approuvé, ou rend celui qui tourne déjà."""
    if not actif(p):
        raise Refus(f"{p['nom']} n'est pas approuvé.")
    with VERROU:
        lien = ACTIFS.get(p["id"])
        if lien and lien[0] == signature(p) and lien[1].vivant():
            return lien[1]
        arreter(p["id"])
        lien = Service(p["url"], dechiffrer(p["cle"]) if p.get("cle") else "") if p.get("url") else Programme([etendre(c) for c in p["commande"]], {k: dechiffrer(v) for k, v in (p.get("env") or {}).items()}, dossier / p["id"])
        ACTIFS[p["id"]] = (signature(p), lien)
        return lien


def arreter(ident=None):
    with VERROU:
        for k in [ident] if ident else list(ACTIFS):
            if x := ACTIFS.pop(k, None):
                x[1].fermer()


atexit.register(arreter)


def concerne(p, message):
    """Le plugin est appelé par son nom ou par un de ses mots."""
    t = " " + re.sub(r"[^\w]+", " ", simple(message)) + " "
    return any(" " + re.sub(r"[^\w]+", " ", simple(m)).strip() + " " in t for m in [p["nom"]] + str(p.get("mots") or "").split(",") if len(m.strip()) > 2)


ANGLAIS = {"lire": "read", "lis": "read", "script": "script code", "ecris": "edit write multi_edit", "modifie": "edit multi_edit", "corrige": "edit read script", "cree": "create edit insert generate", "ajoute": "insert edit create", "cherche": "search grep", "trouve": "search grep",
           "erreur": "console output error", "console": "console output", "teste": "play start test", "lance": "start play execute", "image": "image screen capture", "capture": "screen capture", "objet": "instance tree asset", "liste": "list tree", "ouvre": "open", "sauvegarde": "save",
           "documentation": "docs documentation search read", "doc": "docs documentation search read", "explique": "docs documentation search read", "exemple": "code sample", "region": "region availability", "jeu": "game tree studio", "animation": "animation", "modele": "model mesh"}


def choisir(plugins, message, local, sens=None):
    """Seulement les outils utiles : une IA qui en voit trente se perd et n'a plus de place pour travailler."""
    mots = set(documents.racines(message))
    for m in re.findall(r"\w+", simple(message)):
        mots |= set(documents.racines(next((v for k, v in ANGLAIS.items() if m == k or len(k) > 4 and m.startswith(k[:5])), "")))
    tous = []
    for p in plugins:
        for nom, o in (p.get("outils") or {}).items():
            if o["mode"] == "ferme":
                continue
            f = fiche(p["id"], o["brut"])
            n, q = set(documents.racines(re.sub(r"[_\-.]|(?<=[a-z])(?=[A-Z])", " ", nom))), set(documents.racines(o["quoi"]))
            tous.append([3 * len(mots & n) + len(mots & q) + (.4 if o["lecture"] else 0), p, nom, o, f])
    if sens and len(tous) > (MAXI_LOCAL if local else MAXI_ENLIGNE):
        for x, s in zip(tous, sens([f"{x[2]} : {x[3]['quoi'][:200]}" for x in tous], message) or []):
            x[0] += 6 * s
    tous.sort(key=lambda x: -x[0])
    pris, place = [], 0
    for x in tous:
        if len(pris) < (MAXI_LOCAL if local else MAXI_ENLIGNE) and place + poids(x[4]) <= (PLACE_LOCALE if local else PLACE_ENLIGNE):
            pris.append(x)
            place += poids(x[4])
    return {x[4]["name"]: {"plugin": x[1], "nom": x[2], "outil": x[3], "fiche": x[4]} for x in pris}, len(tous), place


def montrer(arguments):
    """Les paramètres, en clair, tels qu'ils partiront."""
    lignes = []
    for k, v in arguments.items():
        v = v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, indent=1)
        lignes.append(f"{k} :\n{v}" if "\n" in v else f"{k} : {v}")
    return "\n".join(lignes) or "Aucun paramètre."


def accord(x, arguments, prive):
    """Quand faut-il demander ? Toujours, sauf lecture que l'utilisateur a ouverte. Et toujours si du privé pourrait sortir du PC."""
    p, o = x["plugin"], x["outil"]
    dehors = prive and not p.get("local")
    if o["mode"] == "libre" and o["lecture"] and not dehors:
        return None
    note = "\n\nCette conversation contient des données de ton PC. Ce plugin peut les envoyer sur Internet : vérifie que rien de privé n'apparaît." if dehors else ""
    return f"{p['nom']} : {x['nom']} ?", (o["quoi"][:200] + "\n\n" if o["quoi"] else "") + montrer(arguments) + note, "Autoriser"


# ---------- plugin de documentation : LiaS mène la première recherche ----------
REQUETE = re.compile(r"^(q|query|question|search|search_?(phrase|query|term|text)s?|keywords?|text)$", re.I)
DOCUMENTATION = re.compile(r"\b(docs?|documentation|knowledge|wiki\w*|articles?|papers?|encyclop\w+)\b", re.I)
CHERCHE = re.compile(r"search|query|find|lookup", re.I)
ORDRE = """Écris une seule requête de recherche courte, en anglais, pour trouver la réponse dans cette documentation : {nom}.
Garde les noms propres et les termes techniques. N'écris ni le nom de la documentation, ni guillemets, ni commentaire, ni donnée personnelle."""


def amorce(branches, message):
    """Un petit modèle oublie souvent d'appeler l'outil. S'il existe un outil de recherche simple, LiaS l'appelle lui-même. Renvoie (nom, paramètre)."""
    code = re.search(r"\b(code|exemple de (code|script)|script|commande)\b", message, re.I)
    for nom, x in sorted(branches.items(), key=lambda b: bool(re.search(r"code|sample", b[1]["nom"], re.I)) != bool(code)):
        if x["plugin"].get("local") or not DOCUMENTATION.search(x["nom"].replace("_", " ") + " " + x["outil"]["quoi"]):
            continue
        s = x["outil"]["schema"]
        champs = [k for k, v in (s.get("properties") or {}).items() if REQUETE.match(k) and isinstance(v, dict) and v.get("type", "string") == "string"]
        if champs and CHERCHE.search(x["nom"]) and not AGIT.search(x["nom"]) and set(s.get("required") or []) <= {champs[0]}:
            return nom, champs[0]
    return None


def lire_brut(texte):
    """Toutes les formes vues chez les plugins : JSON, JSON dans du JSON, plusieurs JSON à la suite."""
    lecteur, sortie, k = json.JSONDecoder(strict=False), [], 0
    while k < len(texte):
        m = re.compile(r"[\[{\"]").search(texte, k)
        if not m:
            break
        try:
            x, k = lecteur.raw_decode(texte, m.start())
        except (ValueError, RecursionError):
            k = m.start() + 1
            if len(sortie) == 0 and k > 4000:       # du texte ordinaire : inutile d'insister
                break
            continue
        if isinstance(x, str):
            x = lire_brut(x) if x.lstrip()[:1] in "[{" and x.strip() else None
        if x:
            sortie.append(x)
    return sortie


def en_texte(texte):
    """Résultat écrit en texte : chaque partie qui donne une adresse devient une page."""
    blocs, fiches = re.split(r"\n(?=#{1,3} |\**(?:title|titre)\**\s*:|-{3,}\s*\n)", "\n" + texte, flags=re.I), []
    for b in blocs:
        b = b.strip(" -\n")
        u = re.search(r"https?://[^\s<>\"')\]]+", b)
        etiquette = re.search(r"^\W*(?:url|source|link|lien|contentUrl)\W*\s*(https?://\S+)", b, re.I | re.M)
        if b and (etiquette or u and len(blocs) > 1 and not fiches or u and re.match(r"#|\**tit", b, re.I) and len(b) > 80):
            url = (etiquette[1] if etiquette else u[0]).strip("\"'<>().,")
            titre = re.sub(r"^\W*(?:title|titre)?\W*", "", b.splitlines()[0], flags=re.I).strip("* ")
            fiches.append({"titre": titre[:120] or url, "url": url, "texte": b})
        elif b and fiches:
            fiches[-1]["texte"] += "\n" + b
    return fiches


def pages(texte, budget, maxi=8):
    """Retrouve dans une réponse les fiches qui ont une adresse et un texte, pour les citer comme des pages web."""
    trouvees = []

    def voir(x, fond=0):
        if fond > 8:
            return
        if isinstance(x, list):
            for y in x:
                voir(y, fond + 1)
        elif isinstance(x, dict):
            url = next((v for k, v in x.items() if isinstance(v, str) and re.match(r"https?://", v) and re.search(r"url|link|uri", k, re.I)), "")
            corps = max((v for k, v in x.items() if isinstance(v, str) and v != url and re.search(r"content|text|context|excerpt|description|snippet|body|summary", k, re.I) and not re.match(r"https?://", v)), key=len, default="")
            if url and corps:
                trouvees.append({"titre": re.sub(r"\s+", " ", str(x.get("title") or x.get("name") or url))[:120], "url": url, "texte": corps})
            else:
                for y in x.values():
                    if isinstance(y, str) and y.lstrip()[:1] in ("[", "{"):
                        y = lire_brut(y)
                    voir(y, fond + 1)
    voir(lire_brut(texte))
    par_page = {}                                  # plusieurs passages d'une même page ne font qu'une source
    for x in trouvees or en_texte(texte):
        y = par_page.setdefault(x["url"].split("#")[0], {**x, "texte": ""})
        if x["texte"] not in y["texte"]:
            y["texte"] += ("\n\n" if y["texte"] else "") + x["texte"]
    fiches = list(par_page.values())[:maxi]
    for x in fiches:
        x["texte"] = x["texte"][:max(600, budget // max(1, len(fiches)))]
    return fiches
