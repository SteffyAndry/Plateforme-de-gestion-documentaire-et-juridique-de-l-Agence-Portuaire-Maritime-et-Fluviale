import hashlib
import hmac
import re

from pathlib import Path
from uuid import UUID

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured


FORMAT_SIGNATURE = "JDOC-PURGE-DOCUMENT-V1"
FORMAT_HEXADECIMAL = re.compile(r"^[0-9a-f]{64}$")


def charger_cle():
    """
    Charge la clé HMAC de 256 bits depuis le fichier protégé.

    La clé n'est jamais journalisée ni mise en cache.
    """
    chemin_configure = getattr(settings, "JDOC_PURGE_HMAC_KEY_FILE", "")

    if not chemin_configure:
        raise ImproperlyConfigured(
            "JDOC_PURGE_HMAC_KEY_FILE n'est pas configurée."
        )

    chemin = Path(chemin_configure).expanduser()

    try:
        valeur = chemin.read_text(encoding="ascii").strip()
    except OSError as erreur:
        raise ImproperlyConfigured(
            "Le fichier de clé HMAC de purge est inaccessible."
        ) from erreur

    if not FORMAT_HEXADECIMAL.fullmatch(valeur):
        raise ImproperlyConfigured(
            "Le fichier de clé HMAC doit contenir 64 caractères hexadécimaux."
        )

    cle = bytes.fromhex(valeur)

    if len(cle) != 32:
        raise ImproperlyConfigured(
            "La clé HMAC de purge doit contenir exactement 32 octets."
        )

    return cle


def _entier_positif(valeur, nom):
    if isinstance(valeur, bool):
        raise ValueError(f"{nom} doit être un entier positif.")

    try:
        resultat = int(valeur)
    except (TypeError, ValueError, OverflowError) as erreur:
        raise ValueError(f"{nom} doit être un entier positif.") from erreur

    if resultat <= 0 or str(resultat) != str(valeur).strip():
        raise ValueError(f"{nom} doit être un entier positif canonique.")

    return resultat


def _uuid_canonique(valeur, nom):
    try:
        return str(UUID(str(valeur)))
    except (ValueError, TypeError, AttributeError) as erreur:
        raise ValueError(f"{nom} doit être un UUID valide.") from erreur


def construire_message(
    transaction_id,
    document_id,
    document_public_id,
    acteur_id,
    nonce,
):
    """
    Construit le message ASCII signé.

    L'ordre et le séparateur font partie du protocole PostgreSQL :
    ils ne doivent pas être modifiés indépendamment dans les deux systèmes.
    """
    transaction_id = _entier_positif(transaction_id, "transaction_id")
    document_id = _entier_positif(document_id, "document_id")
    acteur_id = _entier_positif(acteur_id, "acteur_id")

    document_public_id = _uuid_canonique(
        document_public_id,
        "document_public_id",
    )
    nonce = _uuid_canonique(nonce, "nonce")

    message = "|".join(
        (
            FORMAT_SIGNATURE,
            str(transaction_id),
            str(document_id),
            document_public_id,
            str(acteur_id),
            nonce,
        )
    )

    return message.encode("ascii")


def signer_autorisation(
    transaction_id,
    document_id,
    document_public_id,
    acteur_id,
    nonce,
):
    """Produit la signature HMAC-SHA256 en hexadécimal minuscule."""
    message = construire_message(
        transaction_id,
        document_id,
        document_public_id,
        acteur_id,
        nonce,
    )

    return hmac.new(
        charger_cle(),
        message,
        hashlib.sha256,
    ).hexdigest()


def verifier_signature(
    signature,
    transaction_id,
    document_id,
    document_public_id,
    acteur_id,
    nonce,
):
    """Vérifie une signature sans exposer la clé secrète."""
    if not isinstance(signature, str):
        return False

    if not FORMAT_HEXADECIMAL.fullmatch(signature):
        return False

    attendue = signer_autorisation(
        transaction_id,
        document_id,
        document_public_id,
        acteur_id,
        nonce,
    )

    return hmac.compare_digest(attendue, signature)