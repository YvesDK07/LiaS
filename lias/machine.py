"""Ce que le PC peut faire tourner : carte graphique, mémoire, modèles Ollama, et contrôles de sécurité."""
import ctypes, functools, json, os, re, shutil, socket, subprocess, time

SANS_FENETRE = 0x08000000 if os.name == "nt" else 0
appeler = ouvrir_web = None                # branchés par lias.py
MODIFIES = re.compile(r"abliterat|uncensor|heretic|dolphin|lexi|nsfw|unfiltered|jailbr|josie|hermes|wizard-vicuna|roleplay|-rp\b", re.I)
LABOS = {"qwen", "google", "mistralai", "meta-llama", "microsoft", "openai", "ibm-granite", "deepseek-ai", "library"}
_gpu = [0, None]


def carte():
    """Carte NVIDIA : nom, mémoire totale et utilisée en Mio. None si aucune."""
    if time.monotonic() - _gpu[0] < 8 and _gpu[0]:
        return _gpu[1]
    exe = shutil.which("nvidia-smi") or os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "nvidia-smi.exe")
    res = None
    try:
        r = subprocess.run([exe, "--query-gpu=name,memory.total,memory.used", "--format=csv,noheader,nounits"], capture_output=True, text=True, timeout=5, creationflags=SANS_FENETRE)
        nom, total, pris = [x.strip() for x in r.stdout.strip().splitlines()[0].split(",")]
        res = {"nom": nom, "total": int(total), "utilise": int(pris)}
    except (OSError, ValueError, IndexError, subprocess.SubprocessError):
        pass
    _gpu[:] = [time.monotonic(), res]
    return res


def ram():
    """Mémoire vive en Mio : (totale, libre)."""
    try:
        if os.name == "nt":
            class Etat(ctypes.Structure):
                _fields_ = [("taille", ctypes.c_ulong), ("charge", ctypes.c_ulong)] + [(n, ctypes.c_ulonglong) for n in ("total", "libre", "a", "b", "c", "d", "e")]
            e = Etat(taille=ctypes.sizeof(Etat))
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(e))
            return e.total >> 20, e.libre >> 20
        with open("/proc/meminfo") as f:
            v = {l.split(":")[0]: int(l.split()[1]) >> 10 for l in f}
        return v["MemTotal"], v["MemAvailable"]
    except (OSError, ValueError, KeyError, AttributeError):
        return 0, 0


@functools.lru_cache(64)
def _infos(modele):
    with appeler("ollama", "/api/show", {"model": modele}, delai=5) as r:
        d = json.load(r)
    contexte = next((v for k, v in (d.get("model_info") or {}).items() if k.endswith(".context_length")), 0)
    det = d.get("details") or {}
    return {"capacites": d.get("capabilities"), "contexte": int(contexte or 0), "compression": det.get("quantization_level", ""), "taille": det.get("parameter_size", "")}


def infos(modele):
    try:
        return _infos(modele)
    except Exception:
        return {"capacites": None, "contexte": 0, "compression": "", "taille": ""}


def sait(modele, quoi):
    """None quand Ollama ne le dit pas."""
    c = infos(modele)["capacites"]
    return None if c is None else quoi in c


def origine(modele):
    n = modele.lower().removeprefix("hf.co/").removeprefix("huggingface.co/")
    if MODIFIES.search(n):
        return "modifie"
    return "communaute" if "/" in n and n.split("/")[0] not in LABOS else "officiel"


def compresse(niveau):
    m = re.match(r"I?Q(\d)", niveau or "", re.I)
    return bool(m) and int(m[1]) < 4


def plafond(modele=None, config=None):
    """Mémoire de travail maximale raisonnable, en jetons, selon la carte et ce qui a déjà débordé."""
    c = carte()
    vram = c["total"] if c else 0
    p = 65536 if vram > 13000 else 32768 if vram > 9000 else 16384 if vram > 5000 else 8192
    appris = ((config or {}).get("plafonds") or {}).get(modele, p)
    return min(p, appris, infos(modele)["contexte"] or p) if modele else p


def charges():
    try:
        with appeler("ollama", "/api/ps", delai=3) as r:
            return {m["name"]: {"contexte": m.get("context_length") or 0, "taille": m.get("size") or 0, "carte": m.get("size_vram") or 0} for m in json.load(r).get("models", [])}
    except Exception:
        return {}


def jetons(texte):
    return len(texte) // 3 + 4             # prudent pour du français


def choisir_contexte(besoin, maxi, deja):
    """Le plus petit palier suffisant. Un modèle déjà chargé plus grand est gardé : le recharger prend du temps."""
    p = next((x for x in (4096, 8192, 16384, 32768, 65536, 131072) if x >= besoin), 131072)
    return min(maxi, max(p, deja if deja <= maxi else 0))


REFLECHIR = re.compile(r"```|\b(code|script|fonction(?!n)|programme|bug|debug|erreur|exception|algorithme|complexite|regex|sql|python|java|vhdl|preuve|prouve|demontre|demonstration|theoreme|equation|integrale|derivee|"
                       r"matrice|probabilite|resous|resoudre|probleme|exercice|enigme|logique|optimise|etape par etape|chiffre(ment|r)|rsa|sous-reseau|masque|graphe|planifie|compare)\w*", re.I)


def faut_reflechir(question):
    import outils
    q = outils.simple(question[-3000:])
    return bool(REFLECHIR.search(q)) and len(q) > 25


# ---------- diagnostic ----------
def expose():
    """Vrai si Ollama répond aussi sur l'adresse du réseau, pas seulement à ce PC."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("192.0.2.1", 9))    # n'envoie rien : sert à connaître l'adresse du PC
            ip = s.getsockname()[0]
        if ip.startswith("127."):
            return False
        with socket.create_connection((ip, 11434), 0.7):
            return True
    except OSError:
        return False


def go(mio):
    return f"{mio / 1024:.1f}".replace(".", ",").removesuffix(",0") + " Go"


def conseil(vram):
    if vram > 9000:
        return "qwen3.5:9b"
    return "qwen3.5:4b" if vram > 5000 else "ministral-3:3b"


def diagnostic(config):
    c, (tot, libre), points = carte(), ram(), []
    ajoute = lambda etat, titre, detail: points.append({"etat": etat, "titre": titre, "detail": detail})
    liste, version = [], ""
    try:
        with appeler("ollama", "/api/version", delai=3) as r:
            version = json.load(r).get("version", "")
        with appeler("ollama", "/api/tags", delai=4) as r:
            brut = [m for m in json.load(r).get("models", []) if not m.get("remote_host") and not re.search(r"embed|bge-|minilm", m["name"], re.I)]
    except Exception:
        brut = []
        ajoute("alerte", "Ollama est éteint", "Allume-le depuis l'accueil pour contrôler tes modèles.")
    actifs = charges() if version else {}
    if version:
        ouvert = expose()
        if ouvert:
            ajoute("danger", "Ollama est ouvert au réseau", "D'autres appareils peuvent utiliser ton IA. Dans les réglages d'Ollama, coupe l'accès réseau, ou retire la variable OLLAMA_HOST de Windows.")
        else:
            ajoute("ok", "Ollama est fermé au réseau", "Seul ce PC peut lui parler.")
    confiance = config.get("confiance") or []
    for m in brut:
        n, i, a = m["name"], infos(m["name"]), actifs.get(m["name"])
        o = origine(n)
        poids = (m.get("size") or 0) >> 20
        liste.append({"id": n, "nom": n.removesuffix(":latest"), "poids": go(poids), "taille": i["taille"], "compression": i["compression"], "origine": o, "confiance": n in confiance,
                      "trop_compresse": compresse(i["compression"]), "trop_gros": bool(c) and poids > c["total"] * .92, "carte": round(100 * a["carte"] / a["taille"]) if a and a["taille"] else None,
                      "contexte": a["contexte"] if a else 0, "vitesse": (config.get("vitesses") or {}).get(n), "plafond": plafond(n, config), "outils": bool(i["capacites"]) and "tools" in i["capacites"]})
    if brut and not c:
        ajoute("alerte", "Aucune carte NVIDIA détectée", "L'IA tournera surtout sur le processeur, donc plus lentement.")
    gros = [m["nom"] for m in liste if m["trop_gros"]]
    if gros:
        ajoute("alerte", "Modèle trop gros pour ta carte", f"{', '.join(gros)} déborde sur la RAM et sera lent.")
    serres = [m["nom"] for m in liste if m["trop_compresse"]]
    if serres:
        ajoute("alerte", "Modèle trop compressé", f"{', '.join(serres)} perd en qualité. Préfère une version Q4 ou plus.")
    autres = [m["nom"] for m in liste if m["origine"] != "officiel"]
    if autres:
        ajoute("alerte", "Modèle de la communauté", f"{', '.join(autres)} : il peut discuter, mais pas toucher à tes fichiers ni ouvrir de pages, sauf si tu lui fais confiance.")
    return {"carte": c, "ram": {"total": tot, "libre": libre}, "version": version, "conseil": conseil(c["total"] if c else 0), "plafond": plafond(), "modeles": liste, "points": points}


def nouvelle_version(actuelle):
    import urllib.request
    try:
        with ouvrir_web(urllib.request.Request("https://api.github.com/repos/ollama/ollama/releases/latest", headers={"User-Agent": "LiaS"}), timeout=8) as r:
            derniere = str(json.load(r)["tag_name"]).lstrip("v")
    except Exception:
        return {"erreur": "Impossible de vérifier. Regarde ta connexion Internet."}
    num = lambda v: [int(x) for x in re.findall(r"\d+", v.split("-")[0])]
    return {"derniere": derniere, "a_jour": num(actuelle) >= num(derniere)}
