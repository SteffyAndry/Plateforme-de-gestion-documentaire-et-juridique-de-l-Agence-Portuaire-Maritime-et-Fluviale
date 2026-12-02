from datetime import date, timedelta

from django.contrib.auth.models import AnonymousUser
from django.test import TestCase
from django.utils import timezone

from apps.accounts import roles
from apps.accounts.models import Service, Utilisateur
from apps.accounts.policy import Action, documents_publics, peut, queryset_visible
from apps.ged.models import Document, Dossier, DroitAcces, Version
from apps.juridique.models import TexteJuridique
from apps.publication.models import Publication
from apps.referentiels.models import (
    Autorite,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeTexte,
)
from apps.workflow.models import WorkflowInstance


class FabriqueTestCase(TestCase):
    """Outils communs : référentiels, services, utilisateurs, documents, publications."""

    @classmethod
    def setUpTestData(cls):
        cls.niveaux = {
            rang: NiveauConfidentialite.objects.get_or_create(
                rang=rang, defaults={"code": f"test_rang_{rang}", "libelle": f"Niveau {rang}"}
            )[0]
            for rang in (1, 2, 3, 4)
        }
        cls.type_doc = TypeDocument.objects.get_or_create(
            code="test_policy", defaults={"libelle": "Type de test"}
        )[0]
        cls.type_texte = TypeTexte.objects.get_or_create(
            code="test_policy", defaults={"libelle": "Texte de test"}
        )[0]
        cls.autorite = Autorite.objects.get_or_create(
            code="test_policy", defaults={"libelle": "Autorité de test"}
        )[0]
        cls.statut_publiable = StatutJuridique.objects.get_or_create(
            code="test_publiable",
            defaults={"libelle": "Publiable (test)", "autorise_publication": True},
        )[0]
        cls.statut_non_publiable = StatutJuridique.objects.get_or_create(
            code="test_non_publiable",
            defaults={"libelle": "Non publiable (test)", "autorise_publication": False},
        )[0]
        cls.u = {}

    @classmethod
    def creer_service(cls, code, libelle, parent=None):
        return Service.objects.get_or_create(
            code=code,
            defaults={"libelle": libelle, "niveau": Service.Niveau.SERVICE, "parent": parent},
        )[0]

    @classmethod
    def creer_utilisateur(cls, nom, role=None, service=None, **extra):
        utilisateur = Utilisateur.objects.create_user(
            nom, f"{nom}@apmf.local", "motdepasse-long-1", service=service, **extra
        )
        if role:
            roles.attribuer_role(utilisateur, role)
        cls.u[nom] = utilisateur
        return utilisateur

    @classmethod
    def creer_document(cls, titre, rang, service, proprietaire, **extra):
        return Document.objects.create(
            titre=titre,
            type_document=cls.type_doc,
            service=service,
            proprietaire=proprietaire,
            niveau_confidentialite=cls.niveaux[rang],
            **extra,
        )

    @classmethod
    def creer_fiche(cls, document, createur, statut):
        """Fiche juridique complète (exigée par le trigger de publication)."""
        return TexteJuridique.objects.create(
            document=document,
            type_texte=cls.type_texte,
            numero="1",
            titre_officiel=document.titre,
            date_texte=date(2020, 1, 1),
            autorite=cls.autorite,
            source="Journal officiel (test)",
            statut=statut,
            cree_par=createur,
        )

    @classmethod
    def creer_version(cls, document, auteur, statut, validateur=None):
        return Version.objects.create(
            document=document,
            numero=1,
            fichier_chemin="test/fichier.pdf",
            nom_original="fichier.pdf",
            mime="application/pdf",
            taille_octets=1,
            sha256="a" * 64,
            auteur=auteur,
            statut=statut,
            validateur=validateur,
            date_validation=timezone.now() if validateur else None,
        )

    @classmethod
    def creer_workflow(cls, document, etat, createur):
        return WorkflowInstance.objects.create(
            document=document,
            definition=WorkflowInstance.Definition.JURIDIQUE,
            etat=etat,
            cree_par=createur,
        )

    @classmethod
    def publier(cls, document, acteur, etat=Publication.Etat.PUBLIE):
        """Crée une version validée puis la publication. Un texte juridique doit déjà avoir
        sa fiche complète et un statut publiable (sinon le trigger refuse)."""
        version = cls.creer_version(
            document, acteur, Version.Statut.VALIDEE, validateur=acteur
        )
        extra = {}
        if etat != Publication.Etat.PUBLIE:
            extra = {"retire_par": acteur, "date_retrait": timezone.now(), "motif_retrait": "test"}
        Publication.objects.create(
            document=document, version=version, etat=etat, publie_par=acteur, **extra
        )
        return version


class PolitiqueAccesTests(FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        sj = cls.creer_service("SJ", "Service juridique")
        direction = Service.objects.get_or_create(
            code="DIR",
            defaults={"libelle": "Direction", "niveau": Service.Niveau.DIRECTION},
        )[0]
        sa = cls.creer_service("SA", "Service A", parent=direction)
        sb = cls.creer_service("SB", "Service B")

        A = roles
        cls.creer_utilisateur("admin_sys", A.ADMIN_SYSTEME)
        cls.creer_utilisateur("admin_app", A.ADMIN_APPLICATIF)
        cls.creer_utilisateur("sans_role")
        cls.creer_utilisateur("inactif", A.AGENT_APMF, sa, is_active=False)
        cls.creer_utilisateur(
            "expire", A.AGENT_APMF, sa, date_expiration=timezone.now() - timedelta(days=1)
        )
        cls.creer_utilisateur("agent_a", A.AGENT_APMF, sa)
        cls.creer_utilisateur("agent_b", A.AGENT_APMF, sb)
        cls.creer_utilisateur("chef_dir", A.AGENT_APMF, direction)
        cls.creer_utilisateur("agent_jur", A.AGENT_JURIDIQUE, sj)
        cls.creer_utilisateur("resp_jur", A.RESPONSABLE_JURIDIQUE, sj)
        cls.creer_utilisateur("depositaire", A.AGENT_APMF)
        dep = cls.u["depositaire"]
        resp = cls.u["resp_jur"]

        d1 = Dossier.objects.create(
            nom="D1", service=sa, niveau_confidentialite=cls.niveaux[3], proprietaire=dep
        )
        d2 = Dossier.objects.create(
            nom="D2", parent=d1, service=sa, niveau_confidentialite=cls.niveaux[3], proprietaire=dep
        )
        d3 = Dossier.objects.create(
            nom="D3", service=sa, niveau_confidentialite=cls.niveaux[3], proprietaire=dep
        )

        cls.docs = {}

        def doc(nom, rang, service, **extra):
            cls.docs[nom] = cls.creer_document(nom, rang, service, dep, **extra)
            return cls.docs[nom]

        doc("int_A", 2, sa)
        doc("conf_A", 3, sa)
        doc("restreint_A", 4, sa)
        doc("pub_B", 1, sb)
        doc("conf_B", 3, sb)
        doc("supprime", 2, sa, etat_cycle=Document.EtatCycle.SUPPRIME_LOGIQUE)
        doc("in_dossier", 4, sa, dossier=d2)
        doc("noherite", 4, sa, dossier=d3)

        brouillon = doc("jur_brouillon", 2, sj, est_juridique=True)
        cls.creer_workflow(brouillon, WorkflowInstance.Etat.BROUILLON, dep)

        a_valider = doc("jur_a_valider", 2, sj, est_juridique=True)
        cls.creer_workflow(a_valider, WorkflowInstance.Etat.VALIDATION, dep)
        v = cls.creer_version(a_valider, dep, Version.Statut.SOUMISE)
        Document.objects.filter(pk=a_valider.pk).update(version_courante=v)

        valide = doc("jur_valid", 2, sj, est_juridique=True)
        cls.creer_workflow(valide, WorkflowInstance.Etat.VALIDATION, dep)
        v = cls.creer_version(valide, resp, Version.Statut.VALIDEE, validateur=resp)
        Document.objects.filter(pk=valide.pk).update(version_courante=v)

        publie = doc("jur_publie", 1, sj, est_juridique=True)
        cls.creer_workflow(publie, WorkflowInstance.Etat.PUBLIE, dep)
        cls.creer_fiche(publie, resp, cls.statut_publiable)
        v = cls.publier(publie, resp)
        Document.objects.filter(pk=publie.pk).update(version_courante=v)

        D = DroitAcces.Droit
        DroitAcces.objects.create(
            dossier=d1, utilisateur=cls.u["agent_b"], droit=D.LECTURE, herite=True
        )
        DroitAcces.objects.create(
            dossier=d3, utilisateur=cls.u["agent_a"], droit=D.LECTURE, herite=False
        )
        DroitAcces.objects.create(
            document=cls.docs["restreint_A"],
            utilisateur=cls.u["agent_a"],
            droit=D.ECRITURE,
            date_expiration=timezone.now() - timedelta(days=1),
        )
        DroitAcces.objects.create(
            document=cls.docs["conf_B"], utilisateur=cls.u["chef_dir"], droit=D.ECRITURE
        )
        DroitAcces.objects.create(
            document=cls.docs["pub_B"], utilisateur=cls.u["agent_b"], droit=D.GESTION
        )

    # -- utilitaires --------------------------------------------------------

    def doc(self, nom):
        """Relit le document en base (évite les caches de relations)."""
        return Document.objects.get(pk=self.docs[nom].pk)

    @staticmethod
    def titres(queryset):
        return set(queryset.values_list("titre", flat=True))

    def verifier(self, action, cas):
        for nom_u, nom_d, attendu in cas:
            with self.subTest(action=action, utilisateur=nom_u, document=nom_d):
                self.assertEqual(peut(self.u[nom_u], action, self.doc(nom_d)), attendu)

    # -- consultation et visibilité ----------------------------------------

    def test_consultation_et_visibilite(self):
        juristes = {"int_A", "pub_B", "jur_brouillon", "jur_a_valider", "jur_valid", "jur_publie"}
        attendu = {
            "admin_sys": set(),
            "admin_app": set(),
            "sans_role": set(),
            "inactif": set(),
            "expire": set(),
            "agent_a": {"int_A", "conf_A", "pub_B", "jur_publie"},
            "agent_b": {"int_A", "pub_B", "conf_B", "jur_publie", "in_dossier"},
            "chef_dir": {"int_A", "conf_A", "pub_B", "conf_B", "jur_publie"},
            "agent_jur": juristes,
            "resp_jur": juristes,
            "depositaire": set(self.docs) - {"supprime"},
        }
        for nom_u, visibles in attendu.items():
            utilisateur = self.u[nom_u]
            with self.subTest(utilisateur=nom_u, controle="queryset"):
                self.assertEqual(self.titres(queryset_visible(utilisateur)), visibles)
            for nom_d in self.docs:
                with self.subTest(utilisateur=nom_u, document=nom_d, controle="peut"):
                    self.assertEqual(
                        peut(utilisateur, Action.CONSULTER, self.doc(nom_d)),
                        nom_d in visibles,
                    )

    # -- téléchargement ------------------------------------------------------

    def test_telechargement(self):
        self.verifier(
            Action.TELECHARGER,
            [
                ("agent_a", "int_A", True),
                ("agent_a", "restreint_A", False),
                ("agent_b", "conf_B", True),
                ("agent_b", "in_dossier", False),  # simple droit de lecture
                ("depositaire", "restreint_A", True),
                ("admin_sys", "int_A", False),
                ("inactif", "int_A", False),
                ("expire", "int_A", False),
            ],
        )
        self.assertTrue(peut(self.u["agent_b"], Action.CONSULTER, self.doc("in_dossier")))

    # -- modification --------------------------------------------------------

    def test_modification(self):
        self.verifier(
            Action.MODIFIER,
            [
                ("depositaire", "int_A", True),
                ("depositaire", "supprime", False),
                ("depositaire", "jur_brouillon", True),
                ("depositaire", "jur_valid", False),  # workflow en validation
                ("depositaire", "jur_publie", False),  # workflow publié
                ("agent_jur", "jur_brouillon", True),
                ("agent_jur", "jur_valid", False),
                ("agent_jur", "int_A", False),
                ("resp_jur", "jur_brouillon", True),
                ("agent_a", "int_A", False),
                ("agent_a", "restreint_A", False),  # droit expiré
                ("chef_dir", "conf_B", True),  # droit explicite d'écriture
                ("agent_b", "conf_B", False),
                ("admin_app", "int_A", False),
            ],
        )

    # -- validation et publication ------------------------------------------

    def test_valider_et_publier(self):
        self.verifier(
            Action.VALIDER,
            [
                ("resp_jur", "jur_valid", True),
                ("resp_jur", "jur_a_valider", True),
                ("resp_jur", "jur_brouillon", False),
                ("resp_jur", "jur_publie", False),
                ("resp_jur", "int_A", False),  # document non juridique
                ("agent_jur", "jur_valid", False),
                ("depositaire", "jur_valid", False),
                ("admin_app", "jur_valid", False),
            ],
        )
        self.verifier(
            Action.PUBLIER,
            [
                ("resp_jur", "jur_valid", True),
                ("resp_jur", "jur_a_valider", False),  # version non validée
                ("resp_jur", "jur_brouillon", False),
                ("agent_jur", "jur_valid", False),
                ("depositaire", "jur_valid", False),
            ],
        )

    # -- retrait et gestion des droits --------------------------------------

    def test_retrait_et_gestion_des_droits(self):
        self.verifier(
            Action.RETIRER_PUBLICATION,
            [
                ("resp_jur", "jur_publie", True),
                ("resp_jur", "jur_valid", False),  # pas de publication active
                ("agent_jur", "jur_publie", False),
                ("depositaire", "jur_publie", False),
            ],
        )
        self.verifier(
            Action.GERER_DROITS,
            [
                ("agent_b", "pub_B", True),  # droit explicite de gestion
                ("agent_a", "pub_B", False),
                ("depositaire", "int_A", False),  # propriétaire : écriture seulement
                ("resp_jur", "jur_publie", True),
                ("agent_jur", "jur_publie", False),
                ("admin_app", "jur_publie", False),
            ],
        )

    # -- cas limites ---------------------------------------------------------

    def test_anonyme_et_action_inconnue(self):
        anonyme = AnonymousUser()
        self.assertEqual(queryset_visible(anonyme).count(), 0)
        self.assertFalse(peut(anonyme, Action.CONSULTER, self.doc("pub_B")))
        with self.assertRaises(ValueError):
            peut(self.u["resp_jur"], "ACTION_INVENTEE", self.doc("int_A"))


class PortailPublicTests(FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        sj = cls.creer_service("SJ", "Service juridique")
        resp = cls.creer_utilisateur("resp", roles.RESPONSABLE_JURIDIQUE, sj)
        cls.docs = {}

        def doc(nom, rang=1, juridique=False, publication=None):
            document = cls.creer_document(nom, rang, sj, resp, est_juridique=juridique)
            if juridique:
                cls.creer_fiche(document, resp, cls.statut_publiable)
            if publication:
                cls.publier(document, resp, etat=publication)
            cls.docs[nom] = document
            return document

        doc("ok_juridique", juridique=True, publication=Publication.Etat.PUBLIE)
        doc("ok_ordinaire", publication=Publication.Etat.PUBLIE)
        doc("suspendu", juridique=True, publication=Publication.Etat.SUSPENDU)
        doc("niveau_interne", rang=2, juridique=True, publication=Publication.Etat.PUBLIE)
        doc("non_publie", juridique=True)

        # Publication conforme, puis le statut devient non publiable.
        statut_refuse = doc("statut_refuse", juridique=True, publication=Publication.Etat.PUBLIE)
        TexteJuridique.objects.filter(document=statut_refuse).update(
            statut=cls.statut_non_publiable
        )

        # Publication conforme, puis le document est retiré du cycle actif.
        retire = doc("doc_retire", publication=Publication.Etat.PUBLIE)
        Document.objects.filter(pk=retire.pk).update(etat_cycle=Document.EtatCycle.RETIRE)

    def test_documents_publics(self):
        titres = set(documents_publics().values_list("titre", flat=True))
        self.assertEqual(titres, {"ok_juridique", "ok_ordinaire"})
