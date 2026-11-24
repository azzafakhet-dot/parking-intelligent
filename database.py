
import sqlite3
from datetime import datetime

# --------------------------------
# Connexion a la base de donnees
# --------------------------------

def connecter():
    return sqlite3.connect("parking.db")


# --------------------------------
# Creation de la table
# --------------------------------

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


# --------------------------------
# Verifier si le vehicule est deja present
# --------------------------------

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


# --------------------------------
# Enregistrer l'entree
# --------------------------------

def enregistrer_entree(matricule):

    matricule = matricule.strip()

    if not matricule:
        print("Matricule invalide !")
        return False

    # Verifier si le vehicule est deja dans le parking
    if vehicule_deja_present(matricule):

        print("Attention : ce vehicule est deja dans le parking !")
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


# --------------------------------
# Enregistrer la sortie
# --------------------------------

def enregistrer_sortie(matricule):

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

        print("Vehicule non trouve ou deja sorti !")

    else:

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

        print("Sortie enregistree :", matricule)
        print("Heure de sortie :", date_sortie)
        print(
            "Duree de stationnement :",
            round(duree, 2),
            "minutes"
        )

    conn.close()


# --------------------------------
# Afficher les vehicules
# --------------------------------

def afficher_vehicules():

    conn = connecter()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM vehicules")

    vehicules = cursor.fetchall()

    print("\nLISTE DES VEHICULES")
    print("-------------------")

    if not vehicules:
        print("Aucun vehicule enregistre.")

    for voiture in vehicules:
        print(voiture)

    conn.close()


# --------------------------------
# Menu de test
# --------------------------------

def menu():

    while True:

        print("\n===== GESTION PARKING =====")
        print("1. Enregistrer une entree")
        print("2. Enregistrer une sortie")
        print("3. Afficher les vehicules")
        print("4. Quitter")

        choix = input("Votre choix : ")

        if choix == "1":

            matricule = input("Matricule : ").strip()

            if matricule:
                enregistrer_entree(matricule)
            else:
                print("Matricule invalide !")

        elif choix == "2":

            matricule = input("Matricule : ").strip()

            if matricule:
                enregistrer_sortie(matricule)
            else:
                print("Matricule invalide !")

        elif choix == "3":

            afficher_vehicules()

        elif choix == "4":

            print("Fin du programme.")
            break

        else:

            print("Choix invalide !")


# --------------------------------
# Programme principal
# --------------------------------

if __name__ == "__main__":

    creer_table()
    menu()
