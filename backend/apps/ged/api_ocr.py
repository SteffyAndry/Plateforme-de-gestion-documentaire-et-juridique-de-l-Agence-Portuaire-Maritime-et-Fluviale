"""Endpoint de suivi OCR pour une fiche document autorisÃ©e."""

from django.shortcuts import get_object_or_404
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.controle import exiger_acces
from apps.accounts.policy import Action
from apps.ged.models import Document
from apps.indexation.models import ContenuIndexe, TraitementFichier


class EtatOcrDocumentView(APIView):
    """Retourne le statut OCR, le moteur, la qualitÃ© et un aperÃ§u par version.

    Les informations restent soumises aux mÃªmes rÃ¨gles d'accÃ¨s que le document.
    Les erreurs internes du moteur ne sont pas exposÃ©es au navigateur.
    """

    def get(self, request, public_id):
        document = get_object_or_404(Document, public_id=public_id)
        exiger_acces(request.user, Action.CONSULTER, document, request=request)

        versions = list(document.versions.all().order_by("-numero"))
        identifiants = [version.pk for version in versions]
        contenus = {
            contenu.version_id: contenu
            for contenu in ContenuIndexe.objects.filter(version_id__in=identifiants)
        }

        types_taches = [TraitementFichier.Type.INDEXATION, TraitementFichier.Type.OCR]
        dernieres_taches = {}
        taches = TraitementFichier.objects.filter(
            version_id__in=identifiants, type__in=types_taches
        ).order_by("-created_at", "-pk")
        for tache in taches:
            dernieres_taches.setdefault((tache.version_id, tache.type), tache)

        resultat = []
        for version in versions:
            contenu = contenus.get(version.pk)
            indexation = dernieres_taches.get((version.pk, TraitementFichier.Type.INDEXATION))
            tache_ocr = dernieres_taches.get((version.pk, TraitementFichier.Type.OCR))

            if contenu is None:
                if indexation is None or indexation.statut == TraitementFichier.Statut.EN_ATTENTE:
                    statut = "INDEXATION_EN_ATTENTE"
                elif indexation.statut == TraitementFichier.Statut.ECHEC:
                    statut = "ECHEC"
                elif indexation.statut == TraitementFichier.Statut.EN_COURS:
                    statut = "ANALYSE_EN_COURS"
                else:
                    # Une indexation marquÃ©e terminÃ©e sans rÃ©sultat n'est pas considÃ©rÃ©e rÃ©ussie.
                    statut = "ECHEC"
                texte_natif = ""
                texte_ocr = ""
                moteur = None
                qualite = None
                indexe_le = None
                statut_contenu = None
            else:
                statut_contenu = contenu.ocr_statut
                texte_natif = contenu.texte_natif or ""
                texte_ocr = contenu.texte_ocr or ""
                moteur = contenu.ocr_moteur or None
                qualite = float(contenu.ocr_qualite) if contenu.ocr_qualite is not None else None
                indexe_le = contenu.indexe_le.isoformat() if contenu.indexe_le else None
                statut = statut_contenu
                if statut == ContenuIndexe.OcrStatut.NON_APPLICABLE:
                    statut = "NON_APPLICABLE"
                if statut == ContenuIndexe.OcrStatut.EN_ATTENTE:
                    if tache_ocr and tache_ocr.statut == TraitementFichier.Statut.EN_COURS:
                        statut = "EN_COURS"
                    elif tache_ocr and tache_ocr.statut == TraitementFichier.Statut.ECHEC:
                        statut = "ECHEC"
                    else:
                        statut = "EN_ATTENTE"

            source_texte = None
            texte_apercu = ""
            texte_complet = ""
            if contenu is not None and statut == ContenuIndexe.OcrStatut.OK:
                source_texte = "OCR"
                texte_complet = texte_ocr
            elif contenu is not None and statut_contenu == ContenuIndexe.OcrStatut.NON_APPLICABLE and texte_natif.strip():
                source_texte = "NATIF"
                texte_complet = texte_natif

            texte_apercu = texte_complet[:5000]
            resultat.append(
                {
                    "numero": version.numero,
                    "nom_original": version.nom_original,
                    "statut_ocr": statut,
                    "moteur": moteur if source_texte == "OCR" else None,
                    "qualite": qualite if source_texte == "OCR" else None,
                    "source_texte": source_texte,
                    "texte_apercu": texte_apercu,
                    "longueur_texte": len(texte_complet),
                    "indexe_le": indexe_le,
                }
            )

        return Response({"versions": resultat})