import uuid
from datetime import date

from django.core.exceptions import PermissionDenied

from apps.accounts import roles
from apps.accounts.policy import documents_publics
from apps.audit.models import AuditLog
from apps.ged import services as ged_services
from apps.ged.models import Document
from apps.ged.tests_depot import televerse
from apps.indexation.tests_traitement import pdf_avec_texte
from apps.juridique.models import StatutHistorique
from apps.publication.models import Publication
from apps.recherche.tests import Fabrique
from apps.referentiels.models import (
    Autorite,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeTexte,
)

from . import services
from .models import WorkflowInstance

Etat = WorkflowInstance.Etat


class BaseCircuit(Fabrique):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.juriste = cls.creer_utilisateur("juriste", roles.AGENT_JURIDIQUE, cls.service_a)
        cls.responsable = cls.creer_utilisateur(
            "responsable", roles.RESPONSABLE_JURIDIQUE, cls.service_a
        )

    def deposer_texte(self, titre="Arrêté de test"):
        version = ged_services.deposer_document(
            auteur=self.juriste,
            fichier=televerse("texte.pdf", pdf_avec_texte(f"Contenu {uuid.uuid4().hex}")),
            champs={
                "titre": titre,
                "type_document": TypeDocument.objects.get(code="texte_juridique"),
                "service": self.service_a,
                "niveau_confidentialite": NiveauConfidentialite.objects.get(code="public"),
                "est_juridique": True,
            },
        )
        return version.document

    def deposer_standard(self, titre="Document standard", auteur=None, niveau="public"):
        auteur = auteur or self.agent
        service = getattr(auteur, "service", None) or self.service_a
        version = ged_services.deposer_document(
            auteur=auteur,
            fichier=televerse("standard.pdf", pdf_avec_texte(f"Contenu standard {uuid.uuid4().hex}")),
            champs={
                "titre": titre,
                "type_document": TypeDocument.objects.get(code="note"),
                "service": service,
                "niveau_confidentialite": NiveauConfidentialite.objects.get(code=niveau),
                "est_juridique": False,
            },
        )
        return version.document

    def donnees_fiche(self, **extra):
        donnees = {
            "type_texte": TypeTexte.objects.get(code="arrete"),
            "numero": "2026-100",
            "annee": 2026,
            "titre_officiel": "Arrêté de test",
            "date_texte": date(2026, 1, 15),
            "autorite": Autorite.objects.get(code="ministere_transports"),
            "source": "Journal officiel",
            "statut": StatutJuridique.objects.get(code="en_vigueur"),
        }
        donnees.update(extra)
        return donnees

    def creer_fiche(self, document, **extra):
        return services.enregistrer_fiche(document, self.juriste, self.donnees_fiche(**extra))

    def agir(self, code, document, utilisateur=None, commentaire=""):
        return services.appliquer(code, document, utilisateur or self.juriste, commentaire)

    def avancer(self, document, *codes):
        for code in codes:
            self.agir(code, document)

    def etat(self, document):
        return WorkflowInstance.objects.get(document=document).etat

    def jusqu_a_validation(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.avancer(document, "preparer", "soumettre", "verifier")
        return document

    def texte_publie(self):
        document = self.jusqu_a_validation()
        self.agir("valider", document, self.responsable)
        self.agir("publier", document, self.responsable)
        return document

    def est_public(self, document):
        return documents_publics().filter(pk=document.pk).exists()


class CircuitTests(BaseCircuit):
    def test_circuit_complet_jusqu_a_la_publication(self):
        document = self.jusqu_a_validation()
        self.assertEqual(self.etat(document), Etat.VALIDATION)
        self.assertFalse(self.est_public(document))

        self.agir("valider", document, self.responsable)
        self.assertEqual(self.etat(document), Etat.VALIDATION)  # la validation n'est pas une étape
        version = document.versions.get()
        version.refresh_from_db()
        self.assertEqual(version.statut, "VALIDEE")
        self.assertEqual(version.validateur, self.responsable)
        self.assertTrue(
            StatutHistorique.objects.filter(
                texte=document.texte_juridique, valide_par=self.responsable
            ).exists()
        )

        self.agir("publier", document, self.responsable)
        self.assertEqual(self.etat(document), Etat.PUBLIE)
        self.assertEqual(Publication.objects.filter(document=document, etat="PUBLIE").count(), 1)
        self.assertTrue(self.est_public(document))
        instance = WorkflowInstance.objects.get(document=document)
        self.assertEqual(instance.transitions.count(), 5)  # ouverture + 4 changements d'étape

    def test_un_agent_apmf_ne_peut_rien_faire_sur_le_circuit(self):
        document = self.deposer_texte()
        with self.assertRaises(PermissionDenied):
            services.appliquer("preparer", document, self.agent)
        self.assertTrue(
            AuditLog.objects.filter(
                action=AuditLog.Action.REFUS_ACCES, objet_id=str(document.public_id)
            ).exists()
        )

    def test_un_agent_juridique_ne_valide_ni_ne_publie(self):
        document = self.jusqu_a_validation()
        with self.assertRaises(PermissionDenied):
            self.agir("valider", document)
        with self.assertRaises(PermissionDenied):
            self.agir("publier", document)
        self.agir("valider", document, self.responsable)  # le responsable, lui, peut

    def test_on_ne_saute_pas_d_etape(self):
        document = self.deposer_texte()
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("soumettre", document)
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("publier", document, self.responsable)

    def test_soumission_refusee_si_la_fiche_est_incomplete(self):
        document = self.deposer_texte()
        self.creer_fiche(document, source="")
        self.agir("preparer", document)
        with self.assertRaises(services.ErreurWorkflow) as contexte:
            self.agir("soumettre", document)
        self.assertIn("source", str(contexte.exception))

    def test_la_publication_exige_la_validation_prealable(self):
        document = self.jusqu_a_validation()
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("publier", document, self.responsable)
        self.assertFalse(self.est_public(document))

    def test_retour_pour_correction(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.avancer(document, "preparer", "soumettre")
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("retourner", document)  # le motif est obligatoire
        self.agir("retourner", document, commentaire="Source à préciser")
        self.assertEqual(self.etat(document), Etat.RETOUR_CORRECTION)
        transition = WorkflowInstance.objects.get(document=document).transitions.get(
            etat_arrivee=Etat.RETOUR_CORRECTION
        )
        self.assertEqual(transition.commentaire, "Source à préciser")

        self.creer_fiche(document, source="Journal officiel n° 1")  # modifiable à nouveau
        self.agir("reprendre", document)
        self.assertEqual(self.etat(document), Etat.PREPARATION)

    def test_la_fiche_n_est_plus_modifiable_apres_la_soumission(self):
        document = self.deposer_texte()
        self.creer_fiche(document)
        self.avancer(document, "preparer", "soumettre")
        with self.assertRaises(services.ErreurWorkflow):
            self.creer_fiche(document, numero="2026-999")

    def test_retrait_exige_un_motif_et_depublie(self):
        document = self.texte_publie()
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("retirer", document, self.responsable)
        self.agir("retirer", document, self.responsable, "Erreur de transcription")
        publication = Publication.objects.get(document=document)
        self.assertEqual(publication.etat, "RETIRE")
        self.assertEqual(publication.retire_par, self.responsable)
        self.assertEqual(publication.motif_retrait, "Erreur de transcription")
        self.assertEqual(self.etat(document), Etat.RETIRE)
        self.assertFalse(self.est_public(document))

    def test_suspension_puis_levee(self):
        document = self.texte_publie()
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("suspendre", document, self.responsable)
        self.agir("suspendre", document, self.responsable, "Vérification en cours")
        self.assertEqual(self.etat(document), Etat.SUSPENDU)
        self.assertFalse(self.est_public(document))
        self.agir("lever", document, self.responsable)
        self.assertEqual(self.etat(document), Etat.PUBLIE)
        self.assertTrue(self.est_public(document))

    def test_republication_apres_retrait(self):
        document = self.texte_publie()
        self.agir("retirer", document, self.responsable, "Retrait de test")
        self.avancer(document, "reprendre", "soumettre", "verifier")
        self.agir("publier", document, self.responsable)  # rien de nouveau à valider
        self.assertEqual(Publication.objects.filter(document=document).count(), 2)
        self.assertTrue(self.est_public(document))

    def test_une_nouvelle_version_doit_etre_validee_avant_publication(self):
        document = self.texte_publie()
        self.agir("retirer", document, self.responsable, "Mise à jour")
        self.agir("reprendre", document)
        ged_services.ajouter_version(
            document=Document.objects.get(pk=document.pk),
            fichier=televerse("v2.pdf", pdf_avec_texte("Version deux")),
            auteur=self.juriste,
            motif="Correction",
        )
        self.avancer(document, "soumettre", "verifier")
        with self.assertRaises(services.ErreurWorkflow):
            self.agir("publier", document, self.responsable)  # la version 2 n'est pas validée
        self.agir("valider", document, self.responsable)
        self.agir("publier", document, self.responsable)
        document.refresh_from_db()
        self.assertEqual(document.version_courante.numero, 2)
        derniere = Publication.objects.filter(document=document).order_by("-id").first()
        self.assertEqual(derniere.version.numero, 2)

    def test_circuit_standard_sans_fiche_juridique_avec_complementaires_notifications_et_publication(self):
        from apps.juridique.models import TexteJuridique
        from apps.notifications.models import Notification

        document = self.deposer_standard()
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())
        self.agir("preparer", document, self.agent)
        services.enregistrer_fiche(
            document,
            self.agent,
            {"numero": "STD-2026-01", "objet": "Informations complémentaires standard"},
        )
        representation = services.representer_fiche(document, self.agent)
        self.assertFalse(representation["est_juridique"])
        self.assertEqual(representation["fiche"]["numero"], "STD-2026-01")
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())

        self.agir("soumettre", document, self.agent)
        self.assertEqual(self.etat(document), Etat.VALIDATION)
        self.assertTrue(
            Notification.objects.filter(
                destinataire=self.responsable,
                type=Notification.Type.DOCUMENT_A_VALIDER,
                objet_type="ged.document",
                objet_id=str(document.public_id),
                message__icontains="validation",
            ).exists()
        )
        self.assertFalse(
            Notification.objects.filter(
                destinataire=self.juriste,
                type=Notification.Type.DOCUMENT_A_VALIDER,
                objet_id=str(document.public_id),
            ).exists()
        )
        with self.assertRaises(services.ErreurWorkflow):
            services.enregistrer_fiche(document, self.agent, {"objet": "Modification tardive"})

        self.agir("valider", document, self.responsable)
        document.refresh_from_db()
        self.assertEqual(document.version_courante.statut, "VALIDEE")
        self.agir("publier", document, self.responsable)
        self.assertEqual(self.etat(document), Etat.PUBLIE)
        self.assertTrue(self.est_public(document))
        self.assertFalse(TexteJuridique.objects.filter(document=document).exists())
        self.assertEqual(
            WorkflowInstance.objects.get(document=document).definition,
            WorkflowInstance.Definition.GED_STANDARD,
        )

    def test_standard_refuse_soumission_sans_enregistrement_complementaire(self):
        document = self.deposer_standard()

        self.agir("preparer", document, self.agent)

        detail = services.detail(document, self.agent)
        self.assertFalse(detail["fiche_complete"])

        action = next(
            a for a in detail["actions"]
            if a["code"] == "soumettre"
        )
        self.assertTrue(action["bloquee"])
        self.assertIn("informations", action["raison"])

        with self.assertRaises(services.ErreurWorkflow) as contexte:
            self.agir("soumettre", document, self.agent)

        self.assertIn("informations", str(contexte.exception))
        self.assertEqual(self.etat(document), Etat.PREPARATION)

        # Une sauvegarde partielle suffit pour un document standard.
        # Les 14 champs restent inchanges et ne deviennent pas tous obligatoires.
        services.enregistrer_fiche(
            document,
            self.agent,
            {"objet": "Informations complementaires enregistrees."},
        )

        document.refresh_from_db()

        detail = services.detail(document, self.agent)
        self.assertTrue(detail["fiche_complete"])

        action = next(
            a for a in detail["actions"]
            if a["code"] == "soumettre"
        )
        self.assertFalse(action["bloquee"])

        self.agir("soumettre", document, self.agent)
        self.assertEqual(self.etat(document), Etat.VALIDATION)

    def test_responsable_accede_au_standard_confidentiel_uniquement_en_validation(self):
        from apps.accounts import policy

        document = self.deposer_standard(
            titre="Standard confidentiel interservice",
            auteur=self.autre,
            niveau="confidentiel",
        )
        self.assertFalse(policy.peut(self.responsable, policy.Action.CONSULTER, document))
        self.assertFalse(
            policy.queryset_visible(self.responsable).filter(pk=document.pk).exists()
        )

        self.agir("preparer", document, self.autre)

        services.enregistrer_fiche(
            document,
            self.autre,
            {"objet": "Informations complementaires enregistrees."},
        )

        self.agir("soumettre", document, self.autre)
        document.refresh_from_db()

        self.assertTrue(policy.peut(self.responsable, policy.Action.CONSULTER, document))
        self.assertTrue(policy.peut(self.responsable, policy.Action.TELECHARGER, document))
        self.assertFalse(policy.peut(self.responsable, policy.Action.MODIFIER, document))
        self.assertTrue(
            policy.queryset_visible(self.responsable).filter(pk=document.pk).exists()
        )
