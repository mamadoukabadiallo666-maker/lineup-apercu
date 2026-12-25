"""Chiffrement de bout en bout des discussions privées (clés publiques des appareils).

Chaque téléphone crée sa paire de clés (ECDH P-256) dans le navigateur ; seule la
clé publique est envoyée à LineUp, la clé privée ne quitte jamais l'appareil.
La table des clés est créée à la première utilisation (convention « ensure_ »).
"""

from django.db import connection

PREFIXES = ("lu1:", "lu3:", "lu4:")
PREFIXE = "lu1:"
TEXTE_CHIFFRE = "🔒 Message chiffré"


def ensure_cle_publique_table():
    with connection.cursor() as curseur:
        curseur.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_cle_publique (
                user_id INTEGER PRIMARY KEY,
                cle TEXT NOT NULL,
                mise_a_jour TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )


def enregistrer_cle(user_id, cle):
    ensure_cle_publique_table()
    with connection.cursor() as curseur:
        curseur.execute(
            """
            INSERT INTO chat_cle_publique (user_id, cle) VALUES (%s, %s)
            ON CONFLICT (user_id) DO UPDATE SET cle = EXCLUDED.cle, mise_a_jour = NOW()
            """,
            [user_id, cle],
        )


def lire_cle(user_id):
    ensure_cle_publique_table()
    with connection.cursor() as curseur:
        curseur.execute("SELECT cle FROM chat_cle_publique WHERE user_id = %s", [user_id])
        ligne = curseur.fetchone()
    return ligne[0] if ligne else ""


def est_chiffre(texte):
    return bool(texte) and str(texte).startswith(PREFIXES)


def apercu(texte, taille=None):
    """Texte lisible pour les aperçus (notification, liste) sans révéler le contenu chiffré."""
    if est_chiffre(texte):
        return TEXTE_CHIFFRE
    if taille is None:
        return texte or ""
    return (texte or "")[:taille]


def ensure_secours_table():
    """Cree la table de sauvegarde chiffree de la cle privee si besoin."""
    with connection.cursor() as curseur:
        curseur.execute(
            """
            CREATE TABLE IF NOT EXISTS chat_cle_secours (
                user_id INTEGER PRIMARY KEY,
                blob TEXT NOT NULL,
                mise_a_jour TIMESTAMPTZ NOT NULL DEFAULT NOW()
            )
            """
        )


def enregistrer_secours(user_id, blob):
    """Enregistre la sauvegarde chiffree (le serveur ne voit jamais le code ni la cle en clair)."""
    ensure_secours_table()
    with connection.cursor() as curseur:
        curseur.execute(
            """
            INSERT INTO chat_cle_secours (user_id, blob) VALUES (%s, %s)
            ON CONFLICT (user_id) DO UPDATE SET blob = EXCLUDED.blob, mise_a_jour = NOW()
            """,
            [user_id, blob],
        )


def lire_secours(user_id):
    """Renvoie la sauvegarde chiffree de l'utilisateur, ou une chaine vide."""
    ensure_secours_table()
    with connection.cursor() as curseur:
        curseur.execute("SELECT blob FROM chat_cle_secours WHERE user_id = %s", [user_id])
        ligne = curseur.fetchone()
    return ligne[0] if ligne else ""
