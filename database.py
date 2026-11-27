
import os
import sqlite3
from datetime import datetime


# ==========================================
# CONFIGURATION
# ==========================================

DOSSIER_PROJET = os.path.dirname(os.path.abspath(__file__))

CHEMIN_BASE = os.path.join(
    DOSSIER_PROJET,
    "parking.db"
)

CAPACITE_PARKING = 20


# ==========================================
# CONNEXION A LA BASE DE DONNEES
# ==========================================

def connecter():
    return sqlite3.connect(CHEMIN_BASE)


# ==========================================
# CREATION DE LA TABLE
# ==========================================

def creer_table():

    conn = connecter()
    cursor = conn.cursor()

    cursor.execute("""
        CREATE TABLE IF NOT EXISTS vehicules (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            matricule TEXT NOT NULL,
            date_entree TEXT NOT NULL,
            date_sortie TEXT,
            duree REAL
        )
    """)

    conn.commit()
    conn.close()

    print("Base de donnees prete !")


# ==========================================
# VERIFIER VEHICULE DEJA PRESENT
# ==========================================

def vehicule_deja_present(matricule):

    conn = connecter()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id
        FROM vehicules
        WHERE UPPER(TRIM(matricule)) = UPPER(TRIM(?))
        AND date_sortie IS NULL
        LIMIT 1
    """, (matricule,))

    vehicule = cursor.fetchone()

    conn.close()

    return vehicule is not None


# ==========================================
# ENREGISTRER ENTREE
# ==========================================

def enregistrer_entree(matricule):

    matricule = matricule.strip().upper()

    if not matricule:
        return False

    if vehicule_deja_present(matricule):
        return False

    conn = connecter()
    cursor = conn.cursor()

    date_entree = datetime.now().strftime(
        "%Y-%m-%d %H:%M:%S"
    )

    cursor.execute("""
        INSERT INTO vehicules (matricule, date_entree)
        VALUES (?, ?)
    """, (matricule, date_entree))

    conn.commit()
    conn.close()

    print("Entree enregistree :", matricule)

    return True


# ==========================================
# ENREGISTRER SORTIE
# ==========================================

def enregistrer_sortie(matricule):

    matricule = matricule.strip().upper()

    if not matricule:
        return False

    conn = connecter()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT id, date_entree
        FROM vehicules
        WHERE UPPER(TRIM(matricule)) = UPPER(TRIM(?))
        AND date_sortie IS NULL
        ORDER BY id ASC
        LIMIT 1
    """, (matricule,))

    vehicule = cursor.fetchone()

    if vehicule is None:
        conn.close()
        return False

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

    cursor.execute("""
        UPDATE vehicules
        SET date_sortie = ?, duree = ?
        WHERE id = ?
    """, (
        date_sortie,
        round(duree, 2),
        identifiant
    ))

    conn.commit()
    conn.close()

    print("Sortie enregistree :", matricule)

    return True

# ==========================================
# OBTENIR HISTORIQUE
# ==========================================

def obtenir_historique():

    conn = connecter()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            matricule,
            date_entree,
            date_sortie,
            duree
        FROM vehicules
        ORDER BY id DESC
    """)

    lignes = cursor.fetchall()

    conn.close()

    historique = []

    for ligne in lignes:

        matricule, entree, sortie, duree = ligne

        # DATE ET HEURE ENTREE
        if entree:
            date_entree, heure_entree = entree.split(" ", 1)
        else:
            date_entree = ""
            heure_entree = ""

        # DATE ET HEURE SORTIE
        if sortie:
            date_sortie, heure_sortie = sortie.split(" ", 1)
        else:
            date_sortie = ""
            heure_sortie = ""

        # DUREE DE STATIONNEMENT
        if duree is None or duree == "":
            duree_affichee = "En cours"

        else:
            try:
                duree_affichee = f"{float(duree):.2f} min"

            except (ValueError, TypeError):
                duree_affichee = str(duree)

        # AJOUTER A L'HISTORIQUE
        historique.append({

            "plaque": matricule,

            "date_entree": date_entree,

            "heure_entree": heure_entree,

            "date_sortie": date_sortie,

            "heure_sortie": heure_sortie,

            "duree": duree_affichee

        })

    return historique


# ==========================================
# OBTENIR STATISTIQUES
# ==========================================

def obtenir_statistiques():

    conn = connecter()
    cursor = conn.cursor()

    # VEHICULES PRESENTS
    cursor.execute("""
        SELECT COUNT(*)
        FROM vehicules
        WHERE date_sortie IS NULL
    """)

    presents = cursor.fetchone()[0]

    # VEHICULES SORTIS
    cursor.execute("""
        SELECT COUNT(*)
        FROM vehicules
        WHERE date_sortie IS NOT NULL
    """)

    sortis = cursor.fetchone()[0]

    conn.close()

    places_libres = max(
        0,
        CAPACITE_PARKING - presents
    )

    return {

        "total": CAPACITE_PARKING,

        "presents": presents,

        "sortis": sortis,

        "libres": places_libres

    }

# ==========================================
# AFFICHER VEHICULES
# ==========================================

def afficher_vehicules():

    historique = obtenir_historique()

    print("\n================================")
    print("       LISTE DES VEHICULES")
    print("================================")

    if not historique:

        print("Aucun vehicule enregistre.")

        return

    for voiture in historique:

        print("--------------------------------")

        print("Matricule :", voiture["plaque"])

        print("Date entree :", voiture["date_entree"])

        print("Heure entree :", voiture["heure_entree"])

        print("Date sortie :", voiture["date_sortie"])

        print("Heure sortie :", voiture["heure_sortie"])

        print("Duree :", voiture["duree"])

    print("--------------------------------")


# ==========================================
# PROGRAMME PRINCIPAL
# ==========================================

if __name__ == "__main__":

    creer_table()

    while True:

        print("\n================================")
        print("       GESTION PARKING")
        print("================================")

        print("1. Enregistrer une entree")

        print("2. Enregistrer une sortie")

        print("3. Afficher les vehicules")

        print("4. Afficher les statistiques")

        print("5. Quitter")

        choix = input("\nVotre choix : ").strip()

        # ENREGISTRER ENTREE
        if choix == "1":

            matricule = input(
                "Matricule : "
            ).strip()

            if enregistrer_entree(matricule):

                print("Entree enregistree avec succes.")

            else:

                print(
                    "Entree impossible : "
                    "vehicule deja present ou matricule invalide."
                )

        # ENREGISTRER SORTIE
        elif choix == "2":

            matricule = input(
                "Matricule : "
            ).strip()

            if enregistrer_sortie(matricule):

                print("Sortie enregistree avec succes.")

            else:

                print(
                    "Vehicule non trouve ou deja sorti."
                )

        # AFFICHER HISTORIQUE
        elif choix == "3":

            afficher_vehicules()

        # AFFICHER STATISTIQUES
        elif choix == "4":

            stats = obtenir_statistiques()

            print("\n===== STATISTIQUES PARKING =====")

            print("Capacite :", stats["total"])

            print("Vehicules presents :", stats["presents"])

            print("Vehicules sortis :", stats["sortis"])

            print("Places libres :", stats["libres"])

        # QUITTER
        elif choix == "5":

            print("Fin du programme.")

            break

        else:

            print("Choix invalide !")
