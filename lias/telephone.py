"""Accès depuis ton téléphone. Une porte à part, qui n'écoute que sur ce PC : Tailscale fait la liaison privée et chiffrée.
Chaque téléphone est relié une fois avec un code, a sa propre clé, et peut être retiré à tout moment."""
import hashlib, hmac, json, os, re, secrets, shutil, subprocess, threading, time
from pathlib import Path

from outils import Refus

WINDOWS = os.name == "nt"
SANS_FENETRE = 0x08000000 if WINDOWS else 0
FICHIER = None                                     # fixé par lias.py
VERROU = threading.RLock()
LETTRES = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"        # sans 0, O, 1, I ni L
DUREE_CODE, ESSAIS = 300, 5
# Ce que le téléphone peut faire. Le reste (clés, dossiers autorisés, plugins, code, installation) se règle seulement sur le PC.
PERMIS = {"/api/chat", "/api/accord", "/api/conv", "/api/projet", "/api/document", "/api/memoire", "/api/souvenir", "/api/extraire", "/api/exporter", "/api/photo", "/api/images",
          "/api/lien", "/api/regl", "/api/skill", "/api/assistant", "/api/veille", "/api/eteindre", "/api/presence"}
VEILLE = {None, "lu", "lancer", "arreter"}
CODE = {"code": "", "fin": 0.0, "essais": 0}
LIAISON = {"p": None, "adresse": "", "lien": "", "erreur": ""}


# ---------- téléphones reliés ----------
def lire():
    try:
        return json.loads(FICHIER.read_text("utf-8"))
    except (OSError, ValueError):
        return []


def montrables():
    return [{k: t[k] for k in ("id", "nom", "date", "vu")} for t in lire()]


def empreinte(cle):
    return hashlib.sha256(cle.encode()).hexdigest()


def nouveau_code():
    CODE.update(code="".join(secrets.choice(LETTRES) for _ in range(8)), fin=time.time() + DUREE_CODE, essais=0)
    return CODE["code"]


def relier(code, nom, ecrire):
    """Un code sert une fois, cinq minutes, et cinq essais au plus."""
    propre = re.sub(r"[^A-Z0-9]", "", str(code).upper())
    with VERROU:
        if not CODE["code"] or time.time() > CODE["fin"]:
            raise Refus("Ce code n'est plus valable. Sur ton PC, demande un nouveau code.")
        if not hmac.compare_digest(propre.encode(), CODE["code"].encode()):
            CODE["essais"] += 1
            if CODE["essais"] >= ESSAIS:
                CODE.update(code="")
            raise Refus("Ce n'est pas le bon code.")
        CODE.update(code="")
        cle, l = secrets.token_urlsafe(32), lire()
        nom = re.sub(r"[^\w .()-]", "", str(nom)).strip()[:40] or "Téléphone"
        l.append({"id": secrets.token_hex(6), "nom": nom, "empreinte": empreinte(cle), "date": int(time.time()), "vu": int(time.time())})
        ecrire(FICHIER, json.dumps(l, ensure_ascii=False))
    return cle


def reconnaitre(cle, ecrire=None):
    """Le téléphone qui possède cette clé, ou rien."""
    if not cle:
        return None
    e = empreinte(cle)
    with VERROU:
        l = lire()
        t = next((t for t in l if hmac.compare_digest(t["empreinte"], e)), None)
        if t and ecrire and time.time() - t["vu"] > 60:
            t["vu"] = int(time.time())
            ecrire(FICHIER, json.dumps(l, ensure_ascii=False))
    return t


def retirer(ident, ecrire):
    with VERROU:
        ecrire(FICHIER, json.dumps([t for t in lire() if t["id"] != ident], ensure_ascii=False))


# ---------- Tailscale ----------
def programme():
    p = Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Tailscale" / "tailscale.exe"
    return str(p) if WINDOWS and p.is_file() else shutil.which("tailscale")


def tailscale():
    """absent, eteint, ou pret avec l'adresse privée de ce PC."""
    exe = programme()
    if not exe:
        return {"etat": "absent", "adresse": ""}
    try:
        r = subprocess.run([exe, "status", "--json"], capture_output=True, timeout=8, creationflags=SANS_FENETRE)
        j = json.loads(r.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"etat": "eteint", "adresse": ""}
    nom = str((j.get("Self") or {}).get("DNSName") or "").rstrip(".").lower()
    pret = j.get("BackendState") == "Running" and re.fullmatch(r"[a-z0-9.-]+\.ts\.net", nom)
    return {"etat": "pret" if pret else "eteint", "adresse": nom if pret else ""}


def ouvrir(port):
    """Tailscale tourne au premier plan, comme programme de LiaS : la liaison se ferme avec elle."""
    fermer()
    t = tailscale()
    LIAISON.update(adresse=t["adresse"], lien="", erreur="")
    if t["etat"] != "pret":
        return t["etat"]
    try:
        p = LIAISON["p"] = subprocess.Popen([programme(), "serve", str(port)], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=SANS_FENETRE)
    except OSError:
        LIAISON["erreur"] = "Tailscale ne démarre pas."
        return "eteint"

    def suivre():
        dernier = ""
        for l in p.stdout:
            l = l.decode("utf-8", "replace").strip()
            dernier = l or dernier
            if m := re.search(r"https://login\.tailscale\.com/[\w./?=&%-]+", l):
                LIAISON["lien"] = m[0]             # une fois : autoriser le HTTPS de ton réseau privé
            elif "ts.net" in l:
                LIAISON["lien"] = ""
        if LIAISON["p"] is p:
            LIAISON.update(p=None, erreur=dernier[:200] or "La liaison Tailscale s'est arrêtée.")
    threading.Thread(target=suivre, daemon=True).start()
    return "pret"


def fermer():
    p, LIAISON["p"] = LIAISON["p"], None
    if p and p.poll() is None:
        p.terminate()


def relie():
    return bool(LIAISON["p"] and LIAISON["p"].poll() is None)


def qr(texte):
    """Le QR code en lignes de 0 et de 1, ou rien si l'outil n'est pas installé."""
    try:
        import segno
    except ImportError:
        return []
    return ["".join("1" if x else "0" for x in l) for l in segno.make(texte, error="m", micro=False).matrix]


# ---------- pages du téléphone ----------
def manifeste():
    icones = [{"src": f"/icone-{n}.png", "sizes": f"{n}x{n}", "type": "image/png", "purpose": p} for n in (192, 512) for p in ("any", "maskable")]
    return {"name": "LiaS", "short_name": "LiaS", "lang": "fr", "id": "/", "start_url": "/", "scope": "/", "display": "standalone", "orientation": "portrait", "background_color": "#0b1510", "theme_color": "#0b1510", "icons": icones,
            "share_target": {"action": "/partage", "method": "POST", "enctype": "multipart/form-data", "params": {"title": "titre", "text": "texte", "url": "lien", "files": [{"name": "fichiers", "accept": ["image/*", "text/*", "application/pdf", ".pdf", ".docx", ".pptx", ".xlsx", ".md", ".csv", ".json"]}]}}}


SERVICE = r"""
const HORS='/hors-ligne',PARTAGE='partage';
self.addEventListener('install',e=>e.waitUntil(caches.open('lias').then(c=>c.addAll([HORS,'/police.woff2','/icone-192.png'])).then(()=>self.skipWaiting())));
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{const u=new URL(e.request.url);
  if(e.request.method==='POST'&&u.pathname==='/partage'){e.respondWith((async()=>{const f=await e.request.formData(),c=await caches.open(PARTAGE);for(const k of await c.keys())await c.delete(k);
    const t=['titre','texte','lien'].map(k=>f.get(k)).filter(Boolean).join('\n');if(t)await c.put('/partage/texte',new Response(t));
    let i=0;for(const x of f.getAll('fichiers').slice(0,8))if(x.size)await c.put('/partage/'+i++,new Response(x,{headers:{'x-nom':encodeURIComponent(x.name),'content-type':x.type||'application/octet-stream'}}));
    return Response.redirect('/#partage',303)})());return}
  if(u.pathname==='/police.woff2'||u.pathname==='/icone-192.png'){e.respondWith(caches.match(u.pathname).then(r=>r||fetch(e.request)));return}
  if(e.request.mode==='navigate')e.respondWith(fetch(e.request).catch(()=>caches.match(HORS)));
});
"""
STYLE = """@font-face{font-family:P;src:url(/police.woff2)}*{box-sizing:border-box}body{margin:0;min-height:100dvh;display:grid;place-content:center;gap:14px;padding:28px;font:17px/1.5 P,system-ui,sans-serif;color:#eef5f0;background:radial-gradient(120% 70% at 90% 110%,#17613a,transparent 70%),radial-gradient(90% 60% at 0 0,#0f3f4a,transparent 70%),#0b1510;text-align:center}
img{width:92px;height:92px;border-radius:26px;margin:auto}h1{font-size:34px;letter-spacing:-.03em;line-height:1.1;margin:6px 0 0}p{margin:0;color:#b4c4bb;max-width:34ch;margin-inline:auto}form{display:grid;gap:10px;margin-top:10px}input,button{font:inherit;border:0;border-radius:22px;padding:15px 18px;text-align:center;width:min(320px,82vw);margin:auto}
input{background:#ffffff1a;color:inherit}#code{font-size:25px;letter-spacing:.16em;text-transform:uppercase}button{background:#86d79f;color:#08210f;font-weight:650}button:disabled{opacity:.5}:focus-visible{outline:3px solid #86d79f;outline-offset:3px}#avis{min-height:1.5em;color:#ffcf70}"""
TETE = "<!doctype html><html lang=fr><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1,viewport-fit=cover'><meta name=theme-color content='#0b1510'><title>LiaS</title><link rel=manifest href=/manifest.webmanifest><style>" + STYLE + "</style>"
HORS_LIGNE = TETE + "<img src=/icone-192.png alt=''><h1>LiaS dort</h1><p>Allume LiaS sur ton PC, et vérifie que Tailscale est connecté sur ton téléphone.</p><form action=/><button>Réessayer</button></form>"


def page_lier(nonce):
    return TETE + f"""<img src=/icone-192.png alt=""><h1>Relier ce téléphone</h1><p>Entre le code affiché sur ton PC, dans Réglages, onglet Téléphone.</p>
<form id=f><input id=code aria-label="Code" autocomplete=off autocapitalize=characters maxlength=9 placeholder=ABCD-2345 required><input id=nom aria-label="Nom de ce téléphone" value="Mon téléphone" maxlength=40><button>Relier</button><p id=avis role=status></p></form>
<script nonce="{nonce}">const q=s=>document.querySelector(s),m=location.hash.match(/^#code=([A-Z0-9]{{8}})$/),n=navigator.userAgent.match(/Android [^;]+; ([^;)]+)/);if(n&&n[1]!=="K")q("#nom").value=n[1];if(m){{q("#code").value=m[1].slice(0,4)+"-"+m[1].slice(4);history.replaceState(null,"","/")}}
q("#f").onsubmit=async e=>{{e.preventDefault();const b=q("button");b.disabled=true;q("#avis").textContent="";try{{const r=await fetch("/api/lier",{{method:"POST",headers:{{"Content-Type":"application/json"}},body:JSON.stringify({{code:q("#code").value,nom:q("#nom").value}})}});if(r.ok)return location.replace("/");q("#avis").textContent=(await r.json()).erreur}}catch{{q("#avis").textContent="LiaS ne répond pas."}}b.disabled=false}}</script>"""
