"""Éteindre veut dire tout éteindre : LiaS note chaque programme qu'elle lance, et les ferme tous avant de se fermer elle-même.
Un fichier ou un terminal ouvert à l'écran à ta demande t'appartient : il reste ouvert."""
import os, subprocess, threading, time, weakref

WINDOWS = os.name == "nt"
SANS_FENETRE = 0x08000000 if WINDOWS else 0
LANCES, VERROU = weakref.WeakSet(), threading.Lock()
FERME = threading.Event()                          # une fois l'arrêt commencé, plus rien ne se lance
_Origine = subprocess.Popen


class Suivi(_Origine):
    def __init__(self, args, *a, **k):
        if FERME.is_set() and threading.current_thread() is not _fermeur[0]:
            raise OSError("LiaS s'éteint.")
        super().__init__(args, *a, **k)
        self.a_toi = bool(k.get("creationflags", 0) & 0x10)       # terminal visible, ouvert pour toi
        with VERROU:
            LANCES.add(self)


_fermeur = [None]


def suivre():
    subprocess.Popen = Suivi


def vivants():
    with VERROU:
        return [p for p in list(LANCES) if not p.a_toi and p.poll() is None]


def fermer(p):
    """Le programme et tous ceux qu'il a lancés."""
    try:
        if WINDOWS:
            _Origine(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=SANS_FENETRE).wait(8)
        p.kill()
        p.wait(4)
    except (OSError, subprocess.SubprocessError):
        pass


def tout(etapes, delai=25, garder=lambda: None):
    """Chaque étape a sa chance, même si la précédente échoue ou se bloque. Renvoie ce qui n'a pas pu être fermé.
    garder() : un programme que l'appelant ferme lui-même, à la fin."""
    restants = lambda: [p for p in vivants() if p is not garder()]
    _fermeur[0] = threading.current_thread()
    fin = time.monotonic() + delai
    fils = []
    for f in etapes:
        def essayer(f=f):
            try:
                f()
            except Exception:
                pass
        t = threading.Thread(target=essayer, daemon=True)
        t.start()
        fils.append(t)
    for t in fils:
        t.join(max(.1, min(6, fin - time.monotonic())))
    FERME.set()
    for _ in range(3):
        restent = restants()
        if not restent:
            break
        for p in restent:
            fermer(p)
    return restants()
