from django.utils import timezone

from apps.audit.models import AuditLog
from apps.ged import fichiers
from apps.ged.tests_api_fichiers import lire
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.publication.models import Publication

from .tests import Fabrique

CONTENU = pdf_avec_texte("Contenu du guide public")


class PortailPublicTests(Fabrique):
    def deposer_public(self, titre="Guide public", publie=True):
        version = self.deposer(titre, texte="Contenu du guide public", rang=1)
        if publie:
            self.publier(version)
        return version

    def url(self, version, suffixe=""):
        return f"/api/public/documents/{version.document.public_id}/{suffixe}"

    def retirer(self, version):
        Publication.objects.filter(document=version.document).update(
            etat=Publication.Etat.SUSPENDU,
            retire_par=self.agent,
            date_retrait=timezone.now(),
            motif_retrait="Retrait de test",
        )

    def evenements(
        self,
        version,
        resultat,
        action=AuditLog.Action.TELECHARGEMENT,
    ):
        return AuditLog.objects.filter(
            action=action,
            objet_id=str(version.document.public_id),
            resultat=resultat,
        )

    # -- fiche -------------------------------------------------------------------

    def test_fiche_d_un_document_publie_sans_compte(self):
        version = self.deposer_public()
        reponse = self.client.get(self.url(version))
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["titre"], "Guide public")
        self.assertEqual(reponse.data["version"]["numero"], 1)
        self.assertEqual(reponse.data["version"]["sha256"], version.sha256)
        self.assertTrue(reponse.data["fichier_url"].endswith("/fichier/"))
        self.assertIsNone(reponse.data["texte_juridique"])

    def test_la_fiche_n_expose_rien_d_interne(self):
        reponse = self.client.get(self.url(self.deposer_public()))
        for champ in ("service", "niveau_confidentialite", "proprietaire", "auteur", "fichier_chemin"):
            self.assertNotIn(champ, reponse.data)
            self.assertNotIn(champ, reponse.data["version"])

    def test_document_non_publie_introuvable(self):
        version = self.deposer_public(publie=False)
        self.assertEqual(self.client.get(self.url(version)).status_code, 404)
        self.assertEqual(self.client.get(self.url(version, "fichier/")).status_code, 404)

    def test_document_retire_introuvable(self):
        version = self.deposer_public()
        self.assertEqual(self.client.get(self.url(version)).status_code, 200)
        self.retirer(version)
        self.assertEqual(self.client.get(self.url(version)).status_code, 404)
        self.assertEqual(self.client.get(self.url(version, "fichier/")).status_code, 404)

    def test_consultation_publique_affiche_et_journalise(self):
        version = self.deposer_public()

        reponse = self.client.get(self.url(version, "consulter/"))

        self.assertEqual(reponse.status_code, 200)
        self.assertIn("inline", reponse["Content-Disposition"])
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        self.assertEqual(lire(reponse), CONTENU)
        self.assertEqual(
            self.evenements(
                version,
                AuditLog.Resultat.SUCCES,
                action=AuditLog.Action.CONSULTATION,
            ).count(),
            1,
        )

    def test_consultation_document_non_publie_ou_retiree_refusee(self):
        non_publie = self.deposer_public(titre="Guide non publié", publie=False)
        self.assertEqual(
            self.client.get(self.url(non_publie, "consulter/")).status_code,
            404,
        )

        retire = self.deposer_public(titre="Guide retiré")
        self.retirer(retire)
        self.assertEqual(
            self.client.get(self.url(retire, "consulter/")).status_code,
            404,
        )

    def test_consultation_fichier_altere_refuse_et_journalise(self):
        version = self.deposer_public()
        fichiers.chemin_absolu(version.fichier_chemin).write_bytes(CONTENU + b"altere")

        reponse = self.client.get(self.url(version, "consulter/"))

        self.assertEqual(reponse.status_code, 500)
        self.assertEqual(
            self.evenements(
                version,
                AuditLog.Resultat.ECHEC,
                action=AuditLog.Action.CONSULTATION,
            ).count(),
            1,
        )

    # -- téléchargement ------------------------------------------------------------

    def test_telechargement_public(self):
        version = self.deposer_public()
        reponse = self.client.get(self.url(version, "fichier/"))
        self.assertEqual(reponse.status_code, 200)
        self.assertIn("attachment", reponse["Content-Disposition"])
        self.assertEqual(reponse["Content-Type"], "application/pdf")
        self.assertEqual(reponse["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'none'", reponse["Content-Security-Policy"])
        self.assertEqual(lire(reponse), CONTENU)

    def test_telechargement_journalise(self):
        version = self.deposer_public()
        lire(self.client.get(self.url(version, "fichier/")))
        self.assertEqual(self.evenements(version, AuditLog.Resultat.SUCCES).count(), 1)

    def test_fichier_altere_refuse_et_journalise(self):
        version = self.deposer_public()
        fichiers.chemin_absolu(version.fichier_chemin).write_bytes(CONTENU + b"altere")
        reponse = self.client.get(self.url(version, "fichier/"))
        self.assertEqual(reponse.status_code, 500)
        self.assertNotIn("sha", str(reponse.data).lower())
        self.assertEqual(self.evenements(version, AuditLog.Resultat.ECHEC).count(), 1)
