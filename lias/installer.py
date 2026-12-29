"""Installe LiaS, ou met à jour celle qui est déjà là. La version remplacée est gardée, tes données ne sont pas touchées."""
import os, shutil, socket, subprocess, sys, time
from pathlib import Path

ICI = Path(__file__).resolve().parent
PORT = 8765
RACCOURCIS = ("$r=New-Object -ComObject WScript.Shell;$l=@([Environment]::GetFolderPath('Desktop'),[Environment]::GetFolderPath('Programs'));")


def powershell(script, **env):
    return subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8;" + script], env={**os.environ, **env}, capture_output=True, encoding="utf-8", errors="replace")


def installee():
    """Le dossier visé par le raccourci LiaS actuel, s'il existe encore."""
    r = powershell(RACCOURCIS + "foreach($d in $l){$f=Join-Path $d 'LiaS.lnk';if(Test-Path $f){$r.CreateShortcut($f).WorkingDirectory}}")
    for l in r.stdout.splitlines():
        if l.strip() and (Path(l.strip()) / "lias.py").is_file():
            return Path(l.strip()).resolve()
    return None


def passager(p):
    """Un dossier de téléchargement ou temporaire finit effacé : LiaS ne doit pas y vivre."""
    return any(x.lower() in ("downloads", "téléchargements", "temp", "tmp") for x in p.parts)


def destination(actuelle):
    if actuelle and not passager(actuelle):
        return actuelle
    return ICI if not actuelle and not passager(ICI) else Path(os.environ.get("LOCALAPPDATA", Path.home())) / "Programs" / "LiaS"


def allumee(port=PORT):
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def fichiers(dossier):
    return [p for p in sorted(dossier.iterdir()) if p.is_file() and not p.name.startswith(".")]


def verifier(dossier):
    """Un zip mal extrait ne doit pas remplacer une version qui marche."""
    if not all((dossier / n).is_file() for n in ("lias.py", "index.html", "logo.ico", "police.woff2")):
        raise SystemExit("Il manque des fichiers. Extrais tout le zip, puis relance l'installation depuis le dossier extrait.")
    for p in dossier.glob("*.py"):
        try:
            compile(p.read_text("utf-8"), p.name, "exec")
        except (SyntaxError, ValueError):
            raise SystemExit(f"{p.name} est abime. Telecharge le zip a nouveau.")


def remplacer(source, cible):
    """Copie la nouvelle version. En cas d'erreur, l'ancienne revient."""
    if source == cible:
        return None
    garde = None
    if (cible / "lias.py").is_file():
        garde = cible.parent / "LiaS sauvegardes" / time.strftime("%Y-%m-%d %Hh%M%S")
        garde.mkdir(parents=True)
        for p in fichiers(cible):
            shutil.copy2(p, garde / p.name)
    cible.mkdir(parents=True, exist_ok=True)
    try:
        for p in fichiers(source):
            shutil.copy2(p, cible / p.name)
    except OSError:
        for p in fichiers(garde) if garde else []:
            shutil.copy2(p, cible / p.name)
        raise SystemExit("La copie a echoue." + (" L'ancienne version est remise en place." if garde else ""))
    return garde


def main():
    verifier(ICI)
    actuelle = installee()
    cible = destination(actuelle)
    if allumee():
        print("LiaS est allumee. Clique sur Eteindre dans LiaS : l'installation continuera toute seule.")
        while allumee():
            time.sleep(1)
        time.sleep(2)
    print("Mise a jour de LiaS..." if actuelle else "Installation de LiaS...")
    garde = remplacer(ICI, cible)
    if garde:
        print(f"Ancienne version gardee dans : {garde}")
    print("Installation des lecteurs de PDF, d'images et de sous-titres...")
    r = subprocess.run([sys.executable, "-m", "pip", "install", "--user", "--quiet", "--disable-pip-version-check", "pypdf", "pillow", "pypdfium2", "youtube-transcript-api", "segno"])
    if r.returncode:
        print("Ces lecteurs n'ont pas pu etre installes. LiaS marche quand meme. Relance l'installation avec Internet pour les ajouter.")
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    python = str(pythonw if pythonw.exists() else sys.executable)
    r = powershell(RACCOURCIS + "foreach($d in $l){$s=$r.CreateShortcut((Join-Path $d 'LiaS.lnk'));"
                   "$s.TargetPath=$env:LIAS_P;$s.Arguments='\"'+(Join-Path $env:LIAS_D 'lias.py')+'\"';$s.WorkingDirectory=$env:LIAS_D;$s.IconLocation=(Join-Path $env:LIAS_D 'logo.ico');$s.Save()}",
                   LIAS_P=python, LIAS_D=str(cible))
    if r.returncode:
        raise SystemExit("Le raccourci n'a pas pu etre cree. Lance lias.py directement.")
    print(f"Termine. LiaS est dans : {cible}\nTu la retrouves sur ton Bureau et dans le menu Demarrer.")
    subprocess.Popen([python, str(cible / "lias.py")], cwd=cible)


if __name__ == "__main__":
    main()
