import hashlib
import tempfile
from pathlib import Path

from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.ged.fichiers import FichierRefuse, supprimer_apres_purge
from apps.ged.models import FichierPurgeEnAttente


class SuppressionFichierApresPurgeTests(TestCase):
    def setUp(self):
        self.temporaire = tempfile.TemporaryDirectory()
        self.repertoire = Path(self.temporaire.name)

        self.override = override_settings(STOCKAGE_ROOT=self.repertoire)
        self.override.enable()

        self.contenu = b"%PDF-1.4\nFichier de test\n"
        self.rel = "2026/11/test-purge.pdf"
        self.chemin = self.repertoire / self.rel

        self.chemin.parent.mkdir(parents=True, exist_ok=True)
        self.chemin.write_bytes(self.contenu)

        self.sha256 = hashlib.sha256(self.contenu).hexdigest()

    def tearDown(self):
        self.override.disable()
        self.temporaire.cleanup()

    def creer_entree(
        self,
        chemin=None,
        sha256=None,
        document_public_id="11111111-1111-4111-8111-111111111111",
    ):
        return FichierPurgeEnAttente.objects.create(
            document_public_id=document_public_id,
            chemin=chemin or self.rel,
            sha256=sha256 or self.sha256,
        )

    def test_supprime_un_fichier_si_empreinte_conforme(self):
        resultat = supprimer_apres_purge(self.rel, self.sha256)

        self.assertTrue(resultat)
        self.assertFalse(self.chemin.exists())

    def test_ne_supprime_pas_un_fichier_si_empreinte_incorrecte(self):
        with self.assertRaises(FichierRefuse):
            supprimer_apres_purge(self.rel, "0" * 64)

        self.assertTrue(self.chemin.exists())

    def test_accepte_un_fichier_deja_absent(self):
        self.chemin.unlink()

        resultat = supprimer_apres_purge(self.rel, self.sha256)

        self.assertFalse(resultat)

    def test_refuse_un_chemin_hors_stockage(self):
        with self.assertRaises(FichierRefuse):
            supprimer_apres_purge("../fichier-exterieur.pdf", self.sha256)

        self.assertTrue(self.chemin.exists())

    def test_la_commande_nettoie_la_file(self):
        self.creer_entree()

        call_command(
            "nettoyer_fichiers_purge",
            limite=10,
            verbosity=0,
        )

        self.assertFalse(self.chemin.exists())
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 0)

    def test_la_commande_ne_nettoie_que_le_document_demande(self):
        cible = self.creer_entree()

        autre_rel = "2026/11/autre-purge.pdf"
        autre_chemin = self.repertoire / autre_rel
        autre_chemin.parent.mkdir(parents=True, exist_ok=True)
        autre_chemin.write_bytes(self.contenu)

        autre = self.creer_entree(
            chemin=autre_rel,
            document_public_id="22222222-2222-4222-8222-222222222222",
        )

        call_command(
            "nettoyer_fichiers_purge",
            document_public_id="11111111-1111-4111-8111-111111111111",
            verbosity=0,
        )

        self.assertFalse(self.chemin.exists())
        self.assertFalse(
            FichierPurgeEnAttente.objects.filter(pk=cible.pk).exists()
        )

        self.assertTrue(autre_chemin.exists())
        self.assertTrue(
            FichierPurgeEnAttente.objects.filter(pk=autre.pk).exists()
        )
        self.assertEqual(FichierPurgeEnAttente.objects.count(), 1)

    def test_la_commande_conserve_la_tache_si_empreinte_incorrecte(self):
        entree = self.creer_entree(sha256="0" * 64)

        call_command(
            "nettoyer_fichiers_purge",
            limite=10,
            verbosity=0,
        )

        entree.refresh_from_db()

        self.assertTrue(self.chemin.exists())
        self.assertEqual(entree.tentatives, 1)
        self.assertIn("Empreinte SHA-256", entree.derniere_erreur)

    def test_la_commande_refuse_un_fichier_encore_reference_par_une_version(self):
        from unittest.mock import patch

        entree = self.creer_entree()

        with patch(
            "apps.ged.management.commands.nettoyer_fichiers_purge.Version.objects.filter"
        ) as recherche:
            recherche.return_value.exists.return_value = True

            call_command(
                "nettoyer_fichiers_purge",
                limite=10,
                verbosity=0,
            )

        entree.refresh_from_db()

        # Le fichier physique doit rester intact.
        self.assertTrue(self.chemin.exists())

        # La tâche doit rester disponible pour traitement ultérieur.
        self.assertEqual(entree.tentatives, 1)
        self.assertIn(
            "reference encore",
            entree.derniere_erreur.lower(),
        )