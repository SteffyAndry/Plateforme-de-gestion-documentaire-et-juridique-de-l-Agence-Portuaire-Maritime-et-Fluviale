"""Génération centralisée des codes documentaires."""

import re
import unicodedata

from django.core.exceptions import ObjectDoesNotExist

from apps.referentiels.models import TypeTexte


ABREVIATIONS_TYPES_TEXTE = {
    "constitution": "CON",
    "loi": "LOI",
    "ordonnance": "ORD",
    "decret": "DEC",
    "arrete": "ARR",
    "circulaire": "CIR",
    "decision": "DCS",
    "instruction": "INS",
    "reglement": "REG",
    "traite": "TRA",
    "convention": "CONV",
    "texte_international": "INT",
    "autre": "AUT",
}


def abreviation_type_texte(type_texte):
    """Retourne l'abréviation officielle du type de texte sélectionné."""
    if type_texte is None:
        return ""

    if isinstance(type_texte, str):
        code = type_texte.strip().lower()
        instance = (
            TypeTexte.objects.filter(code=code)
            .only("code", "libelle")
            .first()
        )
        libelle = instance.libelle if instance else code
    else:
        code = getattr(type_texte, "code", "") or ""
        libelle = getattr(type_texte, "libelle", "") or code

    if code in ABREVIATIONS_TYPES_TEXTE:
        return ABREVIATIONS_TYPES_TEXTE[code]

    normalise = unicodedata.normalize("NFKD", str(libelle))
    normalise = "".join(
        caractere for caractere in normalise
        if not unicodedata.combining(caractere)
    ).lower()

    mots = re.findall(r"[a-z0-9]+", normalise)
    mots = [
        mot for mot in mots
        if mot not in {"de", "du", "des", "la", "le", "les"}
    ]

    if not mots:
        return ""

    if len(mots) > 1:
        return "".join(mot[0] for mot in mots[:4]).upper()

    return mots[0][:3].upper()


def generer_code(type_texte, numero, annee=None, date_texte=None):
    """Construit TYPE-NUMERO-ANNEE. Retourne None si les données sont incomplètes."""
    if not type_texte:
        return None

    prefixe = abreviation_type_texte(type_texte)
    numero = re.sub(r"\s+", " ", str(numero or "")).strip()

    if annee not in (None, ""):
        annee = str(annee).strip()
    else:
        annee = ""

        if hasattr(date_texte, "year"):
            annee = str(date_texte.year)
        elif date_texte:
            correspondance = re.match(r"^(\d{4})", str(date_texte).strip())
            if correspondance:
                annee = correspondance.group(1)

    if not prefixe or not numero or not re.fullmatch(r"\d{4}", annee):
        return None

    return f"{prefixe}-{numero}-{annee}"


def code_document(document):
    """Lit le code enregistré, ou le recalcule pour les anciennes fiches."""
    metadonnees = document.metadonnees_ext
    if not isinstance(metadonnees, dict):
        metadonnees = {}

    informations = metadonnees.get("informations_complementaires") or {}

    if isinstance(informations, dict):
        enregistre = informations.get("code")
        if isinstance(enregistre, str) and enregistre.strip():
            return enregistre.strip()

    if getattr(document, "est_juridique", False):
        try:
            texte = document.texte_juridique
        except ObjectDoesNotExist:
            return None

        return generer_code(
            texte.type_texte,
            texte.numero,
            texte.annee,
            texte.date_texte,
        )

    if not isinstance(informations, dict):
        return None

    return generer_code(
        informations.get("type_texte"),
        informations.get("numero"),
        informations.get("annee"),
        informations.get("date_texte"),
    )
