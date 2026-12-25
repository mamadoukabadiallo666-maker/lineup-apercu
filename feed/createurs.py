"""Programme Créateurs de LineUp : classement mensuel et récompenses.

Principe : les commerces partenaires paient pour être vus sur LineUp ; une
partie de cet argent récompense chaque mois les membres dont les publications
publiques ont été le plus vues et commentées. LineUp ne paie ni les « j'aime »
ni les inscriptions.

Points : 1 par vue, 3 par commentaire reçu, 1 par réaction reçue.
Une vue = une publication affichée dans le fil d'une personne (ou ouverte par
elle), comptée une seule fois par personne et par jour.
"""
from datetime import date, datetime, time

from django.db import connection
from django.db.models import Count
from django.utils import timezone

from .models import Post

CLE_ACTIF = "createurs_actif"
CLE_PRIX = {1: "createurs_prix_1", 2: "createurs_prix_2", 3: "createurs_prix_3"}
PRIX_DEFAUT = {1: 150000, 2: 100000, 3: 50000}

POINTS_VUE = 1
POINTS_COMMENTAIRE = 3
POINTS_REACTION = 1

MOIS_FR = [
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
]

_ENSURED = False


def ensure_postview_table():
    """Crée la table des vues si elle manque (la migration fait déjà le travail)."""
    global _ENSURED
    if _ENSURED:
        return True
    from .models import PostView

    try:
        if PostView._meta.db_table in set(connection.introspection.table_names()):
            _ENSURED = True
            return True
        with connection.schema_editor() as editor:
            editor.create_model(PostView)
        _ENSURED = True
        return True
    except Exception:
        return False


def bornes_du_mois(jour=None):
    """Début (inclus) et fin (exclue) du mois en cours, en heure de Conakry."""
    jour = jour or timezone.localdate()
    debut = date(jour.year, jour.month, 1)
    if debut.month == 12:
        fin = date(debut.year + 1, 1, 1)
    else:
        fin = date(debut.year, debut.month + 1, 1)
    fuseau = timezone.get_current_timezone()
    return (
        timezone.make_aware(datetime.combine(debut, time.min), fuseau),
        timezone.make_aware(datetime.combine(fin, time.min), fuseau),
    )


def mois_en_francais(jour=None):
    jour = jour or timezone.localdate()
    return MOIS_FR[jour.month - 1] + " " + str(jour.year)


def montant_lisible(valeur):
    """150000 → « 150 000 GNF »."""
    try:
        return ("{:,.0f}".format(float(valeur))).replace(",", " ").replace("\u202f", " ") + " GNF"
    except Exception:
        return "0 GNF"


def classement(jour=None, limite=10):
    """Membres classés pour le mois (publications publiques seulement)."""
    ensure_postview_table()
    debut, fin = bornes_du_mois(jour)
    try:
        lignes = list(
            Post.objects.filter(
                created_at__gte=debut, created_at__lt=fin, audience="public"
            )
            .values("author_id", "author__username", "author__profile__name")
            .annotate(
                nb_publications=Count("id", distinct=True),
                vues=Count("views__id", distinct=True),
                commentaires=Count("comments__id", distinct=True),
                reactions=Count("reactions__id", distinct=True),
            )
        )
    except Exception:
        return []
    resultat = []
    for ligne in lignes:
        score = (
            ligne["vues"] * POINTS_VUE
            + ligne["commentaires"] * POINTS_COMMENTAIRE
            + ligne["reactions"] * POINTS_REACTION
        )
        resultat.append({
            "rang": 0,
            "nom": ligne.get("author__profile__name") or ligne["author__username"],
            "username": ligne["author__username"],
            "publications": ligne["nb_publications"],
            "vues": ligne["vues"],
            "commentaires": ligne["commentaires"],
            "reactions": ligne["reactions"],
            "score": score,
        })
    resultat.sort(key=lambda r: (-r["score"], -r["vues"], -r["commentaires"], (r["nom"] or "").lower()))
    for i, ligne in enumerate(resultat, start=1):
        ligne["rang"] = i
    return resultat[:limite] if limite else resultat


def _entier(brut, defaut=0):
    texte = str(brut or "").replace(" ", "").replace("\u202f", "").replace("\u00a0", "").strip()
    try:
        return max(0, int(texte))
    except (TypeError, ValueError):
        return defaut


def lire_reglages():
    """Réglages du programme : actif ou non, montants des 3 récompenses."""
    try:
        from accounts.monitoring import setting_get
    except Exception:
        return {"actif": True, "prix": dict(PRIX_DEFAUT)}
    actif = str(setting_get(CLE_ACTIF, "1")) != "0"
    prix = {}
    for place, cle in CLE_PRIX.items():
        prix[place] = _entier(setting_get(cle, ""), PRIX_DEFAUT[place])
    return {"actif": actif, "prix": prix}


def enregistrer_reglages(actif, montants):
    """Enregistre les réglages saisis dans l'administration."""
    from accounts.monitoring import setting_set

    setting_set(CLE_ACTIF, "1" if actif else "0")
    for place, cle in CLE_PRIX.items():
        setting_set(cle, str(_entier(montants.get(place, PRIX_DEFAUT[place]), PRIX_DEFAUT[place])))
    return True


def ma_situation(user, jour=None):
    """Position d'un membre dans le classement du mois (pour « Mes statistiques »)."""
    reglages = lire_reglages()
    prix = reglages["prix"]
    situation = {
        "actif": reglages["actif"],
        "mois": mois_en_francais(jour),
        "total": 0,
        "participe": False,
        "rang": 0,
        "score": 0,
        "vues": 0,
        "commentaires": 0,
        "reactions": 0,
        "publications": 0,
        "recompense": "",
        "recompense_valeur": 0,
        "prix_1": montant_lisible(prix.get(1, 0)),
        "prix_2": montant_lisible(prix.get(2, 0)),
        "prix_3": montant_lisible(prix.get(3, 0)),
        "points_podium": 0,
        "progression": 0,
        "devant_nom": "",
        "devant_points": 0,
    }
    try:
        tous = classement(jour=jour, limite=0)
    except Exception:
        tous = []
    situation["total"] = len(tous)
    pseudo = getattr(user, "username", "")
    index = None
    for i, ligne in enumerate(tous):
        if ligne["username"] == pseudo:
            index = i
            break
    if index is not None:
        mien = tous[index]
        situation.update({
            "participe": True,
            "rang": mien["rang"],
            "score": mien["score"],
            "vues": mien["vues"],
            "commentaires": mien["commentaires"],
            "reactions": mien["reactions"],
            "publications": mien["publications"],
        })
        if mien["rang"] <= 3 and reglages["actif"] and prix.get(mien["rang"], 0) > 0:
            situation["recompense_valeur"] = prix[mien["rang"]]
            situation["recompense"] = montant_lisible(prix[mien["rang"]])
        if mien["rang"] > 3 and len(tous) >= 3:
            troisieme = tous[2]
            situation["points_podium"] = max(1, troisieme["score"] - mien["score"] + 1)
            cible = max(1, troisieme["score"] + 1)
            situation["progression"] = min(99, int(mien["score"] * 100 / cible)) if mien["score"] else 0
        elif mien["rang"] <= 3:
            situation["progression"] = 100
        if mien["rang"] > 1:
            dev = tous[index - 1]
            situation["devant_nom"] = dev["nom"]
            situation["devant_points"] = max(1, dev["score"] - mien["score"] + 1)
    return situation
