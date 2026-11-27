
import os
import re
import cv2
import time
import queue
import sqlite3
import threading
import tkinter as tk

from tkinter import ttk, messagebox, filedialog
from PIL import Image, ImageTk
import pytesseract


# =====================================================
# CONFIGURATION
# =====================================================

CAPACITE_PARKING = 20

DOSSIER = os.path.dirname(os.path.abspath(__file__))
DATABASE = os.path.join(DOSSIER, "parking.db")

# Vérifier le chemin de Tesseract sur votre PC
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

camera = None
camera_active = False
image_camera = None
photo_camera = None

file_resultat = queue.Queue()
verrou = threading.Lock()

# =====================================================
# BASE DE DONNEES
# =====================================================

def connexion():
    return sqlite3.connect(DATABASE)


def creer_table():
    con = connexion()
    cur = con.cursor()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS vehicules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            matricule TEXT NOT NULL,
            date_entree TEXT NOT NULL,
            date_sortie TEXT,
            duree TEXT
        )
    """)

    con.commit()
    con.close()


def enregistrer_entree(matricule):
    con = connexion()
    cur = con.cursor()

    cur.execute("""
        SELECT id FROM vehicules
        WHERE matricule = ? AND date_sortie IS NULL
    """, (matricule,))

    if cur.fetchone():
        con.close()
        return False

    cur.execute("""
        INSERT INTO vehicules (matricule, date_entree)
        VALUES (?, datetime('now', 'localtime'))
    """, (matricule,))

    con.commit()
    con.close()
    return True


def enregistrer_sortie(matricule):
    con = connexion()
    cur = con.cursor()

    cur.execute("""
        SELECT id, date_entree FROM vehicules
        WHERE matricule = ? AND date_sortie IS NULL
        ORDER BY id DESC LIMIT 1
    """, (matricule,))

    resultat = cur.fetchone()

    if not resultat:
        con.close()
        return False

    identifiant, date_entree = resultat

    cur.execute("""
        UPDATE vehicules
        SET date_sortie = datetime('now', 'localtime'),
            duree = CAST(
                (julianday('now', 'localtime') -
                 julianday(date_entree)) * 24 * 60
                AS INTEGER
            ) || ' minutes'
        WHERE id = ?
    """, (identifiant,))

    con.commit()
    con.close()
    return True


def obtenir_statistiques():
    con = connexion()
    cur = con.cursor()

    cur.execute("SELECT COUNT(*) FROM vehicules")
    total = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM vehicules
        WHERE date_sortie IS NULL
    """)
    presents = cur.fetchone()[0]

    cur.execute("""
        SELECT COUNT(*) FROM vehicules
        WHERE date_sortie IS NOT NULL
    """)
    sortis = cur.fetchone()[0]

    con.close()

    libres = max(0, CAPACITE_PARKING - presents)

    return total, presents, sortis, libres


def obtenir_historique():
    con = connexion()
    cur = con.cursor()

    cur.execute("""
        SELECT id, matricule, date_entree, date_sortie, duree
        FROM vehicules
        ORDER BY id DESC
    """)

    donnees = cur.fetchall()
    con.close()
    return donnees


# =====================================================
# GESTION DE L'INTERFACE
# =====================================================

def actualiser_statistiques():
    total, presents, sortis, libres = obtenir_statistiques()

    var_total.set(str(total))
    var_presents.set(str(presents))
    var_sortis.set(str(sortis))
    var_libres.set(str(libres))


def actualiser_historique():
    for element in tableau.get_children():
        tableau.delete(element)

    for ligne in obtenir_historique():
        tableau.insert("", "end", values=ligne)

    actualiser_statistiques()


def afficher_message(message):
    messagebox.showinfo("Parking Intelligent", message)


# =====================================================
# FORMAT DE LA PLAQUE TUNISIENNE
# =====================================================

def nettoyer_matricule(texte):
    texte = texte.upper()
    chiffres = re.sub(r"\D", "", texte)

    if len(chiffres) < 5 or len(chiffres) > 7:
        return None

    gauche = chiffres[:-4]
    droite = chiffres[-4:]

    return gauche + " تونس " + droite


def demander_matricule():
    fenetre = tk.Toplevel(root)
    fenetre.title("Matricule")
    fenetre.geometry("350x170")
    fenetre.transient(root)
    fenetre.grab_set()

    tk.Label(
        fenetre,
        text="Saisir le numéro de matricule :",
        font=("Arial", 12, "bold")
    ).pack(pady=15)

    entree = tk.Entry(fenetre, font=("Arial", 14))
    entree.pack(pady=5)
    entree.focus()

    def valider():
        matricule = nettoyer_matricule(entree.get())

        if not matricule:
            messagebox.showerror(
                "Erreur",
                "Matricule invalide. Exemple : 1234567"
            )
            return

        if enregistrer_entree(matricule):
            actualiser_historique()
            messagebox.showinfo(
                "Succès",
                "Entrée enregistrée : " + matricule
            )
        else:
            messagebox.showwarning(
                "Attention",
                "Ce véhicule est déjà dans le parking."
            )

        fenetre.destroy()

    tk.Button(
        fenetre,
        text="Enregistrer",
        command=valider,
        bg="#218838",
        fg="white",
        font=("Arial", 11, "bold")
    ).pack(pady=10)


def sortie_manuelle():
    fenetre = tk.Toplevel(root)
    fenetre.title("Sortie véhicule")
    fenetre.geometry("350x170")
    fenetre.transient(root)
    fenetre.grab_set()

    tk.Label(
        fenetre,
        text="Saisir le matricule :",
        font=("Arial", 12, "bold")
    ).pack(pady=15)

    entree = tk.Entry(fenetre, font=("Arial", 14))
    entree.pack(pady=5)

    def valider():
        matricule = nettoyer_matricule(entree.get())

        if not matricule:
            messagebox.showerror("Erreur", "Matricule invalide.")
            return

        if enregistrer_sortie(matricule):
            actualiser_historique()
            messagebox.showinfo(
                "Succès",
                "Sortie enregistrée : " + matricule
            )
        else:
            messagebox.showwarning(
                "Attention",
                "Véhicule introuvable dans le parking."
            )

        fenetre.destroy()

    tk.Button(
        fenetre,
        text="Enregistrer la sortie",
        command=valider,
        bg="#C0392B",
        fg="white",
        font=("Arial", 11, "bold")
    ).pack(pady=10)


# =====================================================
# TRAITEMENT D'IMAGE
# =====================================================

def extraire_texte(image):
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    gris = cv2.resize(
        gris,
        None,
        fx=2,
        fy=2,
        interpolation=cv2.INTER_CUBIC
    )

    gris = cv2.GaussianBlur(gris, (3, 3), 0)

    _, seuil = cv2.threshold(
        gris,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    config = "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789"

    texte = pytesseract.image_to_string(
        seuil,
        config=config
    )

    return texte


def analyser_image(image):
    gris = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)

    # Affichage de l'image originale et en niveaux de gris
    cv2.imshow("Image originale", image)
    cv2.imshow("Niveaux de gris", gris)
    cv2.waitKey(0)
    cv2.destroyAllWindows()

    texte = extraire_texte(image)
    matricule = nettoyer_matricule(texte)

    return matricule


def detecter_image():
    chemin = filedialog.askopenfilename(
        title="Choisir une image",
        filetypes=[
            ("Images", "*.jpg *.jpeg *.png *.bmp"),
            ("Tous les fichiers", "*.*")
        ]
    )

    if not chemin:
        return

    image = cv2.imread(chemin)

    if image is None:
        messagebox.showerror(
            "Erreur",
            "Impossible de lire cette image."
        )
        return

    try:
        matricule = analyser_image(image)

        if matricule:
            choix = messagebox.askyesnocancel(
                "Matricule détecté",
                "Matricule : " + matricule +
                "\n\nOui : enregistrer une entrée" +
                "\nNon : enregistrer une sortie" +
                "\nAnnuler : ne rien faire"
            )

            if choix is True:
                if enregistrer_entree(matricule):
                    messagebox.showinfo(
                        "Succès",
                        "Entrée enregistrée."
                    )
                else:
                    messagebox.showwarning(
                        "Attention",
                        "Véhicule déjà présent."
                    )

            elif choix is False:
                if enregistrer_sortie(matricule):
                    messagebox.showinfo(
                        "Succès",
                        "Sortie enregistrée."
                    )
                else:
                    messagebox.showwarning(
                        "Attention",
                        "Véhicule introuvable."
                    )

            actualiser_historique()

        else:
            messagebox.showwarning(
                "Résultat",
                "Aucun matricule reconnu.\n"
                "Essayez une image plus claire."
            )

    except Exception as erreur:
        messagebox.showerror(
            "Erreur OCR",
            str(erreur)
        )


# =====================================================
# CAMERA
# =====================================================

def demarrer_camera():
    global camera, camera_active

    if camera_active:
        return

    camera = cv2.VideoCapture(0, cv2.CAP_DSHOW)

    if not camera.isOpened():
        camera.release()
        camera = None

        messagebox.showerror(
            "Erreur",
            "Impossible d'ouvrir la caméra."
        )
        return

    camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    camera_active = True
    bouton_camera.config(state="disabled")
    bouton_arreter.config(state="normal")

    actualiser_camera()


def actualiser_camera():
    global image_camera, photo_camera

    if not camera_active or camera is None:
        return

    succes, frame = camera.read()

    if succes:
        image_camera = frame.copy()

        hauteur, largeur = frame.shape[:2]
        frame = cv2.resize(frame, (700, 380))

        frame_rgb = cv2.cvtColor(
            frame,
            cv2.COLOR_BGR2RGB
        )

        image_pil = Image.fromarray(frame_rgb)
        photo_camera = ImageTk.PhotoImage(image_pil)

        label_camera.config(image=photo_camera, text="")

    root.after(30, actualiser_camera)


def arreter_camera():
    global camera, camera_active

    camera_active = False

    if camera is not None:
        camera.release()
        camera = None

    label_camera.config(
        image="",
        text="Caméra arrêtée",
        bg="#DDE3EA"
    )

    label_camera.image = None

    bouton_camera.config(state="normal")
    bouton_arreter.config(state="disabled")


def capturer_image():
    if image_camera is None:
        messagebox.showwarning(
            "Attention",
            "Démarrez la caméra avant de capturer."
        )
        return

    chemin = os.path.join(DOSSIER, "capture_plaque.jpg")

    if cv2.imwrite(chemin, image_camera):
        messagebox.showinfo(
            "Capture",
            "Image enregistrée : " + chemin
        )
    else:
        messagebox.showerror(
            "Erreur",
            "Impossible d'enregistrer l'image."
        )


# =====================================================
# FERMETURE
# =====================================================

def fermer_application():
    arreter_camera()
    root.destroy()


# =====================================================
# CREATION DE LA BASE
# =====================================================

creer_table()


# =====================================================
# INTERFACE GRAPHIQUE
# =====================================================

root = tk.Tk()
root.title("Parking Intelligent")
root.geometry("1250x850")
root.minsize(1000, 700)
root.configure(bg="#F1F4F8")

BLEU = "#17365D"
VERT = "#229954"
ROUGE = "#C0392B"
BLANC = "#FFFFFF"


# =====================================================
# STYLE
# =====================================================

style = ttk.Style()
style.theme_use("clam")

style.configure(
    "Treeview",
    font=("Arial", 10),
    rowheight=28,
    background="white",
    fieldbackground="white"
)

style.configure(
    "Treeview.Heading",
    font=("Arial", 10, "bold"),
    background=BLEU,
    foreground="white"
)


# =====================================================
# HEADER
# =====================================================

header = tk.Frame(root, bg=BLEU, height=75)
header.pack(fill="x")

tk.Label(
    header,
    text="PARKING INTELLIGENT",
    font=("Arial", 24, "bold"),
    bg=BLEU,
    fg="white"
).pack(pady=18)


# =====================================================
# CARTES STATISTIQUES
# =====================================================

frame_stats = tk.Frame(root, bg="#F1F4F8")
frame_stats.pack(fill="x", padx=15, pady=15)

var_total = tk.StringVar()
var_presents = tk.StringVar()
var_sortis = tk.StringVar()
var_libres = tk.StringVar()


def carte_statistique(parent, titre, variable, couleur):
    cadre = tk.Frame(
        parent,
        bg="white",
        bd=1,
        relief="solid"
    )

    cadre.pack(
        side="left",
        expand=True,
        fill="both",
        padx=6
    )

    tk.Label(
        cadre,
        text=titre,
        font=("Arial", 11, "bold"),
        bg="white",
        fg="#555555"
    ).pack(pady=(12, 5))

    tk.Label(
        cadre,
        textvariable=variable,
        font=("Arial", 25, "bold"),
        bg="white",
        fg=couleur
    ).pack(pady=(0, 12))


carte_statistique(
    frame_stats, "TOTAL", var_total, BLEU
)

carte_statistique(
    frame_stats, "PRÉSENTS", var_presents, VERT
)

carte_statistique(
    frame_stats, "SORTIS", var_sortis, ROUGE
)

carte_statistique(
    frame_stats, "PLACES LIBRES", var_libres, BLEU
)


# =====================================================
# PARTIE PRINCIPALE
# =====================================================

principal = tk.Frame(root, bg="#F1F4F8")
principal.pack(
    fill="both",
    expand=True,
    padx=15,
    pady=5
)


# =====================================================
# CAMERA
# =====================================================

frame_camera = tk.LabelFrame(
    principal,
    text="SURVEILLANCE DU PARKING",
    font=("Arial", 13, "bold"),
    bg="white",
    fg=BLEU,
    padx=10,
    pady=10
)

frame_camera.pack(
    side="left",
    fill="both",
    expand=True,
    padx=5
)

label_camera = tk.Label(
    frame_camera,
    text="Caméra arrêtée",
    font=("Arial", 16),
    bg="#DDE3EA",
    fg="#333333",
    width=65,
    height=18
)

label_camera.pack(
    fill="both",
    expand=True,
    pady=10
)


# =====================================================
# BOUTONS CAMERA
# =====================================================

frame_boutons_camera = tk.Frame(
    frame_camera,
    bg="white"
)

frame_boutons_camera.pack(pady=8)

bouton_camera = tk.Button(
    frame_boutons_camera,
    text="Démarrer caméra",
    command=demarrer_camera,
    bg=VERT,
    fg="white",
    font=("Arial", 11, "bold"),
    width=18
)

bouton_camera.pack(side="left", padx=5)

bouton_arreter = tk.Button(
    frame_boutons_camera,
    text="Arrêter caméra",
    command=arreter_camera,
    bg=ROUGE,
    fg="white",
    font=("Arial", 11, "bold"),
    width=18,
    state="disabled"
)

bouton_arreter.pack(side="left", padx=5)

tk.Button(
    frame_camera,
    text="Capturer une image",
    command=capturer_image,
    bg=BLEU,
    fg="white",
    font=("Arial", 11, "bold"),
    width=25
).pack(pady=5)


# =====================================================
# GESTION
# =====================================================

frame_gestion = tk.LabelFrame(
    principal,
    text="GESTION",
    font=("Arial", 13, "bold"),
    bg="white",
    fg=BLEU,
    padx=15,
    pady=15
)

frame_gestion.pack(
    side="right",
    fill="y",
    padx=5
)


def bouton_gestion(parent, texte, fonction, couleur):
    tk.Button(
        parent,
        text=texte,
        command=fonction,
        bg=couleur,
        fg="white",
        font=("Arial", 11, "bold"),
        width=24,
        height=2,
        cursor="hand2"
    ).pack(pady=8)


bouton_gestion(
    frame_gestion,
    "Détecter une image",
    detecter_image,
    BLEU
)

bouton_gestion(
    frame_gestion,
    "Enregistrer une entrée",
    demander_matricule,
    VERT
)

bouton_gestion(
    frame_gestion,
    "Enregistrer une sortie",
    sortie_manuelle,
    ROUGE
)


# =====================================================
# HISTORIQUE
# =====================================================

frame_historique = tk.LabelFrame(
    root,
    text="HISTORIQUE DES VÉHICULES",
    font=("Arial", 13, "bold"),
    bg="white",
    fg=BLEU,
    padx=10,
    pady=10
)

frame_historique.pack(
    fill="both",
    expand=True,
    padx=20,
    pady=10
)

colonnes = (
    "ID",
    "Matricule",
    "Date entrée",
    "Date sortie",
    "Durée"
)

tableau = ttk.Treeview(
    frame_historique,
    columns=colonnes,
    show="headings",
    height=7
)

for colonne in colonnes:
    tableau.heading(colonne, text=colonne)
    tableau.column(
        colonne,
        width=180,
        anchor="center"
    )

tableau.pack(
    fill="both",
    expand=True
)


# =====================================================
# ACTUALISATION ET LANCEMENT
# =====================================================

actualiser_historique()

root.protocol(
    "WM_DELETE_WINDOW",
    fermer_application
)

root.mainloop()
