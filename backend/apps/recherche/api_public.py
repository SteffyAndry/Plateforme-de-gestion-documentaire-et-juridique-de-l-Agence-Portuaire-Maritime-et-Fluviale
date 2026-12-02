"""Portail public : fiche d'un document publié, relations juridiques, téléchargement.

Sécurité : tout part de documents_publics() (publication active, niveau Public, statut qui
autorise la publication). Un document hors de cet ensemble répond 404, comme s'il n'existait pas.
Le portail ne montre aucun nom d'agent : seulement des dates (données personnelles, CDC §49).
"""

from django.http import FileResponse, Http404
from django.shortcuts import get_object_or_404
from django.urls import reverse
from rest_framework import status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.policy import documents_publics
from apps.audit.models import AuditLog
from apps.audit.services import journaliser
from apps.ged import fichiers
from apps.juridique.models import RelationJuridique, StatutHistorique
from apps.publication.models import Publication
from apps.referentiels.codes import code_document

LIMITE_RELATIONS = 200

MIMES_CONSULTABLES = frozenset({
    "application/pdf",
    "image/png",
    "image/jpeg",
    "image/gif",
    "image/webp",
    "image/bmp",
})


def _ref(valeur):
    if valeur is None:
        return None
    return {"code": getattr(valeur, "code", ""), "libelle": getattr(valeur, "libelle", str(valeur))}


def _document_public(public_id):
    """404 si le document n'est pas publiable et publié (jamais d'indice sur son existence)."""
    return get_object_or_404(
        documents_publics().select_related("type_document", "langue", "texte_juridique__statut"),
        public_id=public_id,
    )


def _version_publiee(document):
    publication = (
        Publication.objects.filter(document=document, etat=Publication.Etat.PUBLIE)
        .select_related("version")
        .order_by("-date_publication")
        .first()
    )
    if publication is None:
        raise Http404
    return publication.version


def _lien(relation, autre, libelle):
    return {
        "relation": libelle,
        "date_effet": relation.date_effet,
        "precision": relation.precision,
        "texte": {
            "public_id": str(autre.document.public_id),
            "type": _ref(autre.type_texte),
            "numero": autre.numero,
            "annee": autre.annee,
            "titre": autre.titre_officiel,
        },
    }


def _relations(texte):
    """Relations validées dont l'AUTRE texte est lui aussi public : aucune fuite vers un brouillon."""
    publics = documents_publics().values("pk")
    base = RelationJuridique.objects.filter(date_validation__isnull=False).select_related(
        "type_relation", "type_relation__inverse"
    )
    sortantes = (
        base.filter(texte_source=texte, texte_cible__document_id__in=publics)
        .select_related("texte_cible__document", "texte_cible__type_texte")
        .order_by("id")[:LIMITE_RELATIONS]
    )
    entrantes = (
        base.filter(texte_cible=texte, texte_source__document_id__in=publics)
        .select_related("texte_source__document", "texte_source__type_texte")
        .order_by("id")[:LIMITE_RELATIONS]
    )
    liens = [_lien(r, r.texte_cible, r.type_relation.libelle) for r in sortantes]
    for relation in entrantes:
        inverse = relation.type_relation.inverse or relation.type_relation
        liens.append(_lien(relation, relation.texte_source, inverse.libelle))
    return liens


def _historique_statuts(texte):
    lignes = (
        StatutHistorique.objects.filter(texte=texte, date_validation__isnull=False)
        .select_related("statut")
        .order_by("date_effet_debut", "id")
    )
    return [
        {"statut": _ref(h.statut), "du": h.date_effet_debut, "au": h.date_effet_fin}
        for h in lignes
    ]


class FichePubliqueView(APIView):
    """Fiche d'un document publié (CDC §19 et §39), sans compte."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, public_id):
        document = _document_public(public_id)
        version = _version_publiee(document)
        texte = getattr(document, "texte_juridique", None)
        donnees = {
            "public_id": str(document.public_id),
            "titre": document.titre,
            "description": document.description,
            "code": code_document(document),
            "type": _ref(document.type_document),
            "langue": _ref(document.langue),
            "est_juridique": document.est_juridique,
            "reference": document.reference,
            "date": document.date_document,
            "source": document.source,
            "mots_cles": sorted(m.libelle for m in document.mots_cles.all()),
            "version": {
                "numero": version.numero,
                "date_validation": version.date_validation,
                "nom_fichier": version.nom_original,
                "mime": version.mime,
                "taille_octets": version.taille_octets,
                "sha256": version.sha256,
            },
            "fichier_url": reverse("api-public-fichier", kwargs={"public_id": document.public_id}),
            "consulter_url": reverse("api-public-consulter", kwargs={"public_id": document.public_id}),
            "texte_juridique": None,
        }
        if texte is not None:
            donnees["source"] = texte.source or document.source
            donnees["texte_juridique"] = {
                "type": _ref(texte.type_texte),
                "numero": texte.numero,
                "annee": texte.annee,
                "titre_officiel": texte.titre_officiel,
                "objet": texte.objet,
                "date_texte": texte.date_texte,
                "date_publication": texte.date_publication,
                "date_entree_vigueur": texte.date_entree_vigueur,
                "autorite": _ref(texte.autorite),
                "domaine": _ref(texte.domaine),
                "reference_publication": texte.reference_publication,
                "statut": {
                    **_ref(texte.statut),
                    "est_applicable": texte.statut.est_applicable,
                },
                "date_derniere_verification": texte.date_derniere_verification,
                "historique_statuts": _historique_statuts(texte),
                "relations": _relations(texte),
            }
        return Response(donnees)




class ConsultationPubliqueView(APIView):
    """Affichage intégré de la version effectivement publiée."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, public_id):
        document = _document_public(public_id)
        version = _version_publiee(document)

        if version.mime not in MIMES_CONSULTABLES:
            journaliser(
                AuditLog.Action.CONSULTATION,
                utilisateur=None,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "portail": "public",
                    "raison": "Format non pris en charge pour l'affichage intégré.",
                },
            )
            return Response(
                {"detail": "Aperçu indisponible pour ce format. Téléchargez le fichier."},
                status=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            )

        if not fichiers.empreinte_conforme(version.fichier_chemin, version.sha256):
            journaliser(
                AuditLog.Action.CONSULTATION,
                utilisateur=None,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "portail": "public",
                    "raison": "Fichier absent ou empreinte SHA-256 différente.",
                },
            )
            return Response(
                {"detail": "Fichier momentanément indisponible."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        journaliser(
            AuditLog.Action.CONSULTATION,
            utilisateur=None,
            objet=document,
            request=request,
            resultat=AuditLog.Resultat.SUCCES,
            nouvelle_valeur={"version": version.numero, "portail": "public"},
        )

        reponse = FileResponse(
            open(fichiers.chemin_absolu(version.fichier_chemin), "rb"),
            as_attachment=False,
            filename=version.nom_original,
            content_type=version.mime,
        )
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Cache-Control"] = "no-cache"
        return reponse

class TelechargementPublicView(APIView):
    """Téléchargement de la version PUBLIÉE (pas forcément la version courante)."""

    authentication_classes = []
    permission_classes = [AllowAny]

    def get(self, request, public_id):
        document = _document_public(public_id)
        version = _version_publiee(document)

        if not fichiers.empreinte_conforme(version.fichier_chemin, version.sha256):
            journaliser(
                AuditLog.Action.TELECHARGEMENT,
                utilisateur=None,
                objet=document,
                request=request,
                resultat=AuditLog.Resultat.ECHEC,
                nouvelle_valeur={
                    "version": version.numero,
                    "portail": "public",
                    "raison": "Fichier absent ou empreinte SHA-256 différente.",
                },
            )
            return Response(
                {"detail": "Fichier momentanément indisponible."},
                status=status.HTTP_500_INTERNAL_SERVER_ERROR,
            )

        journaliser(
            AuditLog.Action.TELECHARGEMENT,
            utilisateur=None,
            objet=document,
            request=request,
            resultat=AuditLog.Resultat.SUCCES,
            nouvelle_valeur={"version": version.numero, "portail": "public"},
        )
        reponse = FileResponse(
            open(fichiers.chemin_absolu(version.fichier_chemin), "rb"),
            as_attachment=True,
            filename=version.nom_original,
            content_type=version.mime,
        )
        reponse["X-Content-Type-Options"] = "nosniff"
        reponse["Content-Security-Policy"] = "default-src 'none'; sandbox"
        reponse["Cache-Control"] = "no-cache"
        return reponse
