"""Barre rapide de LiaS : un raccourci, une phrase, une réponse ou un fichier. Programme à part, prêt tant que LiaS est allumée, fermé avec elle.
Il parle à LiaS par son entrée et sa sortie, une ligne JSON par message. Aucun port, aucun réseau."""
import ctypes, datetime, json, queue, sys, threading, tkinter as tk

WINDOWS = sys.platform == "win32"
FOND, TEXTE, DOUX, VIF = "#0c1512", "#eef5f0", "#94a69c", "#86d79f"
TOUCHES = {"l": (0x4003, 0x4C), "espace": (0x4006, 0x20), "alt": (0x4001, 0x20)}       # Ctrl Alt L, Ctrl Maj Espace, Alt Espace
recu = queue.Queue()


def dire(**m):
    try:
        sys.stdout.buffer.write(json.dumps(m).encode() + b"\n")
        sys.stdout.buffer.flush()
    except (OSError, ValueError):
        pass


def ecouter():
    for l in sys.stdin.buffer:
        try:
            recu.put(json.loads(l))
        except ValueError:
            pass
    recu.put({"fin": True})


def raccourci(touche):
    """Le raccourci vit ici : Windows laisse alors la barre prendre le clavier."""
    from ctypes import wintypes as w
    u = ctypes.windll.user32
    if not u.RegisterHotKey(None, 1, *TOUCHES.get(touche, TOUCHES["l"])):
        return dire(refuse=True)
    dire(refuse=False)
    m = w.MSG()
    while u.GetMessageW(ctypes.byref(m), None, 0, 0) > 0:
        if m.message == 0x0312:
            recu.put({"basculer": True})


def quand(t):
    d, n = datetime.datetime.fromtimestamp(t), datetime.datetime.now()
    j = (n.date() - d.date()).days
    return "aujourd'hui" if j == 0 else "hier" if j == 1 else d.strftime("%d/%m" if d.year == n.year else "%d/%m/%Y")


def question(t):
    s = t.lower().strip()
    return s.endswith("?") or s.split(" ")[0].split("'")[0] in {"pourquoi", "comment", "combien", "quel", "quelle", "quels", "quelles", "qui", "que", "qu", "est-ce", "explique", "traduis", "calcule", "résume", "écris", "donne", "corrige", "définis", "c", "quand"}


class Barre:
    def __init__(self):
        if WINDOWS:
            try:
                ctypes.windll.shcore.SetProcessDpiAwareness(1)
            except (AttributeError, OSError):
                pass
        self.f = f = tk.Tk()
        f.withdraw()
        f.title("Barre rapide")
        f.overrideredirect(True)
        f.attributes("-topmost", True)
        self.e = max(1.0, f.winfo_fpixels("1i") / 96) if WINDOWS else 1.0
        x = self.x
        self.L, self.H0, self.HL, self.HR = x(700), x(68), x(56), x(330)
        self.c = c = tk.Canvas(f, width=self.L, height=self.H0, bg=FOND, highlightthickness=0, bd=0)
        c.pack(fill="both", expand=True)
        self.images = {}
        self.peindre()
        self.v = tk.StringVar()
        self.saisie = tk.Entry(f, textvariable=self.v, relief="flat", bd=0, highlightthickness=0, bg=FOND, fg=TEXTE, insertbackground=VIF, insertwidth=x(2), selectbackground="#2c5a3f", selectforeground=TEXTE, font=self.police(16))
        c.create_window(x(60), self.H0 // 2, window=self.saisie, anchor="w", width=self.L - x(84), height=x(40))
        self.vide = tk.Label(f, text="Pose une question, ou décris un fichier", bg=FOND, fg=DOUX, font=self.police(16), cursor="xterm", bd=0)
        self.vide.bind("<Button-1>", lambda ev: self.saisie.focus_set())
        self.lueur()
        self.rep = tk.Text(f, relief="flat", bd=0, highlightthickness=0, bg=FOND, fg=TEXTE, font=self.police(12), wrap="word", spacing2=x(3), spacing3=x(6), selectbackground="#2c5a3f", selectforeground=TEXTE, cursor="arrow", state="disabled")
        self.lignes, self.choix, self.n, self.mode, self.visible, self.attente, self.conv = [], 0, 0, "saisie", False, None, ""
        self.v.trace_add("write", lambda *a: self.change())
        for t, a in (("<Escape>", self.echap), ("<Return>", self.valider), ("<Control-Return>", lambda: self.valider(True)), ("<Down>", lambda: self.bouger(1)), ("<Up>", lambda: self.bouger(-1)), ("<Tab>", lambda: self.bouger(1))):
            f.bind(t, lambda ev, a=a: (a(), "break")[1])
        c.bind("<Motion>", lambda ev: self.survol(ev.y))
        c.bind("<Button-1>", lambda ev: self.survol(ev.y) and self.valider())
        f.bind("<FocusOut>", lambda ev: f.after(120, self.perdu))
        f.after(40, self.lire)

    def x(self, n):
        return round(n * self.e)

    def police(self, t, gras=False):
        return ("Segoe UI Variable Display" if WINDOWS else "DejaVu Sans", t if WINDOWS else t - 2, "bold" if gras else "normal")

    def peindre(self):
        """La lumière et le grain de LiaS, peints une fois. Sans Pillow, un fond uni."""
        try:
            from PIL import Image, ImageDraw, ImageFilter, ImageTk
        except ImportError:
            return
        H = self.H0 + 7 * self.HL + self.x(50)
        petit = Image.new("RGB", (self.L // 4, H // 4), FOND)
        d = ImageDraw.Draw(petit)
        w, h = petit.size
        for cx, cy, r, coul in ((w * 1.02, h * 1.05, w * .42, "#17613a"), (w * .72, h * 1.2, w * .34, "#0f4a4e")):
            d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=coul)
        fond = petit.filter(ImageFilter.GaussianBlur(w // 9)).resize((self.L, H), Image.BICUBIC)
        masque = Image.new("L", (1, H), 255)       # le haut reste uni, sous la saisie
        for y in range(H):
            masque.putpixel((0, y), max(0, min(255, int((y - self.H0) * 255 / (self.HL * 2)))))
        uni = Image.new("RGB", (self.L, H), FOND)
        fond = Image.composite(fond, uni, masque.resize((self.L, H)))
        grain = Image.effect_noise((self.L, H), 34).convert("RGB")
        fond = Image.composite(Image.blend(fond, grain, .045), uni, masque.resize((self.L, H)))
        self.source = fond
        self.images["fond"] = ImageTk.PhotoImage(fond)
        self.c.create_image(0, 0, image=self.images["fond"], anchor="nw", tags="fond")
        s = 4
        for nom, l, ha, r, coul, o in (("ligne", self.L - self.x(20), self.HL - self.x(4), 14, "#ffffff", 26), ("puce", self.x(38), self.x(38), 11, VIF, 40), ("rond", self.x(18), self.x(18), 9, VIF, 255)):
            i = Image.new("RGBA", (l * s, ha * s), (0, 0, 0, 0))
            ImageDraw.Draw(i).rounded_rectangle((0, 0, l * s - 1, ha * s - 1), self.x(r) * s, fill=tuple(int(coul[k:k + 2], 16) for k in (1, 3, 5)) + (o,))
            self.images[nom] = ImageTk.PhotoImage(i.resize((l, ha), Image.LANCZOS))

    def lueur(self):
        x = self.x
        if "rond" in self.images:
            self.c.create_image(x(34), self.H0 // 2, image=self.images["rond"], tags="lueur")
        else:
            self.c.create_oval(x(25), self.H0 // 2 - x(9), x(43), self.H0 // 2 + x(9), fill=VIF, outline="", tags="lueur")

    def taille(self, h):
        f = self.f
        f.geometry(f"{self.L}x{h}+{(f.winfo_screenwidth() - self.L) // 2}+{int(f.winfo_screenheight() * .2)}")
        self.c.config(height=h)

    # ---------- ouvrir et fermer ----------
    def montrer(self):
        self.mode, self.lignes, self.conv, self.visible = "saisie", [], "", True
        self.v.set("")
        self.dessiner()
        f = self.f
        f.attributes("-alpha", 0.0)
        f.deiconify()
        f.lift()
        f.update_idletasks()
        if WINDOWS:
            u, h = ctypes.windll.user32, self.poignee()
            u.SetWindowLongW(h, -20, u.GetWindowLongW(h, -20) | 0x80)            # absente de la barre des tâches
            for a, v in ((33, 2), (20, 1)):                                        # coins ronds et bord sombre de Windows 11
                x = ctypes.c_int(v)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(h, a, ctypes.byref(x), 4)
            u.SetForegroundWindow(h)
        f.focus_force()
        self.saisie.focus_set()
        self.fondre(0)

    def poignee(self):
        return ctypes.windll.user32.GetParent(self.f.winfo_id()) or self.f.winfo_id()

    def fondre(self, i):
        self.f.attributes("-alpha", min(1.0, i / 6))
        if i < 6 and self.visible:
            self.f.after(14, self.fondre, i + 1)

    def cacher(self):
        self.visible = False
        self.f.withdraw()

    def perdu(self):
        if self.visible and self.f.focus_displayof() is None:
            self.cacher()

    def echap(self):
        if self.mode != "saisie":
            self.mode = "saisie"
            self.saisie.focus_set()
            return self.change(True)
        self.cacher()

    # ---------- saisie ----------
    def change(self, tout_de_suite=False):
        t = self.v.get()
        self.vide.place(x=self.x(60), y=(self.H0 - self.vide.winfo_reqheight()) // 2) if not t else self.vide.place_forget()
        if self.mode != "saisie":
            self.mode = "saisie"
        self.n += 1
        if self.attente:
            self.f.after_cancel(self.attente)
        if not t.strip():
            self.lignes = []
            return self.dessiner()
        self.lignes = self.ranger([l for l in self.lignes if l["quoi"] == "fichier"])
        self.dessiner()
        self.attente = self.f.after(1 if tout_de_suite else 110, lambda n=self.n: dire(cherche=t, n=n))

    def ranger(self, fichiers, sur=True, aide=""):
        t = self.v.get().strip()
        ask = {"quoi": "demander", "titre": "Demander à LiaS", "sous": t}
        l = [ask] + fichiers if question(t) or not fichiers else fichiers + [ask]
        if aide:
            l.append({"quoi": "info", "titre": aide, "sous": ""})
        elif not sur:
            l.append({"quoi": "mieux", "titre": "Chercher avec d'autres mots", "sous": "L'IA locale propose des synonymes"})
        return l

    def bouger(self, d):
        if self.lignes and self.mode == "saisie":
            self.choix = (self.choix + d) % len(self.lignes)
            self.dessiner()

    def survol(self, y):
        i = (y - self.H0) // self.HL
        if self.mode == "saisie" and 0 <= i < len(self.lignes):
            if i != self.choix:
                self.choix = i
                self.dessiner()
            return True
        return False

    def valider(self, dossier=False):
        if self.mode == "reponse":
            if self.conv:
                self.vers_lias()
            return
        if self.mode != "saisie" or not self.lignes:
            return
        l = self.lignes[min(self.choix, len(self.lignes) - 1)]
        if l["quoi"] == "demander":
            self.mode, self.conv = "attente", ""
            self.n += 1
            self.ecrire("LiaS réfléchit")
            self.dessiner()
            dire(demande=self.v.get().strip(), n=self.n)
        elif l["quoi"] == "fichier":
            dire(**{"dossier" if dossier else "ouvrir": l["chemin"]})
            self.cacher()
        elif l["quoi"] == "mieux":
            l.update(titre="L'IA cherche d'autres mots", quoi="info")
            self.dessiner()
            dire(mieux=self.v.get().strip(), n=self.n)

    def vers_lias(self):
        dire(aller=self.conv)
        if WINDOWS:
            u, vu = ctypes.windll.user32, []

            @ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
            def chaque(h, _):
                t = ctypes.create_unicode_buffer(80)
                u.GetWindowTextW(ctypes.c_void_p(h), t, 80)
                if u.IsWindowVisible(ctypes.c_void_p(h)) and (t.value == "LiaS" or t.value.startswith(("LiaS -", "LiaS —"))):
                    vu.append(h)
                return True
            u.EnumWindows(chaque, None)
            if vu:
                h = ctypes.c_void_p(vu[0])
                if u.IsIconic(h):
                    u.ShowWindow(h, 9)
                u.SetForegroundWindow(h)
        self.cacher()

    # ---------- messages de LiaS ----------
    def lire(self):
        while not recu.empty():
            m = recu.get()
            if m.get("fin"):
                return self.f.destroy()
            if m.get("basculer"):
                self.cacher() if self.visible else self.montrer()
            elif m.get("n") == self.n and "fichiers" in m and self.mode == "saisie":
                self.choix = 0
                self.lignes = self.ranger([{"quoi": "fichier", **x} for x in m["fichiers"]], m.get("sur", True), m.get("aide", ""))
                self.dessiner()
            elif m.get("n") == self.n and "reponse" in m and self.mode in ("attente", "reponse"):
                self.ecrire(m["reponse"])
                if m.get("fini"):
                    self.mode, self.conv = "reponse", m.get("conv", "")
                self.dessiner()
        self.f.after(40, self.lire)

    def ecrire(self, t):
        self.rep.config(state="normal")
        bas = self.rep.yview()[1] > .98
        self.rep.delete("1.0", "end")
        self.rep.insert("1.0", t)
        if bas and self.mode == "attente":
            self.rep.see("end")
        self.rep.config(state="disabled")

    def dessiner(self):
        c, x = self.c, self.x
        c.delete("lignes")
        self.rep.place_forget()
        c.itemconfig("fond", state="normal" if self.mode == "saisie" else "hidden")
        if self.mode != "saisie":
            self.rep.place(x=x(26), y=self.H0 + x(14), width=self.L - x(52), height=self.HR)
            self.rep.update_idletasks()
            k = self.rep.count("1.0", "end", "ypixels")       # la fenêtre grandit avec la réponse, puis défile
            haut = max(x(64), min(self.HR, (k[0] if isinstance(k, tuple) else k or 0) + x(30)))
            h = self.H0 + haut + x(40)
            self.taille(h)
            c.create_line(x(20), self.H0, self.L - x(20), self.H0, fill="#22332b", tags="lignes")
            self.rep.place(x=x(26), y=self.H0 + x(14), width=self.L - x(52), height=haut - x(18))
            c.create_text(x(26), h - x(22), anchor="w", fill=DOUX, font=self.police(10), tags="lignes", text="Entrée : continuer dans LiaS.  Échap : revenir" if self.mode == "reponse" else "Tu peux fermer : la réponse sera dans tes conversations")
            return
        if not self.lignes:
            return self.taille(self.H0)
        self.choix = min(self.choix, len(self.lignes) - 1)
        h = self.H0 + len(self.lignes) * self.HL + x(38)
        self.taille(h)
        c.create_line(x(20), self.H0, self.L - x(20), self.H0, fill="#22332b", tags="lignes")
        for i, l in enumerate(self.lignes):
            y = self.H0 + i * self.HL + x(4)
            m = y + (self.HL - x(4)) // 2
            if i == self.choix:
                if "ligne" in self.images:
                    c.create_image(x(10), y, image=self.images["ligne"], anchor="nw", tags="lignes")
                else:
                    c.create_rectangle(x(10), y, self.L - x(10), y + self.HL - x(4), fill="#1b2a23", outline="", tags="lignes")
            if "puce" in self.images:
                c.create_image(x(38), m, image=self.images["puce"], tags="lignes")
            ext = l["nom"].rsplit(".", 1)[-1][:4].upper() if l["quoi"] == "fichier" and "." in l["nom"] else {"demander": "?", "mieux": "+", "info": "i"}.get(l["quoi"], "")
            c.create_text(x(38), m, text=ext, fill=VIF, font=self.police(8 if len(ext) > 1 else 14, True), tags="lignes")
            droite = quand(l["date"]) if l["quoi"] == "fichier" else ""
            if droite:
                c.create_text(self.L - x(26), m, text=droite, anchor="e", fill=DOUX, font=self.police(10), tags="lignes")
            place = self.L - x(68) - x(110 if droite else 26)
            titre, sous = (l["nom"], l.get("extrait") or l["dossier"]) if l["quoi"] == "fichier" else (l["titre"], l["sous"])
            for texte, dy, coul, po in ((titre, -10 if sous else 0, TEXTE, self.police(12, True)), (sous, 11, DOUX, self.police(10))):
                if texte:
                    self.couper(c.create_text(x(68), m + x(dy), text=texte, anchor="w", fill=coul, font=po, tags="lignes"), texte, place)
        c.create_text(x(26), h - x(20), anchor="w", fill=DOUX, font=self.police(10), tags="lignes",
                      text="Entrée : ouvrir.  Ctrl Entrée : montrer dans son dossier" if self.lignes[self.choix]["quoi"] == "fichier" else "Entrée : valider.  Échap : fermer")

    def couper(self, item, texte, place):
        c = self.c
        a, b = 0, len(texte)
        large = lambda: c.bbox(item)[2] - c.bbox(item)[0]
        if large() <= place:
            return
        while a < b - 1:
            k = (a + b) // 2
            c.itemconfig(item, text=texte[:k].rstrip() + "…")
            a, b = (k, b) if large() <= place else (a, k)
        c.itemconfig(item, text=texte[:a].rstrip() + "…")


if __name__ == "__main__":
    b = Barre()
    threading.Thread(target=ecouter, daemon=True).start()
    if WINDOWS:
        threading.Thread(target=raccourci, args=(sys.argv[1] if len(sys.argv) > 1 else "l",), daemon=True).start()
    b.f.mainloop()
