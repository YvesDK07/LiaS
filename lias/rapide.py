"""Côté LiaS de la barre rapide : la lance, répond à ses demandes, et n'ouvre que des fichiers qu'elle vient de montrer."""
import json, os, subprocess, sys, threading
from pathlib import Path

import outils, trouver

WINDOWS = os.name == "nt"
NOMS = {"l": "Ctrl Alt L", "espace": "Ctrl Maj Espace", "alt": "Alt Espace"}
MOTS = """L'utilisateur cherche un fichier sur son PC. Donne jusqu'à huit mots qui pourraient être dans le nom ou le texte de ce fichier : synonymes, sigles, traduction anglaise, termes techniques.
Réponds seulement par ces mots, séparés par des virgules."""


class Barre:
    """racines() : dossiers autorisés. aider(systeme, texte) : l'IA locale. demander(question, suivre) : renvoie l'identifiant de la conversation. aller(id) : la montre dans LiaS."""

    def __init__(self, racines, aider, demander, aller, expliquer):
        self.racines, self.aider, self.demander, self.aller, self.expliquer = racines, aider, demander, aller, expliquer
        self.p, self.touche, self.refuse, self.montres, self.verrou = None, "", False, {}, threading.Lock()

    def regler(self, active, touche):
        if self.p and (not active or touche != self.touche or self.p.poll() is not None):
            self.fermer()
        if active and not self.p and WINDOWS:
            self.lancer([sys.executable, str(Path(__file__).with_name("barre.py")), touche])
            self.touche = touche

    def lancer(self, commande):
        self.refuse = False
        self.p = subprocess.Popen(commande, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, creationflags=0x08000000 if WINDOWS else 0)
        threading.Thread(target=self.ecouter, args=(self.p,), daemon=True).start()

    def fermer(self):
        p, self.p = self.p, None
        if p and p.poll() is None:
            p.terminate()

    def dire(self, **m):
        with self.verrou:
            try:
                self.p.stdin.write(json.dumps(m).encode() + b"\n")
                self.p.stdin.flush()
            except (OSError, ValueError, AttributeError):
                pass

    def ecouter(self, p):
        for l in p.stdout:
            try:
                m = json.loads(l)
            except ValueError:
                continue
            threading.Thread(target=self.traiter, args=(m,), daemon=True).start()

    def traiter(self, m):
        try:
            if "refuse" in m:
                self.refuse = m["refuse"]
            elif "cherche" in m or "mieux" in m:
                self.chercher(m.get("cherche") or m["mieux"], m["n"], "mieux" in m)
            elif "demande" in m:
                self.repondre(m["demande"], m["n"])
            elif "aller" in m:
                self.aller(m["aller"])
            elif "ouvrir" in m or "dossier" in m:
                self.ouvrir(m.get("ouvrir") or m["dossier"], "dossier" in m)
        except Exception:
            pass

    def chercher(self, texte, n, mieux):
        racines, plus, aide = self.racines(), (), ""
        if mieux:
            try:
                plus = [w for w in outils.simple(self.aider(MOTS, texte)[:300]).replace("\n", ",").replace(",", " ").split() if w.isalnum() and len(w) > 2 and w not in trouver.VIDES][:8]
            except Exception:
                aide = "L'IA locale ne répond pas"
        r = trouver.chercher(texte, racines, plus)
        if mieux and not aide and not r["fichiers"]:
            aide = "Aucun fichier trouvé"
        if not racines:
            aide = "Pour trouver tes fichiers, autorise un dossier : Réglages, onglet Accès"
        self.montres.update({f["chemin"]: True for f in r["fichiers"]})
        self.dire(n=n, fichiers=r["fichiers"], sur=bool(r["sur"] or mieux), aide=aide)

    def repondre(self, texte, n):
        try:
            conv = self.demander(texte, lambda t: self.dire(n=n, reponse=propre(t)))
            self.dire(n=n, reponse=propre(conv[1]), fini=True, conv=conv[0])
        except Exception as e:
            self.dire(n=n, reponse=str(e) if isinstance(e, outils.Refus) else self.expliquer(e), fini=True, conv="")

    def ouvrir(self, chemin, dossier):
        if chemin not in self.montres:
            return
        p = next((p for r in self.racines() if (p := outils.visible(chemin, [str(r)]))), None)
        if not p or not p.is_file():
            return
        if dossier or p.suffix.lower() in outils.EXECUTABLES:       # un programme ou un script se montre, il ne se lance pas
            if WINDOWS:
                subprocess.Popen(f'explorer /select,"{p}"').a_toi = True
        elif WINDOWS:
            os.startfile(p)


def propre(t):
    """La barre affiche du texte simple."""
    import re
    t = re.sub(r"<think>.*?(?:</think>|$)", "", t, flags=re.S)
    t = re.sub(r"^\s*```\w*\s*$|^#{1,6}\s*", "", t, flags=re.M)
    t = re.sub(r"\*\*(.+?)\*\*|`([^`\n]+)`", lambda m: m[1] or m[2], t)
    return re.sub(r"^(\s*)[*-] ", r"\1• ", re.sub(r"\n{3,}", "\n\n", t), flags=re.M).strip()[:12000]
