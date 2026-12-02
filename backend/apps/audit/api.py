"""Consultation du journal d’audit réservée aux administrateurs système et applicatifs."""

import csv
import json
import time

from django.core.exceptions import PermissionDenied
from django.db import connection
from django.db.models import CharField, Q
from django.db.models.functions import Cast
from django.http import StreamingHttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import serializers
from rest_framework.pagination import PageNumberPagination
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts import roles
from apps.ged.models import Document

from .models import AuditLog
from .services import journaliser

OBJET_JOURNAL = "audit.auditlog"
ROLES_COMPLETS = frozenset({roles.ADMIN_SYSTEME, roles.ADMIN_APPLICATIF})
LIMITE_EXPORT = 50000
LIMITE_ANOMALIES = 100
TYPES_OBJET = [
    ("ged.document", "Document"),
    ("ged.version", "Version"),
    ("juridique.textejuridique", "Texte juridique"),
    ("juridique.relationjuridique", "Relation juridique"),
    ("accounts.utilisateur", "Utilisateur"),
    (OBJET_JOURNAL, "Journal d'audit"),
]
ENTETES_CSV = [
    "rang", "horodatage", "utilisateur", "action", "resultat", "objet_type", "objet_id",
    "adresse_ip", "ancienne_valeur", "nouvelle_valeur", "empreinte",
]


class FiltresSerializer(serializers.Serializer):
    q = serializers.CharField(required=False, max_length=150)
    utilisateur = serializers.CharField(required=False, max_length=150)
    action = serializers.ChoiceField(choices=AuditLog.Action.choices, required=False)
    resultat = serializers.ChoiceField(choices=AuditLog.Resultat.choices, required=False)
    objet_type = serializers.CharField(required=False, max_length=100)
    objet_id = serializers.CharField(required=False, max_length=64)
    ip = serializers.IPAddressField(required=False)
    date_debut = serializers.DateField(required=False)
    date_fin = serializers.DateField(required=False)

    def validate(self, donnees):
        debut, fin = donnees.get("date_debut"), donnees.get("date_fin")
        if debut and fin and debut > fin:
            raise serializers.ValidationError({"date_fin": "La date de fin précède la date de début."})
        return donnees


class PaginationAudit(PageNumberPagination):
    page_size = 25
    page_size_query_param = "taille"
    max_page_size = 100


def _sans_cache(reponse):
    reponse["Cache-Control"] = "private, no-store"
    return reponse


def _refuser(request, demande):
    journaliser(
        AuditLog.Action.REFUS_ACCES,
        utilisateur=request.user,
        objet_type=OBJET_JOURNAL,
        request=request,
        resultat=AuditLog.Resultat.REFUS,
        nouvelle_valeur={"action_demandee": demande},
    )
    raise PermissionDenied("Accès refusé.")


def _portee(request, demande="CONSULTER_JOURNAL", complet_exige=False):
    if roles.roles_de(request.user) & ROLES_COMPLETS:
        return "complet"
    _refuser(request, demande)


def _base(portee):
    journal = AuditLog.objects.all()

    if portee == "juridique":
        textes = (
            Document.objects.filter(est_juridique=True)
            .annotate(
                identifiant=Cast(
                    "public_id",
                    output_field=CharField(),
                )
            )
            .values("identifiant")
        )

        # Identifiants des documents supprimés définitivement.
        # Leur événement de purge reste présent dans le journal immuable.
        identifiants_purges = (
            AuditLog.objects.filter(
                objet_type="ged.document",
                action=AuditLog.Action.SUPPRESSION_DEFINITIVE,
            )
            .values("objet_id")
        )

        journal = journal.filter(
            Q(
                objet_type="ged.document",
                objet_id__in=textes,
            )
            | Q(
                objet_type="ged.document",
                objet_id__in=identifiants_purges,
            )
        )

    return journal


def _filtres(request):
    brut = {cle: valeur for cle, valeur in request.query_params.items() if valeur != ""}
    entree = FiltresSerializer(data=brut)
    entree.is_valid(raise_exception=True)
    return entree.validated_data


def _filtrer(journal, f):
    if f.get("q"):
        journal = journal.filter(Q(username_snapshot__icontains=f["q"]) | Q(objet_id__icontains=f["q"]))
    if f.get("utilisateur"):
        journal = journal.filter(username_snapshot__icontains=f["utilisateur"])
    if f.get("action"):
        journal = journal.filter(action=f["action"])
    if f.get("resultat"):
        journal = journal.filter(resultat=f["resultat"])
    if f.get("objet_type"):
        journal = journal.filter(objet_type=f["objet_type"])
    if f.get("objet_id"):
        journal = journal.filter(objet_id=f["objet_id"])
    if f.get("ip"):
        journal = journal.filter(ip=f["ip"])
    if f.get("date_debut"):
        journal = journal.filter(horodatage__date__gte=f["date_debut"])
    if f.get("date_fin"):
        journal = journal.filter(horodatage__date__lte=f["date_fin"])
    return journal


def _resume(filtres):
    return {cle: str(valeur) for cle, valeur in filtres.items()}


def _ligne(e):
    return {
        "rang": e.rang,
        "horodatage": e.horodatage,
        "utilisateur": e.username_snapshot,
        "action": e.action,
        "action_libelle": e.get_action_display(),
        "objet_type": e.objet_type,
        "objet_id": e.objet_id,
        "ip": e.ip,
        "resultat": e.resultat,
        "resultat_libelle": e.get_resultat_display(),
        "a_details": bool(e.ancienne_valeur or e.nouvelle_valeur),
    }


class OptionsView(APIView):
    def get(self, request):
        portee = _portee(request)
        return _sans_cache(
            Response(
                {
                    "actions": [{"code": c, "libelle": l} for c, l in AuditLog.Action.choices],
                    "resultats": [{"code": c, "libelle": l} for c, l in AuditLog.Resultat.choices],
                    "types_objet": [{"code": c, "libelle": l} for c, l in TYPES_OBJET],
                    "peut_verifier": portee == "complet",
                    "portee": portee,
                }
            )
        )


class ListeView(APIView):
    def get(self, request):
        portee = _portee(request)
        filtres = _filtres(request)
        journal = _filtrer(_base(portee), filtres)
        pagination = PaginationAudit()
        page = pagination.paginate_queryset(journal, request, view=self)
        if pagination.page.number == 1:
            journaliser(
                AuditLog.Action.CONSULTATION,
                utilisateur=request.user,
                objet_type=OBJET_JOURNAL,
                request=request,
                nouvelle_valeur={"filtres": _resume(filtres)},
            )
        return _sans_cache(pagination.get_paginated_response([_ligne(e) for e in page]))


class DetailView(APIView):
    def get(self, request, rang):
        portee = _portee(request)
        e = get_object_or_404(_base(portee), rang=rang)
        donnees = _ligne(e)
        donnees.update(
            {
                "user_agent": e.user_agent,
                "ancienne_valeur": e.ancienne_valeur,
                "nouvelle_valeur": e.nouvelle_valeur,
                "hash_precedent": e.hash_precedent,
                "hash_courant": e.hash_courant,
            }
        )
        return _sans_cache(Response(donnees))


class _Tampon:
    def write(self, valeur):
        return valeur


def _cellule(valeur):
    """Neutralise l'injection de formules dans un tableur (OWASP : CSV injection)."""
    texte = "" if valeur is None else str(valeur)
    if texte[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + texte
    return texte


def _json(valeur):
    return "" if valeur is None else json.dumps(valeur, ensure_ascii=False)


def _lignes_csv(journal):
    ecrivain = csv.writer(_Tampon(), delimiter=";", lineterminator="\r\n")
    yield "\ufeff" + ecrivain.writerow(ENTETES_CSV)
    for e in journal.iterator(chunk_size=2000):
        yield ecrivain.writerow(
            [
                _cellule(e.rang),
                _cellule(e.horodatage.isoformat()),
                _cellule(e.username_snapshot),
                _cellule(e.action),
                _cellule(e.resultat),
                _cellule(e.objet_type),
                _cellule(e.objet_id),
                _cellule(e.ip),
                _cellule(_json(e.ancienne_valeur)),
                _cellule(_json(e.nouvelle_valeur)),
                _cellule(e.hash_courant),
            ]
        )


class ExportView(APIView):
    def get(self, request):
        portee = _portee(request, "EXPORTER_JOURNAL")
        filtres = _filtres(request)
        journal = _filtrer(_base(portee), filtres).order_by("rang")[:LIMITE_EXPORT]
        journaliser(
            AuditLog.Action.TELECHARGEMENT,
            utilisateur=request.user,
            objet_type=OBJET_JOURNAL,
            request=request,
            nouvelle_valeur={"export_csv": True, "filtres": _resume(filtres)},
        )
        reponse = StreamingHttpResponse(_lignes_csv(journal), content_type="text/csv; charset=utf-8")
        nom = timezone.localtime().strftime("journal-audit-%Y%m%d-%H%M.csv")
        reponse["Content-Disposition"] = f'attachment; filename="{nom}"'
        reponse["Cache-Control"] = "private, no-store"
        reponse["X-Content-Type-Options"] = "nosniff"
        return reponse


def verifier_chaine():
    """Appelle la fonction SQL de référence et renvoie le résultat du contrôle."""
    debut = time.monotonic()
    with connection.cursor() as curseur:
        curseur.execute("SELECT count(*) FROM audit_auditlog")
        controles = curseur.fetchone()[0]
        curseur.execute("SELECT rang_ligne, probleme FROM audit_verifier_chaine()")
        lignes = curseur.fetchall()
    return {
        "intact": not lignes,
        "controles": controles,
        "anomalies_total": len(lignes),
        "anomalies": [{"rang": rang, "probleme": probleme} for rang, probleme in lignes[:LIMITE_ANOMALIES]],
        "duree_ms": round((time.monotonic() - debut) * 1000),
    }


class VerifierView(APIView):
    """Réservée aux administrateurs : le contrôle parcourt tout le journal."""

    def post(self, request):
        _portee(request, "VERIFIER_JOURNAL", complet_exige=True)
        resultat = verifier_chaine()
        journaliser(
            AuditLog.Action.CONSULTATION,
            utilisateur=request.user,
            objet_type=OBJET_JOURNAL,
            request=request,
            nouvelle_valeur={
                "verification_chaine": True,
                "intact": resultat["intact"],
                "controles": resultat["controles"],
                "anomalies": resultat["anomalies_total"],
            },
        )
        return _sans_cache(Response(resultat))
