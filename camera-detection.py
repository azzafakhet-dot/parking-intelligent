
import cv2
import pytesseract
from ultralytics import YOLO

# Chemin de Tesseract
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

# Ouvrir la camera
camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Erreur : Impossible d'ouvrir la camera")

else:
    print("Camera ouverte avec succes !")
    print("Place une image de voiture devant la camera.")
    print("Appuie sur Q pour quitter.")

    while True:
        ret, frame = camera.read()

        if not ret:
            print("Erreur de capture")
            break

        # Detection des voitures avec YOLO
        results = model.predict(
            frame,
            classes=[2],
            conf=0.35,
            verbose=False
        )

        for result in results:
            for box in result.boxes:

                x1, y1, x2, y2 = map(
                    int, box.xyxy[0].tolist()
                )

                # Rectangle vert autour de la voiture
                cv2.rectangle(
                    frame,
                    (x1, y1),
                    (x2, y2),
                    (0, 255, 0),
                    3
                )

                cv2.putText(
                    frame,
                    "VOITURE",
                    (x1, max(y1 - 10, 20)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.8,
                    (0, 255, 0),
                    2
                )

                # Extraire la zone de la voiture
                voiture = frame[y1:y2, x1:x2]

                if voiture.size == 0:
                    continue

                # Conversion en niveaux de gris
                gris = cv2.cvtColor(
                    voiture,
                    cv2.COLOR_BGR2GRAY
                )

                # Detection de la plaque
                plaques = plate_cascade.detectMultiScale(
                    gris,
                    scaleFactor=1.1,
                    minNeighbors=4,
                    minSize=(30, 15)
                )

                for (px, py, pw, ph) in plaques:

                    # Rectangle rouge autour de la plaque
                    cv2.rectangle(
                        frame,
                        (x1 + px, y1 + py),
                        (x1 + px + pw, y1 + py + ph),
                        (0, 0, 255),
                        3
                    )

                    # Extraire la plaque
                    plaque = gris[
                        py:py + ph,
                        px:px + pw
                    ]

                    # Ameliorer la qualite
                    plaque = cv2.resize(
                        plaque,
                        None,
                        fx=3,
                        fy=3
                    )

                    plaque = cv2.threshold(
                        plaque,
                        0,
                        255,
                        cv2.THRESH_BINARY + cv2.THRESH_OTSU
                    )[1]

                    # Lecture OCR
                    matricule = pytesseract.image_to_string(
                        plaque,
                        config=(
                            "--psm 7 "
                            "-c tessedit_char_whitelist="
                            "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
                        )
                    )

                    matricule = matricule.strip()

                    # Afficher MATRICULE en rouge
                    if matricule:
                        cv2.putText(
                            frame,
                            "MATRICULE: " + matricule,
                            (x1 + px, y1 + py + ph + 25),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            0.8,
                            (0, 0, 255),
                            2
                        )

        # Afficher la camera
        cv2.imshow(
            "PARKING INTELLIGENT - DETECTION",
            frame
        )

        # Q pour quitter
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

# Fermer la camera
camera.release()
cv2.destroyAllWindows()
