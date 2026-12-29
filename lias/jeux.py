"""Mode jeu automatique : quand un jeu passe au premier plan, LiaS rend la carte graphique. Rien n'est lu dans le jeu, seulement l'emplacement de son programme."""
import ctypes, os, re

WINDOWS = os.name == "nt"
LIEUX = re.compile(r"\\steamapps\\common\\|\\epic games\\|\\riot games\\|\\xboxgames\\|\\gog galaxy\\games\\|\\gog games\\|\\ubisoft game launcher\\games\\|\\ea games\\|\\origin games\\|\\battle\.net games\\|\\roblox\\versions\\|\\\.minecraft\\|\\itch\\apps\\|\\hoyoplay\\games\\", re.I)
SEULS = {"robloxplayerbeta.exe", "minecraft.windows.exe", "javaw.exe"}
PAS_JEU = re.compile(r"studio|launcher|crash|setup|install|updat|helper|overlay|webhelper|\\(?:blender|wallpaper_engine|steamvr|obs studio|aseprite|godot engine|rpg maker[^\\]*|krita|soundpad|virtual desktop)\\", re.I)


def est_jeu(chemin, plus=(), moins=()):
    """Tes choix passent avant la reconnaissance automatique."""
    nom = chemin.replace("/", "\\").rsplit("\\", 1)[-1].lower()
    if not nom or nom in moins:
        return False
    if nom in plus:
        return True
    # le nom du dossier de Steam ou d'Epic ne doit pas faire croire à un lanceur
    fin = LIEUX.split(chemin.replace("/", "\\"), 1)[-1]
    return bool((LIEUX.search(chemin.replace("/", "\\")) or nom in SEULS) and not PAS_JEU.search("\\" + fin))


def premier_plan():
    """(numéro, chemin) du programme au premier plan."""
    if not WINDOWS:
        return 0, ""
    from ctypes import wintypes as w
    u, k = ctypes.windll.user32, ctypes.windll.kernel32
    u.GetForegroundWindow.restype = k.OpenProcess.restype = ctypes.c_void_p
    pid = w.DWORD()
    u.GetWindowThreadProcessId(ctypes.c_void_p(u.GetForegroundWindow()), ctypes.byref(pid))
    return pid.value, chemin_de(pid.value)


def chemin_de(pid):
    """Le chemin du programme, ou rien s'il est fermé ou protégé."""
    if not WINDOWS or not pid:
        return ""
    from ctypes import wintypes as w
    k = ctypes.windll.kernel32
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return ""
    try:
        code, t, n = w.DWORD(), ctypes.create_unicode_buffer(1024), w.DWORD(1024)
        if not k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code)) or code.value != 259:
            return ""
        return t.value if k.QueryFullProcessImageNameW(ctypes.c_void_p(h), 0, t, ctypes.byref(n)) else ""
    finally:
        k.CloseHandle(ctypes.c_void_p(h))


class Guet:
    """Un pas toutes les quatre secondes. liberer() à l'entrée du jeu, rendre() à sa sortie."""

    def __init__(self, liberer, rendre):
        self.liberer, self.rendre = liberer, rendre
        self.pid, self.nom, self.vu, self.essais, self.absent, self.fait = 0, "", (0, 0), 0, 0, 0.0

    def pas(self, devant, vivant, occupe, derniere, reglages):
        """devant : (pid, chemin) au premier plan. vivant(pid) : son chemin. occupe : l'IA répond. derniere : heure de sa dernière réponse."""
        pid, chemin = devant
        if self.pid:
            if not reglages["auto"] or self.nom in reglages["moins"]:
                return self.sortir()
            self.absent = 0 if vivant(self.pid) else self.absent + 1
            if self.absent >= 2:
                return self.sortir()
            if pid == self.pid and not occupe and derniere > self.fait:      # tu as parlé à LiaS en pleine partie : la carte est rendue de nouveau
                self.fait = derniere
                self.liberer()
            return
        if not reglages["auto"] or not est_jeu(chemin, reglages["plus"], reglages["moins"]):
            self.vu = (0, 0)
            return
        self.vu = (pid, self.vu[1] + 1 if self.vu[0] == pid else 1)
        if self.vu[1] >= 2 and not occupe:         # une réponse en cours finit d'abord
            self.pid, self.nom, self.absent, self.fait = pid, chemin.replace("/", "\\").rsplit("\\", 1)[-1].lower(), 0, derniere
            self.liberer()

    def sortir(self):
        self.pid, self.nom, self.vu, self.absent = 0, "", (0, 0), 0
        self.rendre()
