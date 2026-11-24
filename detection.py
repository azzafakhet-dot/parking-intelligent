
import cv2
import pytesseract
from tkinter import filedialog
from ultralytics import YOLO

# Configuration Tesseract OCR
pytesseract.pytesseract.tesseract_cmd = (
    r"C:\Program Files\Tesseract-OCR\tesseract.exe"
)

# Charger YOLO
model = YOLO("yolo11n.pt")

# Charger le detecteur de plaques
plate_cascade = cv2.CascadeClassifier(
    cv2.data.haarcascades +
    "haarcascade_russian_plate_number.xml"
)

if plate_cascade.empty():
    raise RuntimeError("Detecteur de plaques introuvable")


# Detection de secours par contours
def detecter_plaque_contours(zone):

    zh, zw = zone.shape[:2]

    if zh < 20 or zw < 60:
        return None

    gray = cv2.cvtColor(zone, cv2.COLOR_BGR2GRAY)
    blur = cv2.bilateralFilter(gray, 11, 17, 17)
    edges = cv2.Canny(blur, 30, 180)

    kernel = cv2.getStructuringElement(
        cv2.MORPH_RECT, (5, 3)
    )

    closed = cv2.morphologyEx(
        edges, cv2.MORPH_CLOSE, kernel
    )

    contours, _ = cv2.findContours(
        closed,
        cv2.RETR_EXTERNAL,
        cv2.CHAIN_APPROX_SIMPLE
    )

    meilleur = None
    meilleur_score = float("inf")

    for cnt in contours:

        px, py, pw, ph = cv2.boundingRect(cnt)

        if pw < 60 or ph < 15:
            continue

        ratio = pw / float(ph)

        if not 2.2 <= ratio <= 6.5:
            continue

        aire = pw * ph
        aire_zone = zw * zh

        if aire < aire_zone * 0.01 or aire > aire_zone * 0.35:
            continue

        centre_x = (px + pw / 2.0) / zw
        centre_y = (py + ph / 2.0) / zh

        if not 0.22 <= centre_x <= 0.78:
            continue

        score = (
            abs(centre_x - 0.5) * 1.5
            + abs(centre_y - 0.5) * 0.5
        )

        if score < meilleur_score:
            meilleur_score = score
            meilleur = (px, py, pw, ph)

    return meilleur


# Lecture de la plaque avec OCR
def lire_matricule(plaque):

    if plaque is None or plaque.size == 0:
        return ""

    gray = cv2.cvtColor(plaque, cv2.COLOR_BGR2GRAY)

    gray = cv2.resize(
        gray,
        None,
        fx=4,
        fy=4,
        interpolation=cv2.INTER_CUBIC
    )

    gray = cv2.bilateralFilter(gray, 9, 75, 75)

    processed = cv2.threshold(
        gray,
        0,
        255,
        cv2.THRESH_BINARY + cv2.THRESH_OTSU
    )[1]

    texte = pytesseract.image_to_string(
        processed,
        config="--oem 3 --psm 7"
    )

    return " ".join(texte.split())


# Detection principale
def detecter(frame):

    original = frame.copy()
    h_img, w_img = frame.shape[:2]
    matricule_detecte = ""

    results = model(
        frame,
        conf=0.50,
        verbose=False
    )

    voitures = []

    for result in results:

        for box in result.boxes:

            class_id = int(box.cls[0])

            if class_id != 2:
                continue

            confiance = float(box.conf[0])

            x1, y1, x2, y2 = map(
                int, box.xyxy[0]
            )

            largeur = x2 - x1
            hauteur = y2 - y1

            if largeur < 100 or hauteur < 60:
                continue

            voitures.append(
                (confiance, largeur * hauteur,
                 x1, y1, x2, y2)
            )

    if not voitures:
        print("Aucune voiture detectee")
        return frame, ""

    voiture = max(voitures, key=lambda v: v[1])

    _, _, x1, y1, x2, y2 = voiture

    x1 = max(0, x1)
    y1 = max(0, y1)
    x2 = min(w_img, x2)
    y2 = min(h_img, y2)

    vehicle = original[y1:y2, x1:x2]

    if vehicle.size == 0:
        return frame, ""

    # Cadre vert autour de la voiture
    cv2.rectangle(
        frame, (x1, y1), (x2, y2),
        (0, 255, 0), 3
    )

    cv2.putText(
        frame, "CAR",
        (x1, max(y1 - 10, 25)),
        cv2.FONT_HERSHEY_SIMPLEX,
        0.8, (0, 255, 0), 2
    )

    # Chercher la plaque
    vh, vw = vehicle.shape[:2]

    start_y = int(vh * 0.55)
    end_y = int(vh * 0.95)

    zone = vehicle[start_y:end_y, :]

    gray = cv2.cvtColor(zone, cv2.COLOR_BGR2GRAY)

    plaques = plate_cascade.detectMultiScale(
        gray,
        scaleFactor=1.05,
        minNeighbors=3,
        minSize=(60, 16)
    )

    candidats = []

    for px, py, pw, ph in plaques:

        ratio = pw / float(ph)

        if not 2.2 <= ratio <= 6.5:
            continue

        centre_x = (px + pw / 2.0) / vw
        position_y = (
            (py + ph / 2.0) / max(1, zone.shape[0])
        )

        if not 0.20 <= centre_x <= 0.80:
            continue

        if not 0.10 <= position_y <= 0.90:
            continue

        score = (
            abs(centre_x - 0.5)
            + abs(position_y - 0.55) * 0.5
        )

        candidats.append((score, px, py, pw, ph))

    plaque_box = None

    if candidats:
        _, px, py, pw, ph = min(
            candidats, key=lambda c: c[0]
        )
        plaque_box = (px, py, pw, ph)
    else:
        plaque_box = detecter_plaque_contours(zone)

    # Lire la plaque
    if plaque_box is not None:

        px, py, pw, ph = plaque_box

        plaque_x1 = x1 + px
        plaque_y1 = y1 + start_y + py
        plaque_x2 = plaque_x1 + pw
        plaque_y2 = plaque_y1 + ph

        plaque_x1 = max(0, plaque_x1)
        plaque_y1 = max(0, plaque_y1)
        plaque_x2 = min(w_img, plaque_x2)
        plaque_y2 = min(h_img, plaque_y2)

        plaque = original[
            plaque_y1:plaque_y2,
            plaque_x1:plaque_x2
        ]

        matricule_detecte = lire_matricule(plaque).strip()

        print("Matricule detectee :", matricule_detecte)

        cv2.rectangle(
            frame,
            (plaque_x1, plaque_y1),
            (plaque_x2, plaque_y2),
            (0, 0, 255), 3
        )

        etiquette = (
            "PLAQUE: " + matricule_detecte
            if matricule_detecte
            else "PLAQUE NON LUE"
        )

        cv2.putText(
            frame,
            etiquette,
            (plaque_x1, max(plaque_y1 - 10, 25)),
            cv2.FONT_HERSHEY_SIMPLEX,
            0.65, (0, 0, 255), 2
        )

    else:
        print("Plaque non detectee")

    return frame, matricule_detecte


# Choisir une image et lancer la detection
def detecter_image(parent=None):

    chemin = filedialog.askopenfilename(
        parent=parent,
        title="Choisir une image",
        filetypes=[
            ("Images", "*.jpg *.jpeg *.png")
        ]
    )

    if not chemin:
        print("Aucune image selectionnee")
        return ""

    image = cv2.imread(chemin)

    if image is None:
        print("Erreur de lecture de l'image")
        return ""

    resultat, matricule = detecter(image)

    cv2.imshow("Parking Intelligent", resultat)
    cv2.waitKey(0)
    cv2.destroyAllWindows()

    return matricule

