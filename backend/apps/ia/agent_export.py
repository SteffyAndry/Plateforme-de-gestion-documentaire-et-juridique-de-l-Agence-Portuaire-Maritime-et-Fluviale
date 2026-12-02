"""Agent Export : génération Word / PDF des fiches de documents."""
import re
from urllib.parse import urlencode

from django.utils import timezone

from . import donnees, rendu
from .langage import normaliser

MIMES = {
    "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "pdf": "application/pdf",
}


def _lien(parametres):
    return "/api/ia/export/?" + urlencode(parametres)


def repondre(utilisateur, analyse, contexte):
    contexte = contexte or {}
    cible = analyse.get("cible")
    portee = analyse["portee"]
    terme = analyse["terme"]
    etape = analyse.get("etape")
    if not (cible or portee or terme or etape):
        cible = contexte.get("cible")
        portee = contexte.get("portee")
        terme = contexte.get("terme", "")
        etape = contexte.get("etape")
    if portee == "categories":
        portee = "tous"
    if not (cible or portee or terme or etape):
        return (
            "Que voulez-vous exporter ? Par exemple :\n"
            "- *« exporte les textes en vigueur en PDF »*\n"
            "- *« exporte les décrets de 2021 en Word »*\n"
            "- *« exporte le décret 2020-12 en Word »*\n"
            "- ou affichez d'abord une liste, puis dites *« exporte-les en Word »* ou *« exporte le 2 en PDF »*.",
            {},
        )

    if cible:
        doc = donnees.document_par_public_id(utilisateur, cible)
        if doc is None:
            return "Ce document n'est plus accessible.", {}
        documents, total, resume = [doc], 1, []
    else:
        portee = portee or "tous"
        documents, total, resume = donnees.selectionner_avec_filtres(
            utilisateur, portee, terme, limite=donnees.LIMITE_EXPORT, etape=etape
        )
    nouveau_contexte = {"portee": portee or "tous", "terme": terme, "etape": etape}
    if not documents:
        return "Aucun document à exporter pour cette demande (parmi ceux que vous pouvez consulter).", nouveau_contexte

    if len(documents) == 1:
        base = {"public_id": str(documents[0].public_id)}
        libelle = f"« {documents[0].titre} »"
    else:
        base = {"portee": portee}
        if terme:
            base["q"] = terme
        if etape:
            base["etape"] = etape
        libelle = donnees.PORTEES[portee] + (" — " + " · ".join(resume) if resume else "")

    word = _lien({**base, "fmt": "docx"})
    pdf = _lien({**base, "fmt": "pdf"})
    demande = analyse["format"]
    ligne_word = f"- {'**' if demande == 'docx' else ''}[Télécharger en Word]({word}){'**' if demande == 'docx' else ''}"
    ligne_pdf = f"- {'**' if demande == 'pdf' else ''}[Télécharger en PDF]({pdf}){'**' if demande == 'pdf' else ''}"
    lignes = [f"Export prêt : **{len(documents)} document(s)** — {libelle}.", ""]
    lignes += [ligne_pdf, ligne_word] if demande == "pdf" else [ligne_word, ligne_pdf]
    if total > len(documents):
        lignes += ["", f"_Limité aux {donnees.LIMITE_EXPORT} premiers documents sur {total}._"]
    lignes += [
        "",
        "_Le fichier contient la fiche d'information de chaque document (identité, statut, circuit, "
        "publication, relations), pas le fichier original déposé._",
    ]
    return "\n".join(lignes), nouveau_contexte


def construire(utilisateur, fmt, public_id=None, portee="tous", terme="", etape=None):
    """Retourne (octets, nom_de_fichier, type_mime). Lève ValueError avec un message lisible."""
    if fmt not in MIMES:
        raise ValueError("Format inconnu : choisissez Word ou PDF.")

    if public_id:
        doc = donnees.document_par_public_id(utilisateur, public_id)
        if doc is None:
            raise ValueError("Document introuvable ou accès refusé.")
        documents = [doc]
        titre = doc.titre
        racine = doc.titre
    else:
        portee = portee if portee in donnees.PORTEES else "tous"
        documents, _, resume = donnees.selectionner_avec_filtres(
            utilisateur, portee, terme, limite=donnees.LIMITE_EXPORT, etape=etape or None
        )
        if not documents:
            raise ValueError("Aucun document à exporter.")
        titre = donnees.PORTEES[portee] + (" - " + " ; ".join(resume) if resume else "")
        racine = portee + ("-" + terme if terme else "") + ("-" + etape.lower() if etape else "")

    pubs = donnees.publications([d.pk for d in documents])
    detail = len(documents) <= 20
    elements = [donnees.fiche(d, pubs.get(d.pk), utilisateur, detail=detail) for d in documents]

    horodatage = timezone.localtime().strftime("%d/%m/%Y à %H:%M")
    auteur = utilisateur.get_username()
    contenu = (
        rendu.vers_docx(titre, elements, auteur, horodatage)
        if fmt == "docx"
        else rendu.vers_pdf(titre, elements, auteur, horodatage)
    )
    slug = re.sub(r"[^a-z0-9]+", "-", normaliser(racine)).strip("-")[:50] or "export"
    nom = f"jdoc_{slug}_{timezone.localdate():%Y%m%d}.{fmt}"
    return contenu, nom, MIMES[fmt]