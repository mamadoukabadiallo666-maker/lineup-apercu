"""Assistant LineUp : aide à l'écriture, traduction et réponses proposées.

L'assistant s'appuie sur l'IA Google Gemini. La clé est saisie par
l'administrateur dans Administration -> Assistant, puis chiffrée avant
d'être enregistrée. Sans clé, l'assistant reste simplement inactif : rien
ne casse dans le reste de LineUp.
"""
import json
import os
import urllib.error
import urllib.request

MODELES = ["gemini-3.5-flash-lite", "gemini-3.6-flash", "gemini-3.8-flash", "gemini-2.5-flash-lite", "gemini-2.5-flash", "gemini-2.0-flash"]
LONGUEUR_MAX = 1500

LANGUES = [
    "anglais", "français", "arabe", "espagnol", "portugais", "allemand",
    "italien", "chinois", "turc", "russe", "néerlandais", "malgache",
    "peul", "malinké", "soussou",
]

ACTIONS = {
    "ameliorer": "Écrire mieux",
    "traduire": "Traduire",
    "repondre": "Réponses proposées",
}


class AssistantError(Exception):
    """Erreur lisible à montrer directement à l'utilisateur."""


def _setting(key):
    try:
        from .monitoring import setting_get

        return setting_get(key, "") or ""
    except Exception:
        return ""


def get_assistant_key():
    token = (_setting("assistant_key") or "").strip()
    if not token:
        token = (os.environ.get("GEMINI_API_KEY", "") or "").strip()
    if not token:
        return ""
    if token.startswith("gAAAA"):
        try:
            from config.mail_backend import decrypt_password

            return (decrypt_password(token) or "").strip()
        except Exception:
            return ""
    return token


def assistant_configured():
    return bool(get_assistant_key())


def save_assistant_key(raw):
    from config.mail_backend import encrypt_password
    from .monitoring import setting_set

    raw = "".join((raw or "").split()).strip('"').strip("'")
    return setting_set("assistant_key", encrypt_password(raw))


def delete_assistant_key():
    from .monitoring import setting_set

    return setting_set("assistant_key", "")


def _extract_text(data):
    try:
        candidates = data.get("candidates") or []
        for cand in candidates:
            content = cand.get("content") or {}
            parts = content.get("parts") or []
            joined = "".join(str(p.get("text") or "") for p in parts).strip()
            if joined:
                return joined
    except Exception:
        pass
    return ""


def _generate(system, prompt, max_tokens=900):
    key = get_assistant_key()
    if not key:
        raise AssistantError(
            "L'assistant n'est pas encore activé. L'administrateur doit enregistrer sa clé Google AI dans Administration → Assistant."
        )
    body = {
        "system_instruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": 0.6, "maxOutputTokens": max_tokens},
    }
    payload = json.dumps(body).encode("utf-8")
    last_error = ""
    for model in MODELES:
        url = "https://generativelanguage.googleapis.com/v1beta/models/" + model + ":generateContent"
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
        except urllib.error.HTTPError as exc:
            raw = ""
            try:
                raw = exc.read().decode("utf-8", "replace")
            except Exception:
                pass
            if exc.code == 404:
                last_error = "modele"
                continue
            if exc.code in (400, 401, 403):
                raise AssistantError(
                    "Google a refusé la clé de l'assistant. L'administrateur doit vérifier la clé dans Administration → Assistant."
                )
            if exc.code == 429:
                raise AssistantError("L'assistant a atteint sa limite pour aujourd'hui. Réessaie plus tard.")
            raise AssistantError("L'assistant n'a pas pu répondre (erreur Google " + str(exc.code) + "). Réessaie dans un instant.")
        except Exception:
            raise AssistantError("Impossible de joindre l'assistant pour le moment. Vérifie la connexion et réessaie.")
        text = _extract_text(data)
        if text:
            return text.strip()
        last_error = "vide"
    if last_error == "modele":
        raise AssistantError("Le modèle d'IA n'est pas disponible pour le moment.")
    raise AssistantError("L'assistant n'a pas répondu. Réessaie dans un instant.")


def assistant_action(action, text, langue="anglais"):
    """Retourne (texte de la réponse, langue utilisée) pour l'action demandée."""
    text = (text or "").strip()
    if action not in ACTIONS:
        raise AssistantError("Demande inconnue.")
    if not text:
        raise AssistantError("Écris d'abord un texte.")
    if len(text) > LONGUEUR_MAX:
        raise AssistantError(
            "Le texte est trop long : l'assistant accepte jusqu'à " + str(LONGUEUR_MAX) + " caractères."
        )
    if action == "ameliorer":
        system = (
            "Tu es l'assistant d'écriture de LineUp, un réseau social francophone. "
            "Réécris le texte fourni par l'utilisateur pour le rendre clair, naturel et sans faute, "
            "en gardant exactement le même sens et le même ton. N'ajoute aucun fait, aucune signature "
            "et rien qui ne soit déjà dans le texte. Réponds uniquement par le texte réécrit."
        )
        return _generate(system, text), ""
    if action == "traduire":
        langue = (langue or "anglais").strip().lower()
        if langue not in LANGUES:
            langue = "anglais"
        system = (
            "Tu es traducteur. Traduis le texte de l'utilisateur en " + langue + ", "
            "dans un français simple et naturel. Réponds uniquement par la traduction, sans commentaire."
        )
        return _generate(system, text), langue
    system = (
        "Tu es l'assistant de LineUp. Propose trois réponses courtes, naturelles et cordiales, "
        "en français, au message reçu par l'utilisateur. Numérote-les simplement 1. 2. 3. "
        "Réponds uniquement par ces trois propositions."
    )
    return _generate(system, "Message reçu :\n" + text), ""
