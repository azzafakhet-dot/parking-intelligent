
import cv2

# Ouvrir la caméra
camera = cv2.VideoCapture(0)

if not camera.isOpened():
    print("Erreur : Impossible d'ouvrir la caméra")
else:
    print("Caméra ouverte avec succès !")

    while True:
        ret, frame = camera.read()

        if not ret:
            print("Erreur de capture")
            break

        cv2.imshow("Camera - Parking Intelligent", frame)

        # Appuyer sur Q pour quitter
        if cv2.waitKey(1) & 0xFF == ord('q'):
            break

camera.release()
cv2.destroyAllWindows()
