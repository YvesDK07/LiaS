"""Sauvegarde de tout ce que tu as créé dans LiaS, en un seul fichier zip, et retour depuis ce fichier.
Les clés d'API, les modèles et les plugins n'y sont jamais. Une restauration ajoute ce qui manque, sans rien remplacer."""
import json, os, re, subprocess, sys, time, zipfile
from pathlib import Path

from outils import Refus

DOSSIERS = {"conversations": "conversations", "projets": "projets", "documents": "documents", "photos": "photos", "skills": "skills",
            "assistants": "assistants", "transcriptions": "transcriptions", "veille": "bulletins de veille", "missions": "missions cyber"}
FICHIERS = ("memoire.json", "veille.json", "ameliorations.json", "fond.txt")
MARQUE, MAXI = "lias-sauvegarde.json", 4_000_000_000
SANS_FENETRE = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def ouvrir(appel):
    """Un sélecteur de Windows. Renvoie un chemin, ou rien si l'utilisateur ferme."""
    code = ("import sys,tkinter as t;from tkinter import filedialog as f;r=t.Tk();r.withdraw();r.attributes('-topmost',True);"
            f"sys.stdout.buffer.write(({appel} or '').encode('utf-8'))")
    try:
        x = subprocess.run([sys.executable, "-c", code], capture_output=True, timeout=600, creationflags=SANS_FENETRE)
    except (OSError, subprocess.SubprocessError):
        x = None
    if x is None or x.returncode:
        raise Refus("Le sélecteur de Windows ne s'ouvre pas.")
    return x.stdout.decode("utf-8", "replace").strip()


def ou_garder():
    return ouvrir("f.askdirectory(title='Où garder la sauvegarde ?')")


def laquelle():
    return ouvrir("f.askopenfilename(title='Choisis une sauvegarde de LiaS',filetypes=[('Sauvegarde de LiaS','*.zip')])")


def contenu(base):
    l = [base / f for f in FICHIERS if (base / f).is_file()]
    for d in DOSSIERS:
        l += [p for p in sorted((base / d).rglob("*")) if p.is_file() and not p.is_symlink() and p.suffix != ".tmp"] if (base / d).is_dir() else []
    return l


def garder(base, dossier):
    """Écrit la sauvegarde, la relit pour vérifier, puis lui donne son nom."""
    dossier = Path(dossier)
    if not dossier.is_dir():
        raise Refus("Ce dossier n'existe pas.")
    l = contenu(base)
    fin = dossier / f"LiaS données {time.strftime('%Y-%m-%d %Hh%M%S')}.zip"
    tmp = fin.with_suffix(".tmp")
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED, strict_timestamps=False) as z:
            z.writestr(MARQUE, json.dumps({"date": int(time.time()), "fichiers": len(l)}))
            for p in l:
                z.write(p, p.relative_to(base).as_posix())
        with zipfile.ZipFile(tmp) as z:
            if z.testzip():
                raise Refus("La sauvegarde est abîmée. Réessaie, ou choisis un autre disque.")
        os.replace(tmp, fin)
    except OSError:
        raise Refus("La sauvegarde n'a pas pu être écrite. Vérifie la place et les droits de ce dossier.")
    finally:
        tmp.unlink(missing_ok=True)
    return {"fichier": str(fin), "taille": fin.stat().st_size, "conversations": sum(p.parent.name == "conversations" for p in l)}


def permis(nom):
    """Seuls les emplacements que LiaS sauvegarde sont acceptés."""
    parties = nom.split("/")
    propre = all(re.fullmatch(r"[^\\:*?\"<>|\x00-\x1f]+", x) and x.strip(". ") for x in parties)
    return propre and (nom in FICHIERS or len(parties) > 1 and parties[0] in DOSSIERS)


def remettre(base, chemin, ecrire):
    """Ajoute ce qui manque. Ce qui existe déjà dans LiaS n'est jamais remplacé."""
    ajoutes, gardes = 0, 0
    try:
        with zipfile.ZipFile(chemin) as z:
            if MARQUE not in z.namelist():
                raise Refus("Ce fichier n'est pas une sauvegarde de LiaS.")
            l = [i for i in z.infolist() if not i.is_dir() and i.filename != MARQUE and permis(i.filename)]
            if sum(i.file_size for i in l) > MAXI:
                raise Refus("Cette sauvegarde est trop lourde.")
            for i in l:
                p = base / i.filename
                if i.filename == "memoire.json" and p.exists():
                    ici, vus = json.loads(p.read_text("utf-8")), json.loads(z.read(i))
                    connus = {s["id"] for s in ici["liste"]}
                    neufs = [s for s in vus["liste"] if s["id"] not in connus]
                    if neufs:
                        ecrire(p, json.dumps({**ici, "liste": ici["liste"] + neufs}, ensure_ascii=False, indent=1))
                    ajoutes += len(neufs)
                elif p.exists():
                    gardes += 1
                else:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    tmp = p.with_name(p.name + ".tmp")
                    tmp.write_bytes(z.read(i))
                    os.replace(tmp, p)
                    ajoutes += 1
    except (zipfile.BadZipFile, OSError, ValueError, KeyError, TypeError):
        raise Refus("Cette sauvegarde est abîmée ou illisible. Ce qui était déjà dans LiaS n'a pas changé.")
    return {"ajoutes": ajoutes, "gardes": gardes}
