"""Étiquette « LiaS écoute », au bas de l'écran. Elle ne prend jamais le clavier et se ferme avec LiaS."""
import ctypes, queue, sys, threading, tkinter as tk

ETATS = {"ecoute": ("LiaS écoute. Ctrl Alt D pour finir", "#ff6b6b", 0), "ecoute_appel": ("Je t'écoute", "#ff6b6b", 0), "anglais": ("LiaS écoute, et écrira en anglais", "#ff6b6b", 0), "ecrit": ("LiaS écrit", "#8fd3a5", 0), "fait": ("Écrit", "#8fd3a5", 1200), "avis": ("Écrit. Relis les nombres", "#ffcf70", 3500),
         "rien": ("Rien entendu", "#b8c0bb", 2000), "fenetre": ("Fenêtre changée : ton texte est dans LiaS, Réglages, Voix", "#ffcf70", 5000), "erreur": ("La voix a un souci. Ouvre LiaS, Réglages, Voix", "#ffcf70", 5000),
         "veille": ("Dis « Hé LiaS »", "#6fa8ff", 0), "reflechit": ("LiaS réfléchit", "#8fd3a5", 0), "parle": ("LiaS répond", "#8fd3a5", 0)}
file = queue.Queue()
threading.Thread(target=lambda: ([file.put(l.strip()) for l in sys.stdin], file.put(None)), daemon=True).start()
f = tk.Tk()
f.withdraw()
f.overrideredirect(True)
f.attributes("-topmost", True)
f.configure(bg="#101613")
c = tk.Canvas(f, width=14, height=14, bg="#101613", highlightthickness=0)
rond = c.create_oval(2, 2, 12, 12, outline="")
c.pack(side="left", padx=(16, 8), pady=11)
t = tk.Label(f, fg="#eef5f0", bg="#101613", font=("Segoe UI", 11))
t.pack(side="left", padx=(0, 18))
f.update_idletasks()
if sys.platform == "win32":
    h = ctypes.windll.user32.GetParent(f.winfo_id()) or f.winfo_id()
    ctypes.windll.user32.SetWindowLongW(h, -20, ctypes.windll.user32.GetWindowLongW(h, -20) | 0x08000000 | 0x80)
fin = [None]


def lire():
    while not file.empty():
        e = file.get()
        if e is None:
            return f.destroy()
        if fin[0]:
            f.after_cancel(fin[0])
            fin[0] = None
        if e not in ETATS:
            f.withdraw()
            continue
        texte, couleur, duree = ETATS[e]
        t.config(text=texte)
        c.itemconfig(rond, fill=couleur)
        f.update_idletasks()
        f.geometry(f"+{(f.winfo_screenwidth() - f.winfo_reqwidth()) // 2}+{f.winfo_screenheight() - 120}")
        f.deiconify()
        if duree:
            fin[0] = f.after(duree, f.withdraw)
    f.after(60, lire)


lire()
f.mainloop()
