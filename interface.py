import os
import re
import time
import cv2
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk
from datetime import datetime

from detection import detecter

import database as db_module
from database import (
    obtenir_historique,
    obtenir_statistiques
)

try:
    import pytesseract
    TESSERACT_DISPO = True
except Exception:
    pytesseract = None
    TESSERACT_DISPO = False


# =====================================================
# CONFIGURATION & THEME CLAIR BLEU ACIER / BLANC
# =====================================================

DOSSIER_PROJET = os.path.dirname(os.path.abspath(__file__))
NOM_PROJET = "Parking Intelligent"
CAPACITE_MAXIMALE = 20

FOND_SOMBRE = "#EEF3F8"
FOND_CARTE = "#FFFFFF"
FOND_CARTE_ALT = "#E6EEF6"
BORDURE_SOMBRE = "#A5BACD"
HEADER_SOMBRE = "#1E3A5F"
CHAMP_SOMBRE = "#FFFFFF"
BLANC = "#FFFFFF"
TEXTE_CLAIR = "#0F172A"
TEXTE_MUTED = "#475569"

ACCENT_BLANC = "#1E3A5F"
ACCENT_VERT = "#15803D"
ACCENT_VERT_ACTIF = "#166534"
ACCENT_ROUGE = "#B91C1C"
ACCENT_ROUGE_ACTIF = "#991B1B"
ACCENT_ORANGE = "#B45309"
ACCENT_ORANGE_ACTIF = "#92400E"
ACCENT_CYAN = "#1E3A5F"
ACCENT_CYAN_ACTIF = "#162C48"
FOND_CAM = "#0F172A"


# =====================================================
# FONCTION OPENCV : ORIGINALE & NIVEAUX DE GRIS
# =====================================================

def afficher_originale_et_gris(chemin_image=None):
    """
    Affiche l'image originale et sa version en niveaux de gris avec OpenCV.
    """
    if not chemin_image or not os.path.exists(chemin_image):
        chemin_image = os.path.join(DOSSIER_PROJET, "images.jpeg")

    if not os.path.exists(chemin_image):
        return False

    image = cv2.imread(chemin_image)
    if image is None:
        print("Image introuvable")
        return False

    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    cv2.imshow("originale", image)
    cv2.imshow("Niveaux de gris", gris)
    cv2.waitKey(1)
    return True


# =====================================================
# APPLICATION
# =====================================================

class ApplicationParking:

    def __init__(self, root):

        self.root = root
        self.root.title(NOM_PROJET)
        self.root.geometry("1380x880")
        self.root.minsize(1180, 780)
        self.root.resizable(True, True)
        self.root.configure(bg=FOND_SOMBRE)

        self.camera = None
        self.camera_active = False
        self.after_camera = None
        self.compteur_detection = 0

        self.derniere_image = None
        self.image_originale = None
        self.photo_affichee = None
        self.derniere_capture = None
        self.derniere_plaque = ""
        self.toutes_les_lignes = []

        # إعدادات الكتابة الأوتوماتيكية للماتريكول
        self.dernier_temps_plaque = 0.0
        self.delai_cooldown = 1.5
        self.derniere_zone_plaque = None

        self.creer_login()

    # =================================================
    # UTILITAIRES DE STYLE & CENTRAGE
    # =================================================

    def vider_fenetre(self):

        for widget in self.root.winfo_children():
            widget.destroy()

    def centrer_fenetre(self, largeur, hauteur):

        self.root.state("normal")
        self.root.update_idletasks()
        largeur_ecran = self.root.winfo_screenwidth()
        hauteur_ecran = self.root.winfo_screenheight()
        x = max(0, (largeur_ecran - largeur) // 2)
        y = max(0, (hauteur_ecran - hauteur) // 2)
        self.root.geometry(f"{largeur}x{hauteur}+{x}+{y}")

    def creer_bouton(
        self,
        parent,
        texte,
        bg,
        fg=BLANC,
        active_bg=None,
        command=None,
        police=("Segoe UI", 9, "bold"),
        ipady=7,
        padx=10
    ):
        if active_bg is None:
            active_bg = bg

        return tk.Button(
            parent,
            text=texte,
            font=police,
            bg=bg,
            fg=fg,
            activebackground=active_bg,
            activeforeground=fg,
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            padx=padx,
            pady=ipady,
            command=command
        )

    def _dessiner_pill_arrondie(self, canvas, x1, y1, x2, y2, couleur, contour=None):
        r = (y2 - y1) / 2.0
        outline_col = contour if contour else couleur
        canvas.create_arc(x1, y1, x1 + 2 * r, y2, start=90, extent=180, fill=couleur, outline=outline_col)
        canvas.create_arc(x2 - 2 * r, y1, x2, y2, start=-90, extent=180, fill=couleur, outline=outline_col)
        canvas.create_rectangle(x1 + r - 1, y1, x2 - r + 1, y2, fill=couleur, outline=outline_col)

    def _dessiner_carte_arrondie(self, canvas, x1, y1, x2, y2, r, couleur, contour="#CBD5E1"):
        canvas.create_arc(x1, y1, x1 + 2 * r, y1 + 2 * r, start=90, extent=90, fill=couleur, outline=contour)
        canvas.create_arc(x2 - 2 * r, y1, x2, y1 + 2 * r, start=0, extent=90, fill=couleur, outline=contour)
        canvas.create_arc(x1, y2 - 2 * r, x1 + 2 * r, y2, start=180, extent=90, fill=couleur, outline=contour)
        canvas.create_arc(x2 - 2 * r, y2 - 2 * r, x2, y2, start=270, extent=90, fill=couleur, outline=contour)
        canvas.create_rectangle(x1 + r, y1, x2 - r, y2, fill=couleur, outline="")
        canvas.create_rectangle(x1, y1 + r, x2, y2 - r, fill=couleur, outline="")
        canvas.create_line(x1 + r, y1, x2 - r, y1, fill=contour)
        canvas.create_line(x1 + r, y2, x2 - r, y2, fill=contour)
        canvas.create_line(x1, y1 + r, x1, y2 - r, fill=contour)
        canvas.create_line(x2, y1 + r, x2, y2 - r, fill=contour)

    # =================================================
    # LOGIN (THEME CLAIR BLEU ACIER / BLANC)
    # =================================================

    def creer_login(self):

        self.arreter_camera()
        self.vider_fenetre()

        self.root.title("Parking Intelligent")

        largeur = 360
        hauteur = 430

        hauteur_champ = 40
        largeur_entry = 175
        hauteur_entry = 28
        largeur_bouton = 145
        hauteur_bouton = 36

        self.root.resizable(False, False)
        self.root.configure(bg="#E3ECF5")
        self.root.minsize(largeur, hauteur)
        self.root.maxsize(largeur, hauteur)
        self.centrer_fenetre(largeur, hauteur)
        self.root.update_idletasks()

        canvas = tk.Canvas(
            self.root,
            width=largeur,
            height=hauteur,
            bg="#E3ECF5",
            highlightthickness=0,
            bd=0
        )
        canvas.pack(fill="both", expand=True)

        self._dessiner_carte_arrondie(canvas, 22, 16, largeur - 22, hauteur - 16, 22, "#F8FAFC", "#CBD5E1")

        av_cx = largeur // 2
        av_cy = 76
        canvas.create_oval(av_cx - 38, av_cy - 38, av_cx + 38, av_cy + 38, fill="#E2E8F0", outline="#CBD5E1", width=1.5)
        canvas.create_oval(av_cx - 31, av_cy - 31, av_cx + 31, av_cy + 31, fill="#2B4C7E", outline="#1E3A5F", width=2)
        canvas.create_oval(av_cx - 9, av_cy - 14, av_cx + 9, av_cy + 4, fill="#0F233C", outline="")
        canvas.create_arc(av_cx - 17, av_cy + 5, av_cx + 17, av_cy + 27, start=0, extent=180, fill="#0F233C", outline="")

        canvas.create_text(
            largeur // 2, 128,
            text="PARKING INTELLIGENT",
            font=("Segoe UI", 12, "bold"),
            fill="#1E3A5F"
        )

        canvas.create_text(
            largeur // 2, 148,
            text="CONNEXION ADMINISTRATEUR",
            font=("Segoe UI", 8, "bold"),
            fill="#64748B"
        )

        # ---- Champ Username ----
        uy1 = 168
        uy2 = uy1 + hauteur_champ
        self._dessiner_pill_arrondie(canvas, 44, uy1, largeur - 44, uy2, "#2B4C7E", "#1E3A5F")
        self._dessiner_pill_arrondie(canvas, 44, uy1, 86, uy2, "#172E4C", "#172E4C")

        u_mid_x = 65
        u_mid_y = (uy1 + uy2) / 2
        canvas.create_oval(u_mid_x - 5, u_mid_y - 9.5, u_mid_x + 5, u_mid_y + 0.5, fill=BLANC, outline="")
        canvas.create_arc(u_mid_x - 9.5, u_mid_y + 1.5, u_mid_x + 9.5, u_mid_y + 13, start=0, extent=180, fill=BLANC, outline="")

        self.login_user = tk.Entry(
            canvas,
            font=("Segoe UI", 10),
            bg="#2B4C7E",
            fg=BLANC,
            insertbackground=BLANC,
            relief="flat",
            bd=0,
            highlightthickness=0
        )
        canvas.create_window(
            (92 + (largeur - 52)) / 2,
            (uy1 + uy2) / 2,
            window=self.login_user,
            width=largeur_entry,
            height=hauteur_entry
        )

        self._user_placeholder = "Username"
        self.login_user.insert(0, self._user_placeholder)
        self.login_user.config(fg="#CBD5E1")

        def on_user_focus_in(event):
            if self.login_user.get() == self._user_placeholder:
                self.login_user.delete(0, tk.END)
                self.login_user.config(fg=BLANC)

        def on_user_focus_out(event):
            if not self.login_user.get().strip():
                self.login_user.delete(0, tk.END)
                self.login_user.insert(0, self._user_placeholder)
                self.login_user.config(fg="#CBD5E1")

        self.login_user.bind("<FocusIn>", on_user_focus_in)
        self.login_user.bind("<FocusOut>", on_user_focus_out)

        # ---- Champ Password ----
        py1 = 222
        py2 = py1 + hauteur_champ
        self._dessiner_pill_arrondie(canvas, 44, py1, largeur - 44, py2, "#2B4C7E", "#1E3A5F")
        self._dessiner_pill_arrondie(canvas, 44, py1, 86, py2, "#172E4C", "#172E4C")

        p_mid_x = 65
        p_mid_y = (py1 + py2) / 2
        canvas.create_rectangle(p_mid_x - 5.5, p_mid_y - 1.5, p_mid_x + 5.5, p_mid_y + 7.5, fill=BLANC, outline="")
        canvas.create_arc(p_mid_x - 4, p_mid_y - 8.5, p_mid_x + 4, p_mid_y + 1.5, start=0, extent=180, outline=BLANC, width=1.8)

        self.login_password = tk.Entry(
            canvas,
            font=("Segoe UI", 10),
            bg="#2B4C7E",
            fg=BLANC,
            insertbackground=BLANC,
            relief="flat",
            bd=0,
            highlightthickness=0,
            show=""
        )
        canvas.create_window(
            (92 + (largeur - 52)) / 2,
            (py1 + py2) / 2,
            window=self.login_password,
            width=largeur_entry,
            height=hauteur_entry
        )

        self._pass_placeholder = "Password"
        self.login_password.insert(0, self._pass_placeholder)
        self.login_password.config(fg="#CBD5E1")

        def on_pass_focus_in(event):
            if self.login_password.get() == self._pass_placeholder:
                self.login_password.delete(0, tk.END)
                self.login_password.config(fg=BLANC, show="*")

        def on_pass_focus_out(event):
            if not self.login_password.get():
                self.login_password.config(show="")
                self.login_password.insert(0, self._pass_placeholder)
                self.login_password.config(fg="#CBD5E1")

        self.login_password.bind("<FocusIn>", on_pass_focus_in)
        self.login_password.bind("<FocusOut>", on_pass_focus_out)

        # ---- Bouton SE CONNECTER ----
        by1 = 292
        by2 = by1 + hauteur_bouton
        bx1 = (largeur - largeur_bouton) // 2
        bx2 = bx1 + largeur_bouton
        self._dessiner_pill_arrondie(canvas, bx1, by1, bx2, by2, "#2B4C7E", "#1E3A5F")

        btn_login = tk.Button(
            canvas,
            text="SE CONNECTER",
            font=("Segoe UI", 9, "bold"),
            bg="#2B4C7E",
            fg=BLANC,
            activebackground="#1E3A5F",
            activeforeground=BLANC,
            relief="flat",
            bd=0,
            highlightthickness=0,
            cursor="hand2",
            command=self.verifier_login
        )
        canvas.create_window(
            largeur // 2,
            (by1 + by2) / 2,
            window=btn_login,
            width=largeur_bouton - 12,
            height=hauteur_bouton - 4
        )

        canvas.create_text(
            largeur // 2, hauteur - 36,
            text="Parking Intelligent • Administration",
            font=("Segoe UI", 8),
            fill="#64748B"
        )

        self.login_password.bind("<Return>", lambda event: self.verifier_login())
        self.login_user.focus_set()

    def verifier_login(self):

        raw_user = self.login_user.get().strip()
        raw_pass = self.login_password.get().strip()

        utilisateur = "" if raw_user == getattr(self, "_user_placeholder", "") else raw_user
        mot_de_passe = "" if raw_pass == getattr(self, "_pass_placeholder", "") else raw_pass

        if not utilisateur or not mot_de_passe:
            messagebox.showwarning("Connexion", "Veuillez remplir tous les champs.")
            return

        if utilisateur == "admin" and mot_de_passe == "admin123":
            self.creer_dashboard()
        else:
            messagebox.showerror("Connexion refusée", "Nom d'utilisateur ou mot de passe incorrect.")

    # =================================================
    # DASHBOARD
    # =================================================

    def creer_dashboard(self):

        self.vider_fenetre()

        self.root.title(NOM_PROJET)
        self.root.minsize(1180, 780)
        self.root.maxsize(self.root.winfo_screenwidth(), self.root.winfo_screenheight())
        self.root.resizable(True, True)
        self.root.configure(bg=FOND_SOMBRE)
        self.centrer_fenetre(1380, 880)

        self.configurer_styles_ttk()
        self.creer_entete()
        self.creer_tableau_de_bord()
        self.creer_corps_principal()
        self.actualiser_donnees()

    def configurer_styles_ttk(self):

        style = ttk.Style()
        style.theme_use("clam")

        style.configure(
            "Occupation.Horizontal.TProgressbar",
            troughcolor="#DCE6F1",
            background="#2B4C7E",
            bordercolor=BORDURE_SOMBRE,
            lightcolor="#2B4C7E",
            darkcolor="#1E3A5F",
            thickness=14
        )

        style.configure(
            "Treeview",
            background=FOND_CARTE,
            foreground=TEXTE_CLAIR,
            fieldbackground=FOND_CARTE,
            bordercolor=BORDURE_SOMBRE,
            rowheight=28,
            font=("Segoe UI", 10)
        )

        style.configure(
            "Treeview.Heading",
            background=HEADER_SOMBRE,
            foreground=BLANC,
            relief="flat",
            font=("Segoe UI", 10, "bold")
        )

        style.map(
            "Treeview",
            background=[("selected", "#2B4C7E")],
            foreground=[("selected", BLANC)]
        )

    # =================================================
    # ENTETE (ADMINISTRATEUR CONNECTÉ + PASTILLE VERTE)
    # =================================================

    def creer_entete(self):

        entete = tk.Frame(
            self.root,
            bg=HEADER_SOMBRE,
            height=60,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        entete.pack(fill="x")
        entete.pack_propagate(False)

        tk.Label(
            entete,
            text="PARKING INTELLIGENT",
            font=("Segoe UI", 17, "bold"),
            fg=BLANC,
            bg=HEADER_SOMBRE
        ).pack(side="left", padx=20)

        cadre_admin = tk.Frame(entete, bg=HEADER_SOMBRE)
        cadre_admin.pack(side="left", padx=10, pady=(2, 0))

        pastille_verte = tk.Canvas(
            cadre_admin,
            width=14,
            height=14,
            bg=HEADER_SOMBRE,
            highlightthickness=0,
            bd=0
        )
        pastille_verte.create_oval(2, 2, 12, 12, fill="#22C55E", outline="#86EFAC", width=1.5)
        pastille_verte.pack(side="left", padx=(0, 6))

        tk.Label(
            cadre_admin,
            text="ADMINISTRATEUR CONNECTÉ",
            font=("Segoe UI", 10, "bold"),
            fg="#4ADE80",
            bg=HEADER_SOMBRE
        ).pack(side="left")

        self.creer_bouton(
            entete,
            texte="DÉCONNEXION",
            bg=ACCENT_ROUGE,
            active_bg=ACCENT_ROUGE_ACTIF,
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            padx=14,
            command=self.creer_login
        ).pack(side="right", padx=(8, 18), pady=12)

        self.label_horloge = tk.Label(
            entete,
            text="",
            font=("Segoe UI", 10, "bold"),
            fg="#E2E8F0",
            bg=HEADER_SOMBRE
        )
        self.label_horloge.pack(side="right", padx=12)

        self.actualiser_horloge()

    def actualiser_horloge(self):

        try:
            if not self.root.winfo_exists():
                return
            maintenant = datetime.now().strftime("%d/%m/%Y  •  %H:%M:%S")
            self.label_horloge.config(text=maintenant)
            self.root.after(1000, self.actualiser_horloge)
        except tk.TclError:
            return

    # =================================================
    # TABLEAU DE BORD
    # =================================================

    def creer_tableau_de_bord(self):

        cadre = tk.Frame(self.root, bg=FOND_SOMBRE)
        cadre.pack(fill="x", padx=16, pady=(10, 6))

        self.stat_total_hist = self.creer_carte_stat(
            cadre, "TOTAL HISTORIQUE", "0", "#1E3A5F"
        )
        self.stat_presents = self.creer_carte_stat(
            cadre, "VÉHICULE PRÉSENT", "0", ACCENT_VERT
        )
        self.stat_sortis = self.creer_carte_stat(
            cadre, "VÉHICULE SORTI", "0", ACCENT_ORANGE
        )
        self.stat_libres = self.creer_carte_stat(
            cadre, "PLACE LIBRE", str(CAPACITE_MAXIMALE), "#2B4C7E"
        )

    def creer_carte_stat(self, parent, titre, valeur, couleur):

        carte = tk.Frame(
            parent,
            bg=FOND_CARTE,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        carte.pack(side="left", expand=True, fill="x", padx=6)

        tk.Label(
            carte,
            text=titre,
            font=("Segoe UI", 9, "bold"),
            fg=TEXTE_MUTED,
            bg=FOND_CARTE
        ).pack(pady=(7, 1))

        label = tk.Label(
            carte,
            text=valeur,
            font=("Segoe UI", 19, "bold"),
            fg=couleur,
            bg=FOND_CARTE
        )
        label.pack(pady=(0, 7))

        return label

    # =================================================
    # CORPS PRINCIPAL : GAUCHE & DROITE + HISTORIQUE
    # =================================================

    def creer_corps_principal(self):

        corps = tk.Frame(self.root, bg=FOND_SOMBRE)
        corps.pack(fill="both", expand=True, padx=16, pady=(2, 12))

        corps.grid_columnconfigure(0, weight=1, minsize=380)
        corps.grid_columnconfigure(1, weight=2)
        corps.grid_rowconfigure(0, weight=1, minsize=500)
        corps.grid_rowconfigure(1, weight=0, minsize=215)

        gauche = tk.Frame(corps, bg=FOND_SOMBRE)
        gauche.grid(row=0, column=0, sticky="nsew", padx=(0, 12), pady=(0, 10))

        cadre_occup = tk.Frame(
            gauche,
            bg=FOND_CARTE,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        cadre_occup.pack(fill="x", pady=(0, 8))

        tk.Label(
            cadre_occup,
            text="OCCUPATION DE PARKING",
            font=("Segoe UI", 10, "bold"),
            fg="#1E3A5F",
            bg=FOND_CARTE
        ).pack(anchor="w", padx=14, pady=(8, 3))

        self.label_capacite_max = tk.Label(
            cadre_occup,
            text=f"Capacité maximale : {CAPACITE_MAXIMALE} places",
            font=("Segoe UI", 9),
            fg=TEXTE_CLAIR,
            bg=FOND_CARTE
        )
        self.label_capacite_max.pack(anchor="w", padx=14, pady=(0, 2))

        self.label_pourcentage = tk.Label(
            cadre_occup,
            text=f"Occupation : 0.0%  (0 / {CAPACITE_MAXIMALE})",
            font=("Segoe UI", 10, "bold"),
            fg="#2B4C7E",
            bg=FOND_CARTE
        )
        self.label_pourcentage.pack(anchor="w", padx=14, pady=(0, 6))

        self.barre_occupation = ttk.Progressbar(
            cadre_occup,
            style="Occupation.Horizontal.TProgressbar",
            orient="horizontal",
            mode="determinate",
            maximum=100,
            value=0
        )
        self.barre_occupation.pack(fill="x", padx=14, pady=(0, 10))

        cadre_gestion = tk.Frame(
            gauche,
            bg=FOND_CARTE,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        cadre_gestion.pack(fill="both", expand=True)

        tk.Label(
            cadre_gestion,
            text="GESTION MANUELLE ET RECHERCHE",
            font=("Segoe UI", 10, "bold"),
            fg="#1E3A5F",
            bg=FOND_CARTE
        ).pack(anchor="w", padx=14, pady=(8, 4))

        tk.Label(
            cadre_gestion,
            text="Matricule",
            font=("Segoe UI", 9, "bold"),
            fg=TEXTE_MUTED,
            bg=FOND_CARTE
        ).pack(anchor="w", padx=14)

        self.entree_matricule = tk.Entry(
            cadre_gestion,
            font=("Segoe UI", 10, "bold"),
            bg="#FFFFFF",
            fg="#0F172A",
            insertbackground="#0F172A",
            relief="flat",
            bd=0,
            highlightthickness=1.5,
            highlightbackground="#0F172A",
            highlightcolor="#0F172A",
            justify="center"
        )
        self.entree_matricule.pack(fill="x", padx=14, pady=(3, 6), ipady=5)

        self.creer_bouton(
            cadre_gestion,
            texte="ENREGISTRER ENTRÉE",
            bg=ACCENT_VERT,
            active_bg=ACCENT_VERT_ACTIF,
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            command=self.enregistrer_entree
        ).pack(fill="x", padx=14, pady=(0, 5))

        self.creer_bouton(
            cadre_gestion,
            texte="ENREGISTRER SORTIE",
            bg=ACCENT_ORANGE,
            active_bg=ACCENT_ORANGE_ACTIF,
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            command=self.enregistrer_sortie
        ).pack(fill="x", padx=14, pady=(0, 5))

        self.creer_bouton(
            cadre_gestion,
            texte="DÉTECTER UNE IMAGE",
            bg="#1E3A5F",
            fg=BLANC,
            active_bg="#162C48",
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            command=self.detecter_image_automatique
        ).pack(fill="x", padx=14, pady=(0, 8))

        tk.Frame(cadre_gestion, bg=BORDURE_SOMBRE, height=1).pack(fill="x", padx=14, pady=(0, 8))

        tk.Label(
            cadre_gestion,
            text="Recherche matricule",
            font=("Segoe UI", 9, "bold"),
            fg="#1E3A5F",
            bg=FOND_CARTE
        ).pack(anchor="w", padx=14)

        self.entree_recherche = tk.Entry(
            cadre_gestion,
            font=("Segoe UI", 10, "bold"),
            bg="#FFFFFF",
            fg="#0F172A",
            insertbackground="#0F172A",
            relief="flat",
            bd=0,
            highlightthickness=1.5,
            highlightbackground="#0F172A",
            highlightcolor="#0F172A",
            justify="center"
        )
        self.entree_recherche.pack(fill="x", padx=14, pady=(4, 6), ipady=5)
        self.entree_recherche.bind("<Return>", lambda event: self.rechercher_matricule())
        self.entree_recherche.bind("<KeyRelease>", lambda event: self.rechercher_matricule(silencieux=True))

        cadre_result_rech = tk.Frame(
            cadre_gestion,
            bg="#FFFFFF",
            highlightbackground="#0F172A",
            highlightthickness=1.5
        )
        cadre_result_rech.pack(fill="x", padx=14, pady=(0, 7))

        self.label_resultat_recherche = tk.Label(
            cadre_result_rech,
            text="Saisissez un matricule puis cliquez sur AFFICHER",
            font=("Segoe UI", 8, "bold"),
            fg="#0F172A",
            bg="#FFFFFF",
            pady=5,
            padx=8
        )
        self.label_resultat_recherche.pack(fill="x")

        ligne_rech = tk.Frame(cadre_gestion, bg=FOND_CARTE)
        ligne_rech.pack(fill="x", padx=14, pady=(0, 10))

        self.creer_bouton(
            ligne_rech,
            texte="AFFICHER",
            bg="#2B4C7E",
            fg=BLANC,
            active_bg="#1E3A5F",
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            command=self.rechercher_matricule
        ).pack(side="left", expand=True, fill="x", padx=(0, 5))

        self.creer_bouton(
            ligne_rech,
            texte="TOUT AFFICHER",
            bg="#64748B",
            fg=BLANC,
            active_bg="#475569",
            police=("Segoe UI", 9, "bold"),
            ipady=6,
            command=self.reinitialiser_recherche
        ).pack(side="left", expand=True, fill="x", padx=(5, 0))

        droite = tk.Frame(
            corps,
            bg=FOND_CARTE,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        droite.grid(row=0, column=1, sticky="nsew", pady=(0, 10))

        droite.grid_rowconfigure(2, weight=1)
        droite.grid_columnconfigure(0, weight=1)

        tk.Label(
            droite,
            text="CAMÉRA EN DIRECT   •   VOITURE : VERT   •   PLAQUE : ROUGE",
            font=("Segoe UI", 10, "bold"),
            fg="#1E3A5F",
            bg=FOND_CARTE
        ).grid(row=0, column=0, sticky="w", padx=16, pady=(10, 4))

        self.label_detection = tk.Label(
            droite,
            text="Caméra arrêtée — En attente",
            font=("Segoe UI", 10, "bold"),
            fg=BLANC,
            bg="#2B4C7E",
            padx=12,
            pady=5
        )
        self.label_detection.grid(row=1, column=0, sticky="ew", padx=16, pady=(0, 8))

        cadre_cam_fixe = tk.Frame(
            droite,
            bg=FOND_CAM,
            height=330,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        cadre_cam_fixe.grid(row=2, column=0, sticky="nsew", padx=16, pady=(0, 10))
        cadre_cam_fixe.grid_propagate(False)
        cadre_cam_fixe.grid_rowconfigure(0, weight=1)
        cadre_cam_fixe.grid_columnconfigure(0, weight=1)

        self.zone_camera = tk.Label(
            cadre_cam_fixe,
            text="CAMÉRA ARRÊTÉE\n\nCliquez sur Démarrer la caméra",
            font=("Segoe UI", 13, "bold"),
            fg="#CBD5E1",
            bg=FOND_CAM
        )
        self.zone_camera.grid(row=0, column=0, sticky="nsew")

        barre_cam = tk.Frame(droite, bg=FOND_CARTE)
        barre_cam.grid(row=3, column=0, sticky="ew", padx=16, pady=(0, 12))

        self.creer_bouton(
            barre_cam,
            texte="DÉMARRER LA CAMÉRA",
            bg=ACCENT_VERT,
            active_bg=ACCENT_VERT_ACTIF,
            police=("Segoe UI", 9, "bold"),
            ipady=7,
            command=self.ouvrir_camera
        ).pack(side="left", expand=True, fill="x", padx=(0, 6))

        self.creer_bouton(
            barre_cam,
            texte="ARRÊTER LA CAMÉRA",
            bg=ACCENT_ROUGE,
            active_bg=ACCENT_ROUGE_ACTIF,
            police=("Segoe UI", 9, "bold"),
            ipady=7,
            command=self.arreter_camera
        ).pack(side="left", expand=True, fill="x", padx=6)

        self.creer_bouton(
            barre_cam,
            texte="CAPTURER",
            bg="#1E3A5F",
            fg=BLANC,
            active_bg="#162C48",
            police=("Segoe UI", 9, "bold"),
            ipady=7,
            command=self.capturer_image
        ).pack(side="left", expand=True, fill="x", padx=(6, 0))

        cadre_hist = tk.Frame(
            corps,
            bg=FOND_CARTE,
            highlightbackground=BORDURE_SOMBRE,
            highlightthickness=1
        )
        cadre_hist.grid(row=1, column=0, columnspan=2, sticky="nsew")

        tk.Label(
            cadre_hist,
            text="HISTORIQUE VÉHICULE",
            font=("Segoe UI", 10, "bold"),
            fg="#1E3A5F",
            bg=FOND_CARTE
        ).pack(anchor="w", padx=16, pady=(8, 4))

        colonnes = (
            "id",
            "matricule",
            "date_entree",
            "date_sortie",
            "duree_min",
            "statut"
        )

        self.tableau = ttk.Treeview(
            cadre_hist,
            columns=colonnes,
            show="headings",
            height=6
        )

        titres = {
            "id": "ID",
            "matricule": "MATRICULE",
            "date_entree": "DATE ENTRÉE",
            "date_sortie": "DATE SORTIE",
            "duree_min": "DURÉE (MIN)",
            "statut": "STATUT"
        }

        largeurs = {
            "id": 80,
            "matricule": 170,
            "date_entree": 195,
            "date_sortie": 195,
            "duree_min": 140,
            "statut": 140
        }

        for col in colonnes:
            self.tableau.heading(col, text=titres[col])
            self.tableau.column(col, width=largeurs[col], anchor="center")

        self.tableau.pack(fill="both", expand=True, padx=16, pady=(0, 10))

    # =================================================
    # DÉTECTEUR : FORMATAGE, EXTRACTION & DESSIN
    # =================================================

    def formater_matricule(self, texte_brut):
        """
        Nettoie et formate automatiquement le matricule (ex: 490 STU 9438 ou 99 TU 7186).
        """
        if not texte_brut:
            return ""
        brut = re.sub(r"[^A-Z0-9]", "", str(texte_brut).upper())
        if not brut:
            return ""

        match = re.match(r"^(\d{1,4})([A-Z]{2,4})(\d{1,5})$", brut)
        if match:
            return f"{match.group(1)} {match.group(2)} {match.group(3)}"

        propre = re.sub(r"\s+", " ", re.sub(r"[^A-Z0-9\s\-]", "", str(texte_brut).upper())).strip()
        return propre

    def formater_texte_detection(self, matricule=""):
        base = "Caméra active — Recherche véhicule et plaque..."
        mat = self.formater_matricule(matricule)
        if mat:
            return f"{base}   {mat}"
        return base

    def ecrire_matricule_automatiquement(self, matricule, image_source=None, zone_plaque_rect=None):
        """
        Écrit automatiquement le matricule détecté dans le champ Matricule
        et à côté de 'Recherche véhicule et plaque...'.
        """
        mat = self.formater_matricule(matricule)
        if not mat:
            return

        maintenant = time.monotonic()
        if mat == self.derniere_plaque and (maintenant - self.dernier_temps_plaque) < self.delai_cooldown:
            return

        self.derniere_plaque = mat
        self.dernier_temps_plaque = maintenant

        if zone_plaque_rect is not None and image_source is not None and image_source.size > 0:
            h, w = image_source.shape[:2]
            px1, py1, px2, py2 = zone_plaque_rect
            px1, py1 = max(0, px1), max(0, py1)
            px2, py2 = min(w, px2), min(h, py2)
            if px2 > px1 and py2 > py1:
                self.derniere_zone_plaque = image_source[py1:py2, px1:px2].copy()

        # كتابة الماتريكول أوتوماتيكياً في خانة Matricule
        self.entree_matricule.delete(0, tk.END)
        self.entree_matricule.insert(0, mat)

        # كتابة الماتريكول أوتوماتيكياً بجنب Recherche véhicule et plaque...
        self.label_detection.config(
            text=self.formater_texte_detection(mat),
            bg=ACCENT_VERT,
            fg=BLANC
        )

    def extraire_matricule_depuis_image(
        self,
        image,
        resultat_detecter=None,
        chemin_image=None,
        zone_plaque_rect=None
    ):
        # 1. إذا كانت detecter() رجّعت نص البلاك مباشرة
        if isinstance(resultat_detecter, tuple) and len(resultat_detecter) >= 2 and resultat_detecter[1]:
            val = str(resultat_detecter[1]).strip().upper()
            if val and "NON LUE" not in val and "INCONNU" not in val and "AUCUNE" not in val:
                return self.formater_matricule(val)

        # 2. قراءة OCR من منطقة البلاك المكتشفة
        if TESSERACT_DISPO and image is not None and image.size > 0:
            try:
                h, w = image.shape[:2]

                if zone_plaque_rect is not None:
                    px1, py1, px2, py2 = zone_plaque_rect
                    px1, py1 = max(0, px1), max(0, py1)
                    px2, py2 = min(w, px2), min(h, py2)
                    zone_plaque = image[py1:py2, px1:px2]
                else:
                    zone_plaque = image[int(h * 0.55):int(h * 0.90), int(w * 0.20):int(w * 0.80)]

                if zone_plaque is not None and zone_plaque.size > 0:
                    gris = cv2.cvtColor(zone_plaque, cv2.COLOR_BGR2GRAY)
                    gris = cv2.resize(gris, None, fx=2.5, fy=2.5, interpolation=cv2.INTER_CUBIC)
                    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
                    gris = clahe.apply(gris)

                    texte = pytesseract.image_to_string(
                        gris,
                        config="--psm 7 -c tessedit_char_whitelist=ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-"
                    )
                    nettoye = self.formater_matricule(texte)
                    if len(re.sub(r"\s+", "", nettoye)) >= 4:
                        return nettoye
            except Exception:
                pass

        # 3. اسم الملف إذا كان يمثل matricule (مثال: 490STU9438.jpg)
        if chemin_image:
            nom_base = os.path.splitext(os.path.basename(chemin_image))[0].upper()
            nom_clean = re.sub(r"[^A-Z0-9]", "", nom_base)
            if nom_clean and nom_clean not in ("IMAGES", "IMAGE", "CAPTURE", "TEST"):
                return self.formater_matricule(nom_clean[:14])

        return ""

    def dessiner_cadres_detection(self, image, resultat_detecter, texte_plaque=""):
        """
        Retourne (image_annotee, zone_plaque_rect).
        Dessine la voiture en VERT et la plaque en ROUGE avec le matricule.
        """
        zone_plaque_rect = None

        if isinstance(resultat_detecter, tuple) and len(resultat_detecter) >= 1:
            img_retour = resultat_detecter[0]
            if isinstance(img_retour, tuple) and len(img_retour) >= 1:
                img_retour = img_retour[0]
            if img_retour is not None and hasattr(img_retour, "shape"):
                return img_retour, zone_plaque_rect

        annotee = image.copy()
        h, w = annotee.shape[:2]
        gris = cv2.cvtColor(annotee, cv2.COLOR_BGR2GRAY)

        voiture_trouvee = False
        vx1, vy1, vx2, vy2 = int(w * 0.10), int(h * 0.15), int(w * 0.90), int(h * 0.90)

        cascade_voiture_path = os.path.join(cv2.data.haarcascades, "haarcascade_car.xml")
        if os.path.exists(cascade_voiture_path):
            cascade_voiture = cv2.CascadeClassifier(cascade_voiture_path)
            voitures = cascade_voiture.detectMultiScale(
                gris,
                scaleFactor=1.1,
                minNeighbors=3,
                minSize=(max(60, w // 6), max(60, h // 6))
            )
            if len(voitures) > 0:
                x, y, cw, ch = max(voitures, key=lambda r: r[2] * r[3])
                vx1, vy1, vx2, vy2 = x, y, x + cw, y + ch
                voiture_trouvee = True

        # إطار الكرهبة باللون الأخضر
        cv2.rectangle(annotee, (vx1, vy1), (vx2, vy2), (0, 180, 0), 3)
        cv2.putText(
            annotee,
            "VEHICULE" if voiture_trouvee else "ZONE VEHICULE",
            (vx1, max(vy1 - 10, 20)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 180, 0),
            2
        )

        # البحث عن البلاك داخل منطقة الكرهبة
        zone_voiture_gris = gris[vy1:vy2, vx1:vx2]
        vh, vw = zone_voiture_gris.shape[:2]

        if vh > 20 and vw > 40:
            plaque_trouvee = False
            cascade_plaque_path = os.path.join(
                cv2.data.haarcascades,
                "haarcascade_russian_plate_number.xml"
            )
            if os.path.exists(cascade_plaque_path):
                cascade_plaque = cv2.CascadeClassifier(cascade_plaque_path)
                plaques = cascade_plaque.detectMultiScale(
                    zone_voiture_gris,
                    scaleFactor=1.1,
                    minNeighbors=3,
                    minSize=(40, 15)
                )
                if len(plaques) > 0:
                    px, py, pw, ph = max(plaques, key=lambda r: r[2] * r[3])
                    px1, py1 = vx1 + px, vy1 + py
                    px2, py2 = px1 + pw, py1 + ph
                    zone_plaque_rect = (px1, py1, px2, py2)
                    plaque_trouvee = True

            if not plaque_trouvee:
                px1 = vx1 + int(vw * 0.25)
                px2 = vx1 + int(vw * 0.75)
                py1 = vy1 + int(vh * 0.62)
                py2 = vy1 + int(vh * 0.88)
                zone_plaque_rect = (px1, py1, px2, py2)

            if zone_plaque_rect is not None:
                px1, py1, px2, py2 = zone_plaque_rect
                cv2.rectangle(annotee, (px1, py1), (px2, py2), (0, 0, 220), 3)
                titre_plaque = f"PLAQUE : {texte_plaque}" if texte_plaque else "PLAQUE"
                cv2.putText(
                    annotee,
                    titre_plaque,
                    (px1, max(py1 - 8, 18)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.6,
                    (0, 0, 220),
                    2
                )

        return annotee, zone_plaque_rect

    # =================================================
    # AFFICHAGE IMAGE DANS LA ZONE CAMÉRA
    # =================================================

    def afficher_image_zone_camera(self, image_bgr):
        if image_bgr is None or image_bgr.size == 0:
            return

        self.derniere_image = image_bgr.copy()
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        pil_img = Image.fromarray(rgb)

        w_zone = max(self.zone_camera.winfo_width(), 400)
        h_zone = max(self.zone_camera.winfo_height(), 260)
        pil_img.thumbnail((w_zone - 16, h_zone - 16), Image.Resampling.LANCZOS)

        photo = ImageTk.PhotoImage(pil_img)
        self.zone_camera.config(image=photo, text="")
        self.photo_affichee = photo

    # =================================================
    # CAMÉRA & DÉTECTION TEMPS RÉEL
    # =================================================

    def ouvrir_camera(self):
        if self.camera_active:
            return

        self.camera = cv2.VideoCapture(0)
        if not self.camera.isOpened():
            self.camera = None
            messagebox.showerror("Caméra", "Impossible d'ouvrir la caméra.")
            return

        self.camera_active = True
        self.compteur_detection = 0
        self.label_detection.config(
            text=self.formater_texte_detection(self.derniere_plaque),
            bg="#1E3A5F",
            fg=BLANC
        )
        self.lire_camera()

    def lire_camera(self):
        if not self.camera_active or self.camera is None:
            return

        ok, frame = self.camera.read()
        if ok and frame is not None:
            self.image_originale = frame.copy()
            self.compteur_detection += 1

            if self.compteur_detection % 2 == 0:
                try:
                    res = detecter(frame)
                except Exception:
                    res = None

                _, zone_plaque_rect = self.dessiner_cadres_detection(frame, res)
                texte_plaque = self.extraire_matricule_depuis_image(
                    frame,
                    resultat_detecter=res,
                    zone_plaque_rect=zone_plaque_rect
                )

                if texte_plaque:
                    self.ecrire_matricule_automatiquement(
                        texte_plaque,
                        image_source=frame,
                        zone_plaque_rect=zone_plaque_rect
                    )

                image_affichee, _ = self.dessiner_cadres_detection(
                    frame,
                    res,
                    texte_plaque=texte_plaque or self.derniere_plaque
                )
            else:
                image_affichee, _ = self.dessiner_cadres_detection(
                    frame,
                    None,
                    texte_plaque=self.derniere_plaque
                )

            self.afficher_image_zone_camera(image_affichee)

        if self.camera_active:
            self.after_camera = self.root.after(30, self.lire_camera)

    def arreter_camera(self):
        self.camera_active = False
        if self.after_camera is not None:
            try:
                self.root.after_cancel(self.after_camera)
            except Exception:
                pass
            self.after_camera = None

        if self.camera is not None:
            try:
                self.camera.release()
            except Exception:
                pass
            self.camera = None

        if hasattr(self, "zone_camera") and self.zone_camera.winfo_exists():
            self.photo_affichee = None
            self.zone_camera.config(
                image="",
                text="CAMÉRA ARRÊTÉE\n\nCliquez sur Démarrer la caméra",
                fg="#CBD5E1",
                bg=FOND_CAM
            )

        if hasattr(self, "label_detection") and self.label_detection.winfo_exists():
            self.label_detection.config(
                text="Caméra arrêtée — En attente",
                bg="#2B4C7E",
                fg=BLANC
            )

    def capturer_image(self):
        image = self.image_originale if self.image_originale is not None else self.derniere_image
        if image is None or image.size == 0:
            messagebox.showwarning("Capture", "Aucune image disponible à capturer.")
            return

        chemin_capture = os.path.join(DOSSIER_PROJET, "capture_parking.jpg")
        cv2.imwrite(chemin_capture, image)
        self.derniere_capture = chemin_capture

        msg = f"Image enregistrée : {chemin_capture}"
        if self.derniere_zone_plaque is not None and self.derniere_zone_plaque.size > 0:
            chemin_plaque = os.path.join(DOSSIER_PROJET, "capture_plaque.jpg")
            cv2.imwrite(chemin_plaque, self.derniere_zone_plaque)
            msg += f"\nPlaque enregistrée : {chemin_plaque}"

        messagebox.showinfo("Capture", msg)

    def detecter_image_automatique(self):
        chemin = filedialog.askopenfilename(
            title="Choisir une image de véhicule",
            filetypes=[
                ("Images", "*.jpg *.jpeg *.png *.bmp *.webp"),
                ("Tous les fichiers", "*.*")
            ]
        )
        if not chemin:
            return

        image = cv2.imread(chemin)
        if image is None or image.size == 0:
            messagebox.showerror("Erreur", "Impossible de lire l'image sélectionnée.")
            return

        self.image_originale = image.copy()

        try:
            res = detecter(image)
        except Exception:
            res = None

        _, zone_plaque_rect = self.dessiner_cadres_detection(image, res)

        texte_plaque = self.extraire_matricule_depuis_image(
            image,
            resultat_detecter=res,
            chemin_image=chemin,
            zone_plaque_rect=zone_plaque_rect
        )

        annotee, _ = self.dessiner_cadres_detection(image, res, texte_plaque=texte_plaque)
        self.afficher_image_zone_camera(annotee)

        if texte_plaque:
            self.dernier_temps_plaque = 0.0
            self.ecrire_matricule_automatiquement(
                texte_plaque,
                image_source=image,
                zone_plaque_rect=zone_plaque_rect
            )
        else:
            self.label_detection.config(
                text=self.formater_texte_detection(),
                bg=ACCENT_ORANGE,
                fg=BLANC
            )

    # =================================================
    # GESTION ENTRÉE / SORTIE / RECHERCHE / HISTORIQUE
    # =================================================

    def enregistrer_entree(self):
        matricule = self.formater_matricule(self.entree_matricule.get())
        if not matricule:
            messagebox.showwarning("Entrée", "Veuillez saisir ou détecter un matricule.")
            return

        try:
            if hasattr(db_module, "enregistrer_entree"):
                res = db_module.enregistrer_entree(matricule)
            else:
                messagebox.showerror("Erreur", "Fonction enregistrer_entree introuvable dans database.py.")
                return

            if res is False:
                messagebox.showwarning("Entrée", "Impossible d'enregistrer l'entrée (parking plein ou véhicule déjà présent).")
                return

            self.actualiser_donnees()
            messagebox.showinfo("Entrée", f"Entrée enregistrée pour {matricule}.")
        except Exception as e:
            messagebox.showerror("Erreur", str(e))

    def enregistrer_sortie(self):
        matricule = self.formater_matricule(self.entree_matricule.get())
        if not matricule:
            messagebox.showwarning("Sortie", "Veuillez saisir ou détecter un matricule.")
            return

        try:
            if hasattr(db_module, "enregistrer_sortie"):
                res = db_module.enregistrer_sortie(matricule)
            else:
                messagebox.showerror("Erreur", "Fonction enregistrer_sortie introuvable dans database.py.")
                return

            if res is False:
                messagebox.showwarning("Sortie", "Impossible d'enregistrer la sortie (véhicule non présent).")
                return

            self.actualiser_donnees()
            messagebox.showinfo("Sortie", f"Sortie enregistrée pour {matricule}.")
        except Exception as e:
            messagebox.showerror("Erreur", str(e))

    def rechercher_matricule(self, silencieux=False):
        terme = self.entree_recherche.get().strip().upper()
        if not terme:
            if not silencieux:
                self.reinitialiser_recherche()
            return

        lignes_filtrees = [
            l for l in self.toutes_les_lignes
            if len(l) > 1 and terme in str(l[1]).upper()
        ]
        self._remplir_tableau(lignes_filtrees)

        if lignes_filtrees:
            self.label_resultat_recherche.config(
                text=f"{len(lignes_filtrees)} enregistrement(s) trouvé(s) pour « {terme} »",
                fg=ACCENT_VERT
            )
        else:
            self.label_resultat_recherche.config(
                text=f"Aucun véhicule trouvé pour « {terme} »",
                fg=ACCENT_ROUGE
            )

    def reinitialiser_recherche(self):
        self.entree_recherche.delete(0, tk.END)
        self._remplir_tableau(self.toutes_les_lignes)
        self.label_resultat_recherche.config(
            text="Saisissez un matricule puis cliquez sur AFFICHER",
            fg="#0F172A"
        )

    def _remplir_tableau(self, lignes):
        for item in self.tableau.get_children():
            self.tableau.delete(item)

        for ligne in lignes:
            valeurs = list(ligne[:6])
            while len(valeurs) < 6:
                valeurs.append("")
            self.tableau.insert("", "end", values=valeurs)

    def actualiser_donnees(self):
        try:
            historique = obtenir_historique() or []
        except Exception:
            historique = []

        self.toutes_les_lignes = list(historique)
        self._remplir_tableau(self.toutes_les_lignes)

        try:
            stats = obtenir_statistiques()
        except Exception:
            stats = None

        total_hist = len(self.toutes_les_lignes)
        presents = sum(1 for l in self.toutes_les_lignes if len(l) > 5 and str(l[5]).upper() == "PRESENT")
        sortis = sum(1 for l in self.toutes_les_lignes if len(l) > 5 and str(l[5]).upper() == "SORTI")

        if isinstance(stats, dict):
            total_hist = stats.get("total", total_hist)
            presents = stats.get("presents", presents)
            sortis = stats.get("sortis", sortis)
        elif isinstance(stats, (list, tuple)) and len(stats) >= 3:
            total_hist, presents, sortis = stats[0], stats[1], stats[2]

        libres = max(0, CAPACITE_MAXIMALE - int(presents or 0))
        pct = min(100.0, (int(presents or 0) / CAPACITE_MAXIMALE) * 100.0) if CAPACITE_MAXIMALE > 0 else 0.0

        self.stat_total_hist.config(text=str(total_hist))
        self.stat_presents.config(text=str(presents))
        self.stat_sortis.config(text=str(sortis))
        self.stat_libres.config(text=str(libres))

        self.label_pourcentage.config(
            text=f"Occupation : {pct:.1f}%  ({presents} / {CAPACITE_MAXIMALE})"
        )
        self.barre_occupation["value"] = pct


# =====================================================
# LANCEMENT
# =====================================================

if __name__ == "__main__":
    fenetre = tk.Tk()
    app = ApplicationParking(fenetre)
    fenetre.mainloop()