
import os
import re
import cv2
import pytesseract
from ultralytics import YOLO


# =====================================================
# CONFIGURATION
# =====================================================

DOSSIER_PROJET = os.path.dirname(os.path.abspath(__file__))

MODELE_PATH = os.path.join(
    DOSSIER_PROJET,
    "yolo11n.pt"
)

TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

if os.path.exists(TESSERACT_PATH):
    pytesseract.pytesseract.tesseract_cmd = TESSERACT_PATH


# =====================================================
# VERIFICATION OPENCV
# =====================================================

if not hasattr(cv2, "CascadeClassifier"):
    raise RuntimeError(
        "OpenCV est incorrect ou incompatible. "
        "Executez : py -m pip uninstall opencv-python "
        "opencv-contrib-python opencv-python-headless "
        "opencv-contrib-python-headless -y "
        "puis : py -m pip install opencv-contrib-python"
    )


# =====================================================
# CHARGEMENT YOLO
# =====================================================

if not os.path.exists(MODELE_PATH):
    raise FileNotFoundError(
        "Le fichier yolo11n.pt est introuvable dans : "
        + DOSSIER_PROJET
    )

model = YOLO(MODELE_PATH)


# =====================================================
# CHARGEMENT CASCADE (OPTIONNEL)
# =====================================================

cascade_path = os.path.join(
    cv2.data.haarcascades,
    "haarcascade_russian_plate_number.xml"
)

plate_cascade = cv2.CascadeClassifier(cascade_path)

if plate_cascade.empty():
    plate_cascade = None


# =====================================================
# NORMALISATION MATRICULE
# =====================================================

def normaliser_matricule(texte):

    chiffres = re.findall(r"\d+", texte)

    if len(chiffres) >= 2:

        premier = chiffres[0]
        deuxieme = chiffres[1]

        if len(premier) <= 4 and len(deuxieme) <= 4:

            return premier + " TU " + deuxieme

    return ""


# =====================================================
# DETECTION PLAQUE PAR CONTOURS
# =====================================================

def detecter_plaque_contours(zone):

    if zone is None or zone.size == 0:
        return None

    hauteur, largeur = zone.shape[:2]

    if hauteur < 20 or largeur < 60:
        return None

    gris = cv2.cvtColor(
        zone,
        cv2.COLOR_BGR2GRAY
    )

    flou = cv2.bilateralFilter(
        gris,
        11,
        17,
        17
    )

    edges = cv2.Canny(
        flou,
        30,
        180
    )

    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT,
        (5, 3)
    )

    edges = cv2.morphologyEx(
        edges,
        cv2.MORPH_CLOSE,
        kernel
    )

    contours, _ = cv2.findContours(
        edges,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    meilleur = None
    meilleur_score = float("inf")

    for contour in contours:

        x, y, w, h = cv2.boundingRect(contour)

        if h < 15 or w < 50:
            continue

        ratio = w / float(h)

        if not 2.0 <= ratio <= 6.5:
            continue

        aire = w * h
        aire_zone = largeur * hauteur

        if not 0.005 <= aire / aire_zone <= 0.35:
            continue

        centre_x = (x + w / 2) / largeur

        score = abs(centre_x - 0.5)

        if score < meilleur_score:

            meilleur_score = score
            meilleur = (x, y, w, h)

    return meilleur


# =====================================================
# RECHERCHE PLAQUE
# =====================================================

def trouver_plaque(voiture):

    vh, vw = voiture.shape[:2]

    debut_y = int(vh * 0.35)

    zone = voiture[debut_y:vh, :]

    candidats = []

    if plate_cascade is not None:

        gris = cv2.cvtColor(
            zone,
            cv2.COLOR_BGR2GRAY
        )

        plaques = plate_cascade.detectMultiScale(
            gris,
            scaleFactor=1.05,
            minNeighbors=3,
            minSize=(50, 15)
        )

        for x, y, w, h in plaques:

            ratio = w / float(h)

            if 2.0 <= ratio <= 6.5:

                score = (
                    abs((x + w / 2) / vw - 0.5)
                    + abs(
                        (y + h / 2) /
                        max(1, zone.shape[0]) - 0.55
                    )
                )

                candidats.append(
                    (score, x, y, w, h)
                )

    if candidats:

        _, x, y, w, h = min(
            candidats,
            key=lambda c: c[0]
        )

        return x, y + debut_y, w, h

    resultat = detecter_plaque_contours(zone)

    if resultat:

        x, y, w, h = resultat

        return x, y + debut_y, w, h

    return None


# =====================================================
# LECTURE OCR
# =====================================================

def lire_matricule(plaque):

    if plaque is None or plaque.size == 0:
        return ""

    gris = cv2.cvtColor(
        plaque,
        cv2.COLOR_BGR2GRAY
    )

    gris = cv2.resize(
        gris,
        None,
        fx=4,
        fy=4,
        interpolation=cv2.INTER_CUBIC
    )

    gris = cv2.bilateralFilter(
        gris,
        9,
        75,
        75
    )

    _, seuil = cv2.threshold(
        gris,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )

    configurations = [
        "--oem 3 --psm 7 -c tessedit_char_whitelist=0123456789",
        "--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789"
    ]

    for configuration in configurations:

        try:

            texte = pytesseract.image_to_string(
                seuil,
                config=configuration
            )

            matricule = normaliser_matricule(texte)

            if matricule:
                return matricule

        except Exception:
            continue

    return ""


# =====================================================
# DETECTION AUTOMATIQUE
# =====================================================

def detecter(frame):

    if frame is None or frame.size == 0:
        return frame, ""

    image = frame.copy()

    hauteur, largeur = image.shape[:2]

    matricule_detecte = ""

    resultats = model(
        frame,
        conf=0.35,
        verbose=False,
        imgsz=960
    )

    vehicules = []

    for resultat in resultats:

        for box in resultat.boxes:

            classe = int(box.cls[0])

            # Classe 2 = voiture COCO
            if classe != 2:
                continue

            confiance = float(box.conf[0])

            x1, y1, x2, y2 = map(
                int,
                box.xyxy[0]
            )

            x1 = max(0, x1)
            y1 = max(0, y1)
            x2 = min(largeur, x2)
            y2 = min(hauteur, y2)

            if x2 - x1 < 60 or y2 - y1 < 40:
                continue

            vehicules.append(
                (confiance, x1, y1, x2, y2)
            )

    for confiance, x1, y1, x2, y2 in vehicules:

        voiture = frame[y1:y2, x1:x2]

        if voiture.size == 0:
            continue

        # Cadre vert : voiture
        cv2.rectangle(
            image,
            (x1, y1),
            (x2, y2),
            (0, 255, 0),
            3
        )

        cv2.putText(
            image,
            "CAR",
            (x1, max(y1 - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.8,
            (0, 255, 0),
            2
        )

        position = trouver_plaque(voiture)

        if position is None:
            continue

        px, py, pw, ph = position

        plaque_x1 = x1 + px
        plaque_y1 = y1 + py
        plaque_x2 = plaque_x1 + pw
        plaque_y2 = plaque_y1 + ph

        plaque = frame[
            plaque_y1:plaque_y2,
            plaque_x1:plaque_x2
        ]

        texte = lire_matricule(plaque)

        # Cadre rouge : plaque
        cv2.rectangle(
            image,
            (plaque_x1, plaque_y1),
            (plaque_x2, plaque_y2),
            (0, 0, 255),
            3
        )

        etiquette = texte if texte else "PLAQUE NON LUE"

        cv2.putText(
            image,
            etiquette,
            (plaque_x1, max(plaque_y1 - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65,
            (0, 0, 255),
            2
        )

        if texte and not matricule_detecte:
            matricule_detecte = texte

    return image, matricule_detecte


# =====================================================
# FIN
# =====================================================
