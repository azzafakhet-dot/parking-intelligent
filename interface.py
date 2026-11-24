
import os
import re
import time
import queue
import sqlite3
import threading
import tkinter as tk
from tkinter import ttk, messagebox
from datetime import datetime

import cv2
import pytesseract
from PIL import Image, ImageTk
from ultralytics import YOLO


# =========================================================
# CONFIGURATION
# =========================================================

CAPACITE_PARKING = 20

DOSSIER_PROJET = os.path.dirname(os.path.abspath(__file__))
CHEMIN_BD = os.path.join(DOSSIER_PROJET, "parking.db")
CHEMIN_MODELE = os.path.join(DOSSIER_PROJET, "yolo11n.pt")
CHEMIN_CAPTURE = os.path.join(DOSSIER_PROJET, "capture_plaque.jpg")

LARGEUR_CAMERA = 700
HAUTEUR_CAMERA = 320

NB_CONFIRMATIONS = 4
DELAI_DEVERROUILLAGE = 10
CONFIANCE_MIN_OCR = 45

pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

os.chdir(DOSSIER_PROJET)


# =========================================================
# VARIABLES GLOBALES
# =========================================================

camera = None
modele = None
camera_active = False

verrou = threading.Lock()
derniere_frame = None
detections = []
erreur_detection = ""

file_matricules = queue.Queue()
file_resultat_image = queue.Queue()

thread_camera = None
thread_detection = None

matricules_verrouilles = set()
derniere_vue_matricule = {}
compteur_vu = {}

capture_disponible = False
detection_image_en_cours = False
photo_apercu = None


# =========================================================
# BASE DE DONNEES SQLITE
# =========================================================

def connecter():
    return sqlite3.connect(CHEMIN_BD, timeout=10)


def creer_table_locale():
    conn = connecter()

    try:
        cur = conn.cursor()

        cur.execute("""
            CREATE TABLE IF NOT EXISTS vehicules (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                matricule TEXT NOT NULL,
                date_entree TEXT NOT NULL,
                date_sortie TEXT,
                duree REAL
            )
        """)

        conn.commit()

    finally:
        conn.close()


# =========================================================
# VALIDATION DU MATRICULE TUNISIEN
# =========================================================

def formater_matricule(texte_brut):

    if not texte_brut:
        return ""

    texte = str(texte_brut).translate(
        str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
    )

    chiffres = "".join(re.findall(r"\d", texte))

    if not 5 <= len(chiffres) <= 7:
        return ""

    gauche = chiffres[:-4]
    droite = chiffres[-4:]

    if not (1 <= len(gauche) <= 3 and len(droite) == 4):
        return ""

    return f"{gauche} تونس {droite}"


def matricule_valide(matricule):

    if not matricule:
        return False

    return re.fullmatch(
        r"\d{1,3}\s+تونس\s+\d{4}",
        matricule.strip()
    ) is not None


# =========================================================
# STATISTIQUES ET HISTORIQUE
# =========================================================

def actualiser_statistiques():

    conn = connecter()

    try:
        cur = conn.cursor()

        cur.execute("SELECT COUNT(*) FROM vehicules")
        total = cur.fetchone()[0]

        cur.execute("""
            SELECT COUNT(*)
            FROM vehicules
            WHERE date_sortie IS NULL
        """)
        presents = cur.fetchone()[0]

        cur.execute("""
            SELECT COUNT(*)
            FROM vehicules
            WHERE date_sortie IS NOT NULL
        """)
        sortis = cur.fetchone()[0]

    finally:
        conn.close()

    libres = max(0, CAPACITE_PARKING - presents)
    taux = min(100, presents / CAPACITE_PARKING * 100)

    label_total.config(text=str(total))
    label_presents.config(text=str(presents))
    label_sortis.config(text=str(sortis))
    label_libres.config(text=f"{libres}/{CAPACITE_PARKING}")
    label_taux.config(text=f"{taux:.1f} %")

    barre_occupation["value"] = taux


def afficher_donnees(recherche=None):

    for ligne in tableau.get_children():
        tableau.delete(ligne)

    conn = connecter()

    try:
        cur = conn.cursor()

        if recherche:
            cur.execute("""
                SELECT id, matricule, date_entree, date_sortie, duree
                FROM vehicules
                WHERE matricule LIKE ?
                ORDER BY id DESC
            """, ("%" + recherche.strip() + "%",))

        else:
            cur.execute("""
                SELECT id, matricule, date_entree, date_sortie, duree
                FROM vehicules
                ORDER BY id DESC
            """)

        vehicules = cur.fetchall()

    finally:
        conn.close()

    if not vehicules:

        tableau.insert(
            "",
            "end",
            values=("", "Aucun véhicule trouvé", "", "", "", "")
        )

    else:

        for identifiant, matricule, entree, sortie, duree in vehicules:

            statut = "Présente" if sortie is None else "Sortie"
            tag = "presente" if sortie is None else "sortie"

            duree_affichee = (
                f"{float(duree):.1f}"
                if duree is not None else "-"
            )

            tableau.insert(
                "",
                "end",
                values=(
                    identifiant,
                    matricule,
                    entree,
                    sortie if sortie else "En cours",
                    duree_affichee,
                    statut
                ),
                tags=(tag,)
            )

    actualiser_statistiques()


def rechercher_vehicule():

    matricule = champ_recherche.get().strip()

    if not matricule:
        messagebox.showwarning(
            "Recherche",
            "Veuillez saisir un matricule !"
        )
        return

    afficher_donnees(matricule)


def afficher_tout():

    champ_recherche.delete(0, tk.END)
    afficher_donnees()


# =========================================================
# ENREGISTREMENT ENTREE
# =========================================================

def enregistrer_entree_interface(matricule=None, automatique=False):

    if matricule is None:
        matricule = champ_matricule.get().strip()

    matricule = matricule.strip() if matricule else ""

    # Vérification du matricule
    if not matricule_valide(matricule):

        if not automatique:
            messagebox.showwarning(
                "Matricule invalide",
                "Format attendu : 99 تونس 7186\n"
                "Vérifiez les chiffres avant l'enregistrement."
            )

        return False

    conn = None

    try:
        conn = connecter()
        cur = conn.cursor()

        # Vérifier si le véhicule est déjà présent
        cur.execute("""
            SELECT id
            FROM vehicules
            WHERE TRIM(matricule) = TRIM(?)
            AND date_sortie IS NULL
            LIMIT 1
        """, (matricule,))

        if cur.fetchone() is not None:

            if not automatique:
                messagebox.showwarning(
                    "Véhicule déjà présent",
                    "Ce véhicule est déjà dans le parking !"
                )

            return False

        # Vérifier la capacité du parking
        cur.execute("""
            SELECT COUNT(*)
            FROM vehicules
            WHERE date_sortie IS NULL
        """)

        presents = cur.fetchone()[0]

        if presents >= CAPACITE_PARKING:

            label_etat_camera.config(
                text="Parking complet !",
                fg="#D35400"
            )

            if not automatique:
                messagebox.showwarning(
                    "Parking complet",
                    "Aucune place libre !"
                )

            return False

        # Enregistrer l'entrée
        date_entree = datetime.now().strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        cur.execute("""
            INSERT INTO vehicules (matricule, date_entree)
            VALUES (?, ?)
        """, (matricule, date_entree))

        conn.commit()

        label_etat_camera.config(
            text=f"Entrée enregistrée : {matricule}",
            fg="#159447"
        )

        if not automatique:

            messagebox.showinfo(
                "Succès",
                "Entrée enregistrée avec succès !"
            )

            champ_matricule.delete(0, tk.END)

        afficher_donnees()

        return True

    except sqlite3.Error as erreur:

        if conn is not None:
            conn.rollback()

        messagebox.showerror(
            "Erreur de base de données",
            f"Impossible d'enregistrer l'entrée :\n{erreur}"
        )

        return False

    except Exception as erreur:

        messagebox.showerror(
            "Erreur",
            f"Une erreur est survenue :\n{erreur}"
        )

        return False

    finally:

        if conn is not None:
            conn.close()


# =========================================================
# ENREGISTREMENT SORTIE
# =========================================================

def enregistrer_sortie_interface(matricule=None):

    if matricule is None:
        matricule = champ_matricule.get().strip()

    matricule = matricule.strip() if matricule else ""

    if not matricule_valide(matricule):

        messagebox.showwarning(
            "Matricule invalide",
            "Vérifiez le format du matricule."
        )

        return

    conn = None

    try:
        conn = connecter()
        cur = conn.cursor()

        cur.execute("""
            SELECT id, date_entree
            FROM vehicules
            WHERE TRIM(matricule) = TRIM(?)
            AND date_sortie IS NULL
            ORDER BY id DESC
            LIMIT 1
        """, (matricule,))

        vehicule = cur.fetchone()

        if vehicule is None:

            messagebox.showwarning(
                "Véhicule introuvable",
                "Véhicule non trouvé ou déjà sorti !"
            )

            return

        identifiant, date_entree = vehicule

        entree = datetime.strptime(
            date_entree,
            "%Y-%m-%d %H:%M:%S"
        )

        sortie = datetime.now()

        duree = (
            sortie - entree
        ).total_seconds() / 60

        date_sortie = sortie.strftime(
            "%Y-%m-%d %H:%M:%S"
        )

        cur.execute("""
            UPDATE vehicules
            SET date_sortie = ?, duree = ?
            WHERE id = ?
        """, (
            date_sortie,
            round(duree, 2),
            identifiant
        ))

        conn.commit()

        messagebox.showinfo(
            "Succès",
            "Sortie enregistrée avec succès !"
        )

        champ_matricule.delete(0, tk.END)

        afficher_donnees()

    except Exception as erreur:

        if conn is not None:
            conn.rollback()

        messagebox.showerror(
            "Erreur",
            f"Impossible d'enregistrer la sortie :\n{erreur}"
        )

    finally:

        if conn is not None:
            conn.close()


# =========================================================
# APERCU ET CAPTURE
# =========================================================

def afficher_apercu_capture():

    global photo_apercu

    if not os.path.exists(CHEMIN_CAPTURE):

        messagebox.showerror(
            "Image",
            "L'image capturée est introuvable !"
        )

        return

    fenetre = tk.Toplevel(root)
    fenetre.title("Aperçu de l'image capturée")
    fenetre.configure(bg="white")

    image = Image.open(CHEMIN_CAPTURE)
    image.thumbnail((850, 550))

    photo_apercu = ImageTk.PhotoImage(image)

    tk.Label(
        fenetre,
        text="Image capturée depuis la caméra",
        font=("Arial", 12, "bold"),
        bg="white",
        fg="#172B4D"
    ).pack(pady=10)

    label_img = tk.Label(
        fenetre,
        image=photo_apercu,
        bg="white"
    )

    label_img.image = photo_apercu
    label_img.pack(padx=15, pady=5)

    tk.Label(
        fenetre,
        text="Vérifiez que la plaque est nette et bien visible.",
        font=("Arial", 9),
        bg="white",
        fg="#555555"
    ).pack(pady=8)

    tk.Button(
        fenetre,
        text="Fermer",
        command=fenetre.destroy,
        bg="#172B4D",
        fg="white",
        relief="flat",
        padx=20,
        pady=5
    ).pack(pady=(0, 12))


def capturer_image():

    global capture_disponible

    if not camera_active:

        messagebox.showwarning(
            "Capture",
            "Veuillez démarrer la caméra avant de capturer une image !"
        )

        return

    with verrou:
        frame = (
            None if derniere_frame is None
            else derniere_frame.copy()
        )

    if frame is None:

        messagebox.showwarning(
            "Capture",
            "Aucune image disponible. Réessayez."
        )

        return

    if not cv2.imwrite(CHEMIN_CAPTURE, frame):

        messagebox.showerror(
            "Capture",
            "Impossible d'enregistrer l'image !"
        )

        return

    capture_disponible = True

    label_etat_camera.config(
        text="Image capturée avec succès !",
        fg="#159447"
    )

    afficher_apercu_capture()


# =========================================================
# OCR : REGIONS CANDIDATES ET LECTURE
# =========================================================

def trouver_regions_candidates(image):

    hauteur, largeur = image.shape[:2]
    regions = []

    mx = int(largeur * 0.12)
    my = int(hauteur * 0.12)

    centre = image[
        my:hauteur - my,
        mx:largeur - mx
    ]

    if centre.size:
        regions.append(centre)

    gris = cv2.cvtColor(
        image,
        cv2.COLOR_BGR2GRAY
    )

    flou = cv2.GaussianBlur(
        gris,
        (5, 5),
        0
    )

    bords = cv2.Canny(
        flou,
        50,
        150
    )

    contours, _ = cv2.findContours(
        bords,
        cv2.RETR_LIST,
        cv2.CHAIN_APPROX_SIMPLE
    )

    candidats = []

    for contour in contours:

        x, y, w, h = cv2.boundingRect(contour)

        if h <= 0:
            continue

        ratio = w / float(h)

        if (
            2.0 <= ratio <= 7.0
            and w >= largeur * 0.10
            and h >= hauteur * 0.02
        ):

            marge = 8

            x1 = max(0, x - marge)
            y1 = max(0, y - marge)

            x2 = min(largeur, x + w + marge)
            y2 = min(hauteur, y + h + marge)

            zone = image[y1:y2, x1:x2]

            if zone.size:
                candidats.append((w * h, zone))

    candidats.sort(
        key=lambda item: item[0],
        reverse=True
    )

    regions.extend(
        zone for _, zone in candidats[:6]
    )

    return regions


def lire_ocr_plaque(zone_plaque):

    if zone_plaque is None or zone_plaque.size == 0:
        return ""

    try:

        if len(zone_plaque.shape) == 3:

            gris = cv2.cvtColor(
                zone_plaque,
                cv2.COLOR_BGR2GRAY
            )

        else:
            gris = zone_plaque.copy()

        h, w = gris.shape[:2]

        facteur = (
            4 if w < 100
            else 3 if w < 300
            else 2
        )

        plaque = cv2.resize(
            gris,
            None,
            fx=facteur,
            fy=facteur,
            interpolation=cv2.INTER_CUBIC
        )

        clahe = cv2.createCLAHE(
            clipLimit=3.0,
            tileGridSize=(4, 4)
        )

        plaque = clahe.apply(plaque)

        plaque = cv2.bilateralFilter(
            plaque,
            9,
            75,
            75
        )

        _, seuil = cv2.threshold(
            plaque,
            0,
            255,
            cv2.THRESH_BINARY + cv2.THRESH_OTSU
        )

        variantes = [
            plaque,
            seuil,
            cv2.bitwise_not(seuil)
        ]

        meilleure_lecture = ""
        meilleure_confiance = 0

        for image_test in variantes:

            image_test = cv2.copyMakeBorder(
                image_test,
                20, 20, 20, 20,
                cv2.BORDER_CONSTANT,
                value=255
            )

            for psm in (7, 8, 11):

                try:

                    resultat = pytesseract.image_to_data(
                        image_test,
                        lang="eng",
                        config=(
                            f"--oem 3 --psm {psm} "
                            "-c tessedit_char_whitelist=0123456789"
                        ),
                        output_type=pytesseract.Output.DICT,
                        timeout=4
                    )

                    groupes = []
                    confiances = []

                    for i, mot in enumerate(resultat["text"]):

                        chiffres = "".join(
                            re.findall(r"\d", mot.strip())
                        )

                        if not chiffres:
                            continue

                        try:
                            confiance = float(
                                resultat["conf"][i]
                            )

                        except (ValueError, TypeError):
                            confiance = 0

                        if confiance >= CONFIANCE_MIN_OCR:

                            groupes.append(chiffres)
                            confiances.append(confiance)

                    texte = "".join(groupes)

                    matricule = formater_matricule(texte)

                    if matricule and confiances:

                        moyenne = (
                            sum(confiances) / len(confiances)
                        )

                        if moyenne > meilleure_confiance:

                            meilleure_confiance = moyenne
                            meilleure_lecture = matricule

                except Exception as erreur:
                    print("Erreur OCR :", erreur)

        if meilleure_confiance >= CONFIANCE_MIN_OCR:
            return meilleure_lecture

        return ""

    except Exception as erreur:

        print("Erreur lecture plaque :", erreur)

        return ""


def analyser_image_capturee():

    try:

        image = cv2.imread(CHEMIN_CAPTURE)

        if image is None:

            file_resultat_image.put(
                ("", "Impossible de lire l'image capturée !")
            )

            return

        regions = trouver_regions_candidates(image)

        lectures = []

        for region in regions:

            lecture = lire_ocr_plaque(region)

            if lecture:
                lectures.append(lecture)

        if not lectures:

            meilleure = ""

        else:

            frequences = {}

            for lecture in lectures:

                frequences[lecture] = (
                    frequences.get(lecture, 0) + 1
                )

            meilleure = max(
                frequences,
                key=frequences.get
            )

            if frequences[meilleure] < 2 and len(lectures) > 1:
                meilleure = ""

        file_resultat_image.put((meilleure, None))

    except Exception as erreur:

        file_resultat_image.put(("", str(erreur)))


def lancer_detection():

    global detection_image_en_cours

    if not capture_disponible or not os.path.exists(CHEMIN_CAPTURE):

        messagebox.showwarning(
            "Détection",
            "Veuillez d'abord démarrer la caméra et capturer une image !"
        )

        return

    if detection_image_en_cours:
        return

    detection_image_en_cours = True

    bouton_detecter.config(state="disabled")

    label_etat_camera.config(
        text="Analyse de l'image en cours...",
        fg="#2874A6"
    )

    threading.Thread(
        target=analyser_image_capturee,
        daemon=True
    ).start()


def verifier_resultat_image():

    global detection_image_en_cours

    try:

        matricule, erreur = file_resultat_image.get_nowait()

    except queue.Empty:
        pass

    else:

        detection_image_en_cours = False

        bouton_detecter.config(state="normal")

        if erreur:

            messagebox.showerror(
                "Détection",
                erreur
            )

        elif not matricule:

            label_etat_camera.config(
                text="Aucun matricule fiable reconnu",
                fg="#D35400"
            )

            messagebox.showwarning(
                "Détection",
                "Aucun matricule suffisamment fiable n'a été reconnu.\n\n"
                "Rapprochez la caméra, agrandissez la plaque, "
                "évitez les reflets et reprenez une photo nette."
            )

        else:

            champ_matricule.delete(0, tk.END)
            champ_matricule.insert(0, matricule)

            label_etat_camera.config(
                text="À vérifier : " + matricule,
                fg="#D35400"
            )

            choix = messagebox.askyesnocancel(
                "Vérification obligatoire",
                f"Le système a lu : {matricule}\n\n"
                "Regardez la photo et vérifiez chaque chiffre.\n\n"
                "Oui : confirmer et enregistrer une entrée\n"
                "Non : enregistrer une sortie\n"
                "Annuler : ne rien enregistrer"
            )

            if choix is True:

                enregistrer_entree_interface(matricule)

            elif choix is False:

                enregistrer_sortie_interface(matricule)

    root.after(
        100,
        verifier_resultat_image
    )


# =========================================================
# DETECTION EN DIRECT
# =========================================================

def trouver_plaques(gris):

    hauteur, largeur = gris.shape[:2]

    flou = cv2.bilateralFilter(
        gris,
        11,
        17,
        17
    )

    bords = cv2.Canny(
        flou,
        30,
        200
    )

    contours, _ = cv2.findContours(
        bords,
        cv2.RETR_LIST,
        cv2.CHAIN_APPROX_SIMPLE
    )

    candidats = []

    for contour in contours:

        x, y, w, h = cv2.boundingRect(contour)

        if h == 0:
            continue

        ratio = w / h

        if (
            2.0 <= ratio <= 7.0
            and largeur * 0.10 <= w <= largeur * 0.8
            and h >= 12
        ):

            candidats.append((x, y, w, h))

    candidats.sort(
        key=lambda r: r[2] * r[3],
        reverse=True
    )

    return candidats[:3]


def boucle_capture():

    global derniere_frame

    while camera_active and camera is not None:

        succes, frame = camera.read()

        if succes:

            with verrou:
                derniere_frame = frame

        else:
            time.sleep(0.02)


def boucle_detection():

    global detections, erreur_detection

    while camera_active:

        if detection_image_en_cours:

            time.sleep(0.15)
            continue

        with verrou:

            frame = (
                None if derniere_frame is None
                else derniere_frame.copy()
            )

        if frame is None:

            time.sleep(0.05)
            continue

        nouvelles = []

        try:

            resultats = modele.predict(
                frame,
                imgsz=640,
                classes=[2],
                conf=0.40,
                verbose=False
            )

            for resultat in resultats:

                for boite in resultat.boxes:

                    x1, y1, x2, y2 = map(
                        int,
                        boite.xyxy[0].tolist()
                    )

                    x1 = max(0, x1)
                    y1 = max(0, y1)

                    x2 = min(frame.shape[1], x2)
                    y2 = min(frame.shape[0], y2)

                    zone_voiture = frame[y1:y2, x1:x2]

                    if zone_voiture.size == 0:
                        continue

                    gris = cv2.cvtColor(
                        zone_voiture,
                        cv2.COLOR_BGR2GRAY
                    )

                    boite_plaque = None
                    matricule = ""

                    for px, py, pw, ph in trouver_plaques(gris):

                        boite_plaque = (
                            x1 + px,
                            y1 + py,
                            pw,
                            ph
                        )

                        lecture = lire_ocr_plaque(
                            gris[py:py + ph, px:px + pw]
                        )

                        if lecture:

                            matricule = lecture
                            break

                    nouvelles.append(
                        (
                            (x1, y1, x2, y2),
                            boite_plaque,
                            matricule
                        )
                    )

                    if not matricule:
                        continue

                    maintenant = time.time()

                    derniere_vue_matricule[matricule] = maintenant

                    nb, derniere = compteur_vu.get(
                        matricule,
                        (0, 0)
                    )

                    if maintenant - derniere > 3:
                        nb = 0

                    nb += 1

                    compteur_vu[matricule] = (
                        nb,
                        maintenant
                    )

                    if (
                        nb >= NB_CONFIRMATIONS
                        and matricule not in matricules_verrouilles
                    ):

                        matricules_verrouilles.add(matricule)

                        file_matricules.put(matricule)

            erreur_detection = ""

        except Exception as erreur:

            erreur_detection = str(erreur)

        with verrou:
            detections = nouvelles

        maintenant = time.time()

        for matricule in list(matricules_verrouilles):

            vue = derniere_vue_matricule.get(
                matricule,
                0
            )

            if maintenant - vue > DELAI_DEVERROUILLAGE:

                matricules_verrouilles.discard(matricule)

                derniere_vue_matricule.pop(
                    matricule,
                    None
                )

                compteur_vu.pop(
                    matricule,
                    None
                )

        time.sleep(0.03)


# =========================================================
# CAMERA : DEMARRAGE
# =========================================================

def demarrer_camera():

    global camera, modele, camera_active
    global thread_camera, thread_detection
    global derniere_frame, detections
    global capture_disponible

    if camera_active:
        return

    capture_disponible = False

    try:

        if modele is None:

            label_etat_camera.config(
                text="Chargement du modèle YOLO...",
                fg="#2874A6"
            )

            root.update_idletasks()

            modele = YOLO(CHEMIN_MODELE)

        camera = cv2.VideoCapture(
            0,
            cv2.CAP_DSHOW
        )

        if not camera.isOpened():

            camera.release()
            camera = None

            messagebox.showerror(
                "Caméra",
                "Impossible d'ouvrir la caméra. Vérifiez votre webcam."
            )

            return

        camera.set(
            cv2.CAP_PROP_FOURCC,
            cv2.VideoWriter_fourcc(*"MJPG")
        )

        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)
        camera.set(cv2.CAP_PROP_FPS, 30)
        camera.set(cv2.CAP_PROP_AUTOFOCUS, 1)
        camera.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        for _ in range(5):
            camera.read()

        with verrou:

            derniere_frame = None
            detections = []

        matricules_verrouilles.clear()
        derniere_vue_matricule.clear()
        compteur_vu.clear()

        while not file_matricules.empty():

            try:
                file_matricules.get_nowait()

            except queue.Empty:
                break

        camera_active = True

        thread_camera = threading.Thread(
            target=boucle_capture,
            daemon=True
        )

        thread_detection = threading.Thread(
            target=boucle_detection,
            daemon=True
        )

        thread_camera.start()
        thread_detection.start()

        bouton_demarrer.config(state="disabled")
        bouton_arreter.config(state="normal")

        label_plaque_live.config(
            text="Plaque détectée : —"
        )

        label_etat_camera.config(
            text="Caméra active - Détection en cours...",
            fg="#159447"
        )

        actualiser_camera()

    except Exception as erreur:

        camera_active = False

        if camera is not None:

            camera.release()
            camera = None

        messagebox.showerror(
            "Erreur caméra",
            str(erreur)
        )

        arreter_camera()


# =========================================================
# AFFICHAGE CAMERA
# =========================================================

def actualiser_camera():

    if not camera_active or camera is None:
        return

    with verrou:

        frame = (
            None if derniere_frame is None
            else derniere_frame.copy()
        )

        liste = list(detections)

    if frame is not None:

        plaque_lue = ""

        for (x1, y1, x2, y2), boite_plaque, matricule in liste:

            cv2.rectangle(
                frame,
                (x1, y1),
                (x2, y2),
                (0, 255, 0),
                2
            )

            cv2.putText(
                frame,
                "VOITURE",
                (x1, max(25, y1 - 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.8,
                (0, 255, 0),
                2
            )

            if boite_plaque is not None:

                px, py, pw, ph = boite_plaque

                cv2.rectangle(
                    frame,
                    (px, py),
                    (px + pw, py + ph),
                    (0, 0, 255),
                    2
                )

                if matricule:

                    plaque_lue = matricule

                    cv2.putText(
                        frame,
                        matricule.replace("تونس", "TN"),
                        (px, min(frame.shape[0] - 10, py + ph + 30)),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.9,
                        (0, 0, 255),
                        2
                    )

        if plaque_lue:

            label_plaque_live.config(
                text="Plaque détectée : " + plaque_lue
            )

        frame_affichage = cv2.resize(
            frame,
            (LARGEUR_CAMERA, HAUTEUR_CAMERA),
            interpolation=cv2.INTER_AREA
        )

        frame_rgb = cv2.cvtColor(
            frame_affichage,
            cv2.COLOR_BGR2RGB
        )

        photo = ImageTk.PhotoImage(
            Image.fromarray(frame_rgb)
        )

        label_camera.config(
            image=photo,
            text="",
            bg="#101820"
        )

        label_camera.image = photo

    # Demander confirmation avant tout enregistrement
    if not file_matricules.empty():

        matricule = file_matricules.get_nowait()

        label_plaque_live.config(
            text="À vérifier : " + matricule
        )

        choix = messagebox.askyesnocancel(
            "Vérification de la plaque détectée",
            f"Le système a lu : {matricule}\n\n"
            "Vérifiez la plaque réelle avant de confirmer.\n\n"
            "Oui : enregistrer l'entrée\n"
            "Non : ignorer cette lecture\n"
            "Annuler : laisser sans enregistrer"
        )

        if choix is True:

            enregistrer_entree_interface(
                matricule,
                automatique=True
            )

        elif choix is False:

            label_etat_camera.config(
                text="Lecture ignorée",
                fg="#D35400"
            )

        else:

            label_etat_camera.config(
                text="Aucun enregistrement effectué",
                fg="#D35400"
            )

    if erreur_detection:

        label_etat_camera.config(
            text="Erreur de détection : " + erreur_detection,
            fg="#D35400"
        )

    root.after(
        50,
        actualiser_camera
    )


# =========================================================
# ARRET CAMERA
# =========================================================

def arreter_camera():

    global camera, camera_active
    global thread_camera, thread_detection
    global derniere_frame, detections

    camera_active = False

    for thread in (thread_camera, thread_detection):

        if thread is not None and thread.is_alive():

            thread.join(timeout=2)

    thread_camera = None
    thread_detection = None

    if camera is not None:

        camera.release()
        camera = None

    with verrou:

        derniere_frame = None
        detections = []

    matricules_verrouilles.clear()
    derniere_vue_matricule.clear()
    compteur_vu.clear()

    label_camera.config(
        image="",
        text="Caméra arrêtée",
        font=("Arial", 18, "bold"),
        fg="#D35400",
        bg="#EEF2F6"
    )

    label_camera.image = None

    bouton_demarrer.config(state="normal")
    bouton_arreter.config(state="disabled")

    label_etat_camera.config(
        text="Caméra arrêtée",
        fg="#D35400"
    )

    label_plaque_live.config(
        text="Plaque détectée : —"
    )

    afficher_donnees()


def fermer_application():

    arreter_camera()
    root.destroy()


# =========================================================
# CREATION DE LA BASE DE DONNEES
# =========================================================

creer_table_locale()


# =========================================================
# CREATION DE LA FENETRE
# =========================================================

root = tk.Tk()

root.title("Parking Intelligent")
root.geometry("1500x1000")
root.minsize(1250, 850)
root.state("zoomed")
root.configure(bg="#F0F2F5")

root.protocol(
    "WM_DELETE_WINDOW",
    fermer_application
)


# =========================================================
# STYLE
# =========================================================

style = ttk.Style()
style.theme_use("clam")

style.configure(
    "Treeview",
    font=("Arial", 9),
    rowheight=25,
    background="white",
    fieldbackground="white"
)

style.configure(
    "Treeview.Heading",
    font=("Arial", 9, "bold"),
    background="#E8EDF3",
    foreground="#172B4D"
)

style.configure(
    "Parking.Horizontal.TProgressbar",
    troughcolor="#E5E7EB",
    background="#159447",
    thickness=14
)


# =========================================================
# ENTETE
# =========================================================

header = tk.Frame(
    root,
    bg="#172B4D",
    height=60
)

header.pack(fill="x")
header.pack_propagate(False)

tk.Label(
    header,
    text="PARKING INTELLIGENT",
    font=("Arial", 21, "bold"),
    fg="white",
    bg="#172B4D"
).pack(side="left", padx=25, pady=10)

tk.Label(
    header,
    text="Gestion automatique des véhicules",
    font=("Arial", 10),
    fg="#DCE6F2",
    bg="#172B4D"
).pack(side="right", padx=25)


# =========================================================
# TABLEAU DE BORD
# =========================================================

tk.Label(
    root,
    text="TABLEAU DE BORD",
    font=("Arial", 12, "bold"),
    fg="#172B4D",
    bg="#F0F2F5"
).pack(anchor="w", padx=25, pady=(7, 2))

frame_stats = tk.Frame(
    root,
    bg="#F0F2F5"
)

frame_stats.pack(
    fill="x",
    padx=20,
    pady=3
)


def creer_carte(parent, titre, couleur, fond):

    cadre = tk.Frame(
        parent,
        bg=fond,
        highlightbackground="#D5D9E0",
        highlightthickness=1
    )

    cadre.pack(
        side="left",
        expand=True,
        fill="both",
        padx=5
    )

    tk.Label(
        cadre,
        text=titre,
        font=("Arial", 9, "bold"),
        fg="#555555",
        bg=fond
    ).pack(pady=(5, 0))

    valeur = tk.Label(
        cadre,
        text="0",
        font=("Arial", 17, "bold"),
        fg=couleur,
        bg=fond
    )

    valeur.pack(pady=(0, 5))

    return valeur


label_total = creer_carte(
    frame_stats,
    "Total historique",
    "#172B4D",
    "#EAF2F8"
)

label_presents = creer_carte(
    frame_stats,
    "Véhicules présents",
    "#159447",
    "#E8F7EE"
)

label_sortis = creer_carte(
    frame_stats,
    "Véhicules sortis",
    "#D35400",
    "#FCEFE5"
)

label_libres = creer_carte(
    frame_stats,
    "Places libres",
    "#2874A6",
    "#EAF2F8"
)


# =========================================================
# ZONE CENTRALE
# =========================================================

zone_centrale = tk.Frame(
    root,
    bg="#F0F2F5"
)

zone_centrale.pack(
    fill="x",
    padx=20,
    pady=5
)

zone_centrale.configure(height=420)
zone_centrale.pack_propagate(False)


# =========================================================
# CAMERA A GAUCHE
# =========================================================

frame_camera = tk.LabelFrame(
    zone_centrale,
    text=" CAMERA EN DIRECT - DETECTION AUTOMATIQUE ",
    font=("Arial", 10, "bold"),
    bg="white",
    fg="#172B4D",
    padx=8,
    pady=5
)

frame_camera.pack(
    side="left",
    fill="both",
    expand=True,
    padx=(0, 8)
)

frame_camera.configure(height=405)
frame_camera.pack_propagate(False)

zone_affichage_camera = tk.Frame(
    frame_camera,
    bg="white"
)

zone_affichage_camera.pack(
    fill="both",
    expand=True,
    pady=(0, 3)
)

ligne_info_cam = tk.Frame(
    zone_affichage_camera,
    bg="white"
)

ligne_info_cam.pack(
    fill="x",
    pady=(0, 3)
)

label_plaque_live = tk.Label(
    ligne_info_cam,
    text="Plaque détectée : —",
    font=("Arial", 9, "bold"),
    bg="#ECFDF5",
    fg="#159447",
    padx=7,
    pady=3
)

label_plaque_live.pack(side="left")

label_etat_camera = tk.Label(
    ligne_info_cam,
    text="Caméra arrêtée",
    font=("Arial", 9, "bold"),
    bg="white",
    fg="#777777"
)

label_etat_camera.pack(side="right")

label_camera = tk.Label(
    zone_affichage_camera,
    text="Caméra arrêtée",
    font=("Arial", 16, "bold"),
    bg="#EEF2F6",
    fg="#D35400",
    relief="groove",
    bd=1,
    anchor="center"
)

label_camera.pack(
    fill="both",
    expand=True,
    padx=2,
    pady=3
)


# =========================================================
# COMMANDES CAMERA
# =========================================================

frame_commandes_camera = tk.Frame(
    frame_camera,
    bg="white"
)

frame_commandes_camera.pack(
    fill="x",
    pady=(3, 0)
)

bouton_demarrer = tk.Button(
    frame_commandes_camera,
    text="Démarrer la caméra",
    command=demarrer_camera,
    bg="#159447",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    padx=12,
    pady=5,
    cursor="hand2"
)

bouton_demarrer.pack(
    side="left",
    padx=4
)

bouton_arreter = tk.Button(
    frame_commandes_camera,
    text="Arrêter la caméra",
    command=arreter_camera,
    bg="#D35400",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    padx=12,
    pady=5,
    cursor="hand2",
    state="disabled"
)

bouton_arreter.pack(
    side="left",
    padx=4
)

bouton_capturer = tk.Button(
    frame_commandes_camera,
    text="Capturer une image",
    command=capturer_image,
    bg="#2874A6",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    padx=12,
    pady=5,
    cursor="hand2"
)

bouton_capturer.pack(
    side="left",
    padx=4
)


# =========================================================
# PANNEAU DROIT
# =========================================================

frame_droite = tk.Frame(
    zone_centrale,
    bg="#F0F2F5",
    width=300
)

frame_droite.pack(
    side="right",
    fill="y"
)

frame_droite.pack_propagate(False)


# =========================================================
# OCCUPATION
# =========================================================

frame_occupation = tk.LabelFrame(
    frame_droite,
    text=" OCCUPATION DU PARKING ",
    font=("Arial", 9, "bold"),
    bg="white",
    fg="#172B4D",
    padx=10,
    pady=6
)

frame_occupation.pack(
    fill="x",
    pady=(0, 6)
)

label_taux = tk.Label(
    frame_occupation,
    text="0 %",
    font=("Arial", 21, "bold"),
    fg="#8E44AD",
    bg="white"
)

label_taux.pack(pady=1)

barre_occupation = ttk.Progressbar(
    frame_occupation,
    style="Parking.Horizontal.TProgressbar",
    maximum=100,
    value=0
)

barre_occupation.pack(
    fill="x",
    pady=4
)

tk.Label(
    frame_occupation,
    text="Capacité maximale : 20 véhicules",
    font=("Arial", 8),
    fg="#666666",
    bg="white"
).pack(anchor="e")


# =========================================================
# ACTIONS MANUELLES ET RECHERCHE
# =========================================================

frame_actions = tk.LabelFrame(
    frame_droite,
    text=" GESTION MANUELLE & RECHERCHE ",
    font=("Arial", 9, "bold"),
    bg="white",
    fg="#172B4D",
    padx=10,
    pady=6
)

frame_actions.pack(
    fill="both",
    expand=True
)

tk.Label(
    frame_actions,
    text="Matricule :",
    font=("Arial", 9, "bold"),
    fg="#333333",
    bg="white"
).pack(anchor="w")

champ_matricule = tk.Entry(
    frame_actions,
    font=("Arial", 10),
    relief="solid",
    bd=1
)

champ_matricule.pack(
    fill="x",
    pady=(2, 5),
    ipady=2
)

tk.Button(
    frame_actions,
    text="Enregistrer entrée",
    command=lambda: enregistrer_entree_interface(),
    bg="#159447",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    pady=4,
    cursor="hand2"
).pack(
    fill="x",
    pady=2
)

tk.Button(
    frame_actions,
    text="Enregistrer sortie",
    command=lambda: enregistrer_sortie_interface(),
    bg="#D35400",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    pady=4,
    cursor="hand2"
).pack(
    fill="x",
    pady=2
)

bouton_detecter = tk.Button(
    frame_actions,
    text="Détecter une image",
    command=lancer_detection,
    bg="#2874A6",
    fg="white",
    font=("Arial", 9, "bold"),
    relief="flat",
    pady=4,
    cursor="hand2"
)

bouton_detecter.pack(
    fill="x",
    pady=(2, 6)
)

tk.Label(
    frame_actions,
    text="Rechercher matricule :",
    font=("Arial", 9, "bold"),
    fg="#333333",
    bg="white"
).pack(anchor="w")

champ_recherche = tk.Entry(
    frame_actions,
    font=("Arial", 10),
    relief="solid",
    bd=1
)

champ_recherche.pack(
    fill="x",
    pady=(2, 4),
    ipady=2
)

ligne_recherche = tk.Frame(
    frame_actions,
    bg="white"
)

ligne_recherche.pack(fill="x")

tk.Button(
    ligne_recherche,
    text="Rechercher",
    command=rechercher_vehicule,
    bg="#172B4D",
    fg="white",
    font=("Arial", 8, "bold"),
    relief="flat",
    pady=4,
    cursor="hand2"
).pack(
    side="left",
    expand=True,
    fill="x",
    padx=(0, 3)
)

tk.Button(
    ligne_recherche,
    text="Tout afficher",
    command=afficher_tout,
    bg="#6C7A89",
    fg="white",
    font=("Arial", 8, "bold"),
    relief="flat",
    pady=4,
    cursor="hand2"
).pack(
    side="right",
    expand=True,
    fill="x",
    padx=(3, 0)
)


# =========================================================
# HISTORIQUE
# =========================================================

frame_historique = tk.LabelFrame(
    root,
    text=" HISTORIQUE DES VEHICULES ",
    font=("Arial", 10, "bold"),
    bg="white",
    fg="#172B4D",
    padx=8,
    pady=5
)

frame_historique.pack(
    fill="both",
    expand=True,
    padx=20,
    pady=(0, 8)
)

colonnes = (
    "id",
    "matricule",
    "entree",
    "sortie",
    "duree",
    "statut"
)

tableau = ttk.Treeview(
    frame_historique,
    columns=colonnes,
    show="headings"
)

entetes = {
    "id": ("ID", 50),
    "matricule": ("Matricule", 160),
    "entree": ("Date entrée", 180),
    "sortie": ("Date sortie", 180),
    "duree": ("Durée (min)", 100),
    "statut": ("Statut", 100)
}

for col, (texte, largeur) in entetes.items():

    tableau.heading(
        col,
        text=texte
    )

    tableau.column(
        col,
        width=largeur,
        anchor="center"
    )

tableau.tag_configure(
    "presente",
    foreground="#159447"
)

tableau.tag_configure(
    "sortie",
    foreground="#D35400"
)

scrollbar_y = ttk.Scrollbar(
    frame_historique,
    orient="vertical",
    command=tableau.yview
)

tableau.configure(
    yscrollcommand=scrollbar_y.set
)

tableau.pack(
    side="left",
    fill="both",
    expand=True
)

scrollbar_y.pack(
    side="right",
    fill="y"
)


# =========================================================
# LANCEMENT DE L'APPLICATION
# =========================================================

afficher_donnees()

root.after(
    100,
    verifier_resultat_image
)

root.mainloop()
