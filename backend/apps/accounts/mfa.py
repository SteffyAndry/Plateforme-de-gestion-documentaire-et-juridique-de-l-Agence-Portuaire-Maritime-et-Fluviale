"""Second facteur d'authentification (TOTP) des comptes administrateurs.

Cahier des charges §22 (authentification renforcée des administrateurs) et §41 (secrets).

- Obligatoire pour l'administrateur applicatif, l'administrateur système et les
  superutilisateurs lorsque MFA_ADMIN_OBLIGATOIRE est vrai.
- Le secret TOTP est chiffré en base (Fernet). Clé : MFA_CLE, sinon dérivée de SECRET_KEY.
- Anti-rejeu : un code déjà accepté (ou plus ancien) est refusé.
- Les codes de secours sont à usage unique ; seule leur empreinte HMAC est stockée.
- Entre le mot de passe et le second facteur, aucune session n'est ouverte : l'état « en attente »
  est gardé dans la session pendant VALIDITE_ATTENTE.
"""

import base64
import hashlib
import hmac
import secrets
import time
from datetime import timedelta

import pyotp
import segno
from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.contrib.auth import login
from django.db import transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.audit.services import journaliser

from . import roles
from .models import AppareilTOTP, CodeSecours, Utilisateur

ROLES_EXIGEANT = frozenset({roles.ADMIN_APPLICATIF, roles.ADMIN_SYSTEME})
EMETTEUR = "JDoc APMF"
PAS = 30
FENETRE = 1
NOMBRE_CODES_SECOURS = 10
ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"
CLE_SESSION = "mfa_en_attente"
VALIDITE_ATTENTE = timedelta(minutes=5)
BACKEND = "apps.accounts.backends.BackendAvecExpiration"
CHIFFRES = frozenset("0123456789")


class ErreurMfa(Exception):
    """Opération impossible (message destiné à l'utilisateur)."""


class CodeInvalide(ErreurMfa):
    """Code TOTP incorrect, déjà utilisé ou hors fenêtre."""


# --------------------------------------------------------------------------- #
# Règle : qui doit utiliser le second facteur
# --------------------------------------------------------------------------- #

def obligatoire():
    return bool(getattr(settings, "MFA_ADMIN_OBLIGATOIRE", False))


def est_exige(utilisateur):
    if not obligatoire():
        return False

    # Les rôles admin_app et admin_sys utilisent désormais un second
    # mot de passe. Le TOTP reste obligatoire pour les superutilisateurs
    # distincts, notamment le compte APMF.
    if roles.roles_de(utilisateur) & ROLES_EXIGEANT:
        return False

    return bool(getattr(utilisateur, "is_superuser", False))


# --------------------------------------------------------------------------- #
# Chiffrement du secret et empreinte des codes de secours
# --------------------------------------------------------------------------- #

def _fernet():
    graine = getattr(settings, "MFA_CLE", "") or settings.SECRET_KEY
    cle = base64.urlsafe_b64encode(hashlib.sha256(("jdoc-mfa:" + graine).encode()).digest())
    return Fernet(cle)


def chiffrer(secret):
    return _fernet().encrypt(secret.encode()).decode()


def dechiffrer(jeton):
    try:
        return _fernet().decrypt(jeton.encode()).decode()
    except InvalidToken as erreur:
        raise ErreurMfa(
            "Secret illisible (clé modifiée) : réinitialisez le second facteur de ce compte."
        ) from erreur


def _empreinte_code(code):
    normalise = "".join(c for c in (code or "").upper() if c.isalnum())
    return hmac.new(
        settings.SECRET_KEY.encode(), ("code-secours:" + normalise).encode(), hashlib.sha256
    ).hexdigest()


# --------------------------------------------------------------------------- #
# Codes TOTP
# --------------------------------------------------------------------------- #

def appareil_confirme(utilisateur):
    return AppareilTOTP.objects.filter(utilisateur=utilisateur, confirme=True).first()


def _compteur_valide(appareil, code):
    """Compteur du code s'il est valide et plus récent que le dernier accepté, sinon None."""
    saisi = "".join(c for c in (code or "") if c in CHIFFRES)
    if len(saisi) != 6:
        return None
    totp = pyotp.TOTP(dechiffrer(appareil.secret_chiffre), interval=PAS)
    courant = int(time.time() // PAS)
    trouve = None
    for compteur in range(courant - FENETRE, courant + FENETRE + 1):
        correspond = hmac.compare_digest(totp.generate_otp(compteur), saisi)
        if correspond and compteur > appareil.dernier_compteur:
            trouve = compteur
    return trouve


def verifier_code(utilisateur, code):
    try:
        with transaction.atomic():
            appareil = (
                AppareilTOTP.objects.select_for_update()
                .filter(utilisateur=utilisateur, confirme=True)
                .first()
            )
            if appareil is None:
                return False
            compteur = _compteur_valide(appareil, code)
            if compteur is None:
                return False
            appareil.dernier_compteur = compteur
            appareil.save(update_fields=["dernier_compteur"])
            return True
    except ErreurMfa:
        return False


# --------------------------------------------------------------------------- #
# Activation
# --------------------------------------------------------------------------- #

def preparer_activation(utilisateur):
    if appareil_confirme(utilisateur) is not None:
        raise ErreurMfa("Le second facteur est déjà activé sur ce compte.")
    secret = pyotp.random_base32()
    AppareilTOTP.objects.update_or_create(
        utilisateur=utilisateur,
        defaults={
            "secret_chiffre": chiffrer(secret),
            "confirme": False,
            "confirme_le": None,
            "dernier_compteur": 0,
            "cree_le": timezone.now(),
        },
    )
    nom = utilisateur.get_username()
    uri = pyotp.TOTP(secret, interval=PAS).provisioning_uri(name=nom, issuer_name=EMETTEUR)
    qr = segno.make(uri, error="m").svg_data_uri(
        scale=5, border=2, dark="#111827", light="#ffffff"
    )
    return {"secret": secret, "qr": qr, "emetteur": EMETTEUR, "compte": nom}


def _nouveau_code():
    brut = "".join(secrets.choice(ALPHABET) for _ in range(10))
    return f"{brut[:5]}-{brut[5:]}"


def generer_codes_secours(utilisateur):
    CodeSecours.objects.filter(utilisateur=utilisateur).delete()
    codes = []
    while len(codes) < NOMBRE_CODES_SECOURS:
        code = _nouveau_code()
        if code not in codes:
            codes.append(code)
    CodeSecours.objects.bulk_create(
        [CodeSecours(utilisateur=utilisateur, empreinte=_empreinte_code(c)) for c in codes]
    )
    return codes


def confirmer_activation(utilisateur, code, request=None):
    """Valide l'activation avec un premier code ; renvoie les codes de secours (affichés une fois)."""
    with transaction.atomic():
        appareil = (
            AppareilTOTP.objects.select_for_update()
            .filter(utilisateur=utilisateur, confirme=False)
            .first()
        )
        if appareil is None:
            raise ErreurMfa("Aucune activation en cours : recommencez.")
        compteur = _compteur_valide(appareil, code)
        if compteur is None:
            raise CodeInvalide("Code incorrect.")
        appareil.confirme = True
        appareil.confirme_le = timezone.now()
        appareil.dernier_compteur = compteur
        appareil.save(update_fields=["confirme", "confirme_le", "dernier_compteur"])
        codes = generer_codes_secours(utilisateur)
        journaliser(
            AuditLog.Action.CREATION,
            utilisateur=utilisateur,
            objet=appareil,
            request=request,
            nouvelle_valeur={"mfa": "activation", "codes_secours": len(codes)},
        )
    return codes


# --------------------------------------------------------------------------- #
# Codes de secours
# --------------------------------------------------------------------------- #

def utiliser_code_secours(utilisateur, code):
    with transaction.atomic():
        ligne = (
            CodeSecours.objects.select_for_update()
            .filter(
                utilisateur=utilisateur,
                empreinte=_empreinte_code(code),
                utilise_le__isnull=True,
            )
            .first()
        )
        if ligne is None:
            return False
        ligne.utilise_le = timezone.now()
        ligne.save(update_fields=["utilise_le"])
        return True


def codes_restants(utilisateur):
    return CodeSecours.objects.filter(utilisateur=utilisateur, utilise_le__isnull=True).count()


# --------------------------------------------------------------------------- #
# État « mot de passe validé, second facteur attendu »
# --------------------------------------------------------------------------- #

def ouvrir_attente(request, utilisateur):
    request.session.pop("mfa_ok", None)
    request.session.pop("double_mdp_ok", None)
    request.session.pop("double_mdp_en_attente", None)
    request.session[CLE_SESSION] = {"uid": utilisateur.pk, "ts": time.time()}


def utilisateur_en_attente(request):
    donnees = request.session.get(CLE_SESSION)
    if not isinstance(donnees, dict):
        return None
    ecoule = time.time() - float(donnees.get("ts", 0))
    if ecoule > VALIDITE_ATTENTE.total_seconds():
        request.session.pop(CLE_SESSION, None)
        return None
    utilisateur = Utilisateur.objects.filter(pk=donnees.get("uid"), is_active=True).first()
    if utilisateur is None or utilisateur.est_expire() or not est_exige(utilisateur):
        request.session.pop(CLE_SESSION, None)
        return None
    return utilisateur


def demarrer_second_facteur(request, utilisateur):
    ouvrir_attente(request, utilisateur)
    return {"mfa": "verification" if appareil_confirme(utilisateur) else "activation"}


def terminer_connexion(request, utilisateur):
    """Ouvre la session (événement CONNEXION journalisé par le signal) et la marque vérifiée."""
    request.session.pop(CLE_SESSION, None)
    login(request, utilisateur, backend=BACKEND)
    request.session["mfa_ok"] = True