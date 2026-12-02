from django.core.cache import cache
from rest_framework.test import APIClient

from apps.accounts import roles, tests_policy
from apps.audit.models import AuditLog
from apps.referentiels.models import (
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeRelation,
)

URL = "/api/referentiels/"
Action = AuditLog.Action


class BaseReferentiels(tests_policy.FabriqueTestCase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.service = cls.creer_service("SRF", "Service référentiels")
        cls.admin = cls.creer_utilisateur("ref_admin", roles.ADMIN_APPLICATIF, cls.service)
        cls.admin_sys = cls.creer_utilisateur("ref_sys", roles.ADMIN_SYSTEME)
        cls.agent = cls.creer_utilisateur("ref_agent", roles.AGENT_APMF, cls.service)
        cls.agent_jur = cls.creer_utilisateur("ref_agent_jur", roles.AGENT_JURIDIQUE, cls.service)
        cls.resp = cls.creer_utilisateur("ref_resp", roles.RESPONSABLE_JURIDIQUE, cls.service)

    def setUp(self):
        super().setUp()
        cache.clear()
        self.client = APIClient()

    def connecter(self, utilisateur):
        self.client.force_authenticate(utilisateur)

    def poster(self, rubrique, charge):
        return self.client.post(f"{URL}{rubrique}/", charge, format="json")

    def modifier(self, rubrique, pk, charge):
        return self.client.patch(f"{URL}{rubrique}/{pk}/", charge, format="json")

    def action(self, rubrique, pk, nom):
        return self.client.post(f"{URL}{rubrique}/{pk}/{nom}/", {}, format="json")

    def evenements(self, action, objet_type, pk):
        return AuditLog.objects.filter(action=action, objet_type=objet_type, objet_id=str(pk))


class AccesTests(BaseReferentiels):
    def test_anonyme_refuse(self):
        for chemin in ("", "statuts/"):
            self.assertIn(self.client.get(URL + chemin).status_code, (401, 403))
        self.assertIn(self.poster("statuts", {"code": "x", "libelle": "X"}).status_code, (401, 403))

    def test_roles_sans_acces(self):
        for utilisateur in (self.agent, self.admin_sys):
            self.connecter(utilisateur)
            self.assertEqual(self.client.get(URL).status_code, 403)
            self.assertEqual(self.client.get(URL + "statuts/").status_code, 403)
            self.assertEqual(self.poster("types-document", {"code": "zz", "libelle": "ZZ"}).status_code, 403)
        self.assertTrue(
            AuditLog.objects.filter(
                action=Action.REFUS_ACCES,
                username_snapshot="ref_agent",
                objet_type__startswith="referentiels.",
            ).exists()
        )
        self.assertFalse(TypeDocument.objects.filter(code="zz").exists())

    def test_lecture_et_droits_d_ecriture_par_role(self):
        attendu = {
            self.admin: {"types-document": True, "services": True, "statuts": False, "niveaux": False},
            self.agent_jur: {"types-document": False, "statuts": False},
            self.resp: {"types-document": False, "services": False, "statuts": True, "niveaux": True},
        }
        for utilisateur, droits in attendu.items():
            self.connecter(utilisateur)
            reponse = self.client.get(URL)
            self.assertEqual(reponse.status_code, 200)
            rubriques = {r["slug"]: r["peut_modifier"] for r in reponse.data["rubriques"]}
            for slug, peut in droits.items():
                self.assertEqual(rubriques[slug], peut, f"{utilisateur.username} / {slug}")
            self.assertEqual(self.client.get(URL + "statuts/").status_code, 200)
        self.connecter(self.admin)
        self.assertEqual(self.client.get(URL + "inconnu/").status_code, 404)

    def test_ecriture_refusee_hors_role(self):
        # L'administrateur applicatif ne décide pas des statuts juridiques ; le juridique ne gère pas les services.
        self.connecter(self.admin)
        self.assertEqual(self.poster("statuts", {"code": "test_x", "libelle": "X"}).status_code, 403)
        self.assertFalse(StatutJuridique.objects.filter(code="test_x").exists())
        statut = StatutJuridique.objects.create(code="test_y", libelle="Y")
        self.assertEqual(self.modifier("statuts", statut.pk, {"autorise_publication": True}).status_code, 403)
        statut.refresh_from_db()
        self.assertFalse(statut.autorise_publication)
        self.connecter(self.agent_jur)
        self.assertEqual(self.poster("statuts", {"code": "test_z", "libelle": "Z"}).status_code, 403)
        self.connecter(self.resp)
        self.assertEqual(self.poster("types-document", {"code": "test_t", "libelle": "T"}).status_code, 403)
        self.assertEqual(self.poster("services", {"code": "TS", "libelle": "T", "niveau": "DIRECTION"}).status_code, 403)


class CreationEtModificationTests(BaseReferentiels):
    def setUp(self):
        super().setUp()
        self.connecter(self.admin)

    def test_creation_journalisee(self):
        reponse = self.poster("types-document", {"code": "note_test", "libelle": "Note de test", "ordre": 5})
        self.assertEqual(reponse.status_code, 201)
        element = TypeDocument.objects.get(code="note_test")
        self.assertEqual((element.libelle, element.ordre, element.actif), ("Note de test", 5, True))
        evenement = self.evenements(Action.CREATION, "referentiels.typedocument", element.pk).get()
        self.assertEqual(evenement.nouvelle_valeur["libelle"], "Note de test")
        self.assertEqual(evenement.username_snapshot, "ref_admin")

    def test_creations_refusees(self):
        TypeDocument.objects.create(code="existant", libelle="Existant")
        cas = {
            "code existant (casse différente)": {"code": "EXISTANT", "libelle": "X"},
            "code avec espace": {"code": "avec espace", "libelle": "X"},
            "code vide": {"code": "  ", "libelle": "X"},
            "code absent": {"libelle": "X"},
            "libellé vide": {"code": "ok_1", "libelle": ""},
            "libellé absent": {"code": "ok_2"},
            "ordre négatif": {"code": "ok_3", "libelle": "X", "ordre": -1},
            "champ actif refusé": {"code": "ok_4", "libelle": "X", "actif": False},
            "champ inconnu": {"code": "ok_5", "libelle": "X", "pirate": 1},
        }
        avant = TypeDocument.objects.count()
        for nom, charge in cas.items():
            with self.subTest(cas=nom):
                self.assertEqual(self.poster("types-document", charge).status_code, 400)
        self.assertEqual(TypeDocument.objects.count(), avant)

    def test_code_et_activation_non_modifiables_par_patch(self):
        element = TypeDocument.objects.create(code="fixe", libelle="Fixe")
        for charge in ({"code": "autre"}, {"actif": False}):
            self.assertEqual(self.modifier("types-document", element.pk, charge).status_code, 400)
        element.refresh_from_db()
        self.assertEqual((element.code, element.actif), ("fixe", True))

    def test_modification_journalisee_avec_anciennes_valeurs(self):
        element = TypeDocument.objects.create(code="modif", libelle="Avant", ordre=1)
        reponse = self.modifier("types-document", element.pk, {"libelle": "Après", "ordre": 7})
        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.data["libelle"], "Après")
        evenement = self.evenements(Action.MODIFICATION, "referentiels.typedocument", element.pk).get()
        self.assertEqual(evenement.ancienne_valeur, {"libelle": "Avant", "ordre": 1})
        self.assertEqual(evenement.nouvelle_valeur, {"libelle": "Après", "ordre": 7})

    def test_modification_sans_changement_non_journalisee(self):
        element = TypeDocument.objects.create(code="stable", libelle="Stable")
        self.assertEqual(self.modifier("types-document", element.pk, {"libelle": "Stable"}).status_code, 200)
        self.assertFalse(self.evenements(Action.MODIFICATION, "referentiels.typedocument", element.pk).exists())

    def test_desactivation_et_reactivation(self):
        element = TypeDocument.objects.create(code="cycle", libelle="Cycle")
        reponse = self.action("types-document", element.pk, "desactiver")
        self.assertEqual(reponse.status_code, 200)
        self.assertFalse(reponse.data["actif"])
        liste = self.client.get(URL + "types-document/").data["elements"]
        self.assertFalse(next(e for e in liste if e["code"] == "cycle")["actif"])  # reste listé
        self.assertTrue(self.action("types-document", element.pk, "reactiver").data["actif"])
        self.assertEqual(
            self.evenements(Action.MODIFICATION, "referentiels.typedocument", element.pk).count(), 2
        )


class StatutsJuridiquesTests(BaseReferentiels):
    def setUp(self):
        super().setUp()
        self.connecter(self.resp)

    def test_reglage_publiable_trace(self):
        reponse = self.poster(
            "statuts",
            {"code": "test_pub", "libelle": "Test publiable", "autorise_publication": True, "est_applicable": True},
        )
        self.assertEqual(reponse.status_code, 201)
        self.assertTrue(reponse.data["autorise_publication"])
        self.assertEqual(reponse.data["documents_publies"], 0)
        statut = StatutJuridique.objects.get(code="test_pub")

        reponse = self.modifier("statuts", statut.pk, {"autorise_publication": False})
        self.assertEqual(reponse.status_code, 200)
        statut.refresh_from_db()
        self.assertFalse(statut.autorise_publication)
        self.assertTrue(statut.est_applicable)
        evenement = self.evenements(Action.MODIFICATION, "referentiels.statutjuridique", statut.pk).get()
        self.assertEqual(evenement.ancienne_valeur, {"autorise_publication": True})
        self.assertEqual(evenement.nouvelle_valeur["autorise_publication"], False)
        self.assertEqual(evenement.nouvelle_valeur["documents_publies_concernes"], 0)

    def test_creation_par_defaut_non_publiable(self):
        self.assertEqual(self.poster("statuts", {"code": "test_def", "libelle": "Défaut"}).status_code, 201)
        self.assertFalse(StatutJuridique.objects.get(code="test_def").autorise_publication)

    def test_codes_systeme_non_desactivables(self):
        for code in ("non_verifie", "a_verifier"):
            statut, _ = StatutJuridique.objects.get_or_create(code=code, defaults={"libelle": code})
            reponse = self.action("statuts", statut.pk, "desactiver")
            self.assertEqual(reponse.status_code, 400, code)
            statut.refresh_from_db()
            self.assertTrue(statut.actif)
            self.assertTrue(
                next(e for e in self.client.get(URL + "statuts/").data["elements"] if e["code"] == code)["protege"]
            )


class ArbresEtServicesTests(BaseReferentiels):
    def setUp(self):
        super().setUp()
        self.connecter(self.admin)

    def test_categories_arbre(self):
        self.assertEqual(self.poster("categories", {"code": "racine_t", "libelle": "Racine"}).status_code, 201)
        self.assertEqual(
            self.poster("categories", {"code": "enfant_t", "libelle": "Enfant", "parent": "racine_t"}).status_code, 201
        )
        racine = self.client.get(URL + "categories/").data["elements"]
        racine = next(e for e in racine if e["code"] == "racine_t")
        enfant = next(e for e in self.client.get(URL + "categories/").data["elements"] if e["code"] == "enfant_t")
        self.assertEqual(enfant["parent"]["code"], "racine_t")
        # cycle et auto-référence refusés
        self.assertEqual(self.modifier("categories", racine["id"], {"parent": "enfant_t"}).status_code, 400)
        self.assertEqual(self.modifier("categories", racine["id"], {"parent": "racine_t"}).status_code, 400)
        # on ne désactive pas un parent dont un enfant est actif
        self.assertEqual(self.action("categories", racine["id"], "desactiver").status_code, 400)
        self.assertEqual(self.action("categories", enfant["id"], "desactiver").status_code, 200)
        self.assertEqual(self.action("categories", racine["id"], "desactiver").status_code, 200)
        # impossible de rattacher à un parent désactivé ou de réactiver l'enfant sous un parent désactivé
        self.assertEqual(
            self.poster("categories", {"code": "autre_t", "libelle": "Autre", "parent": "racine_t"}).status_code, 400
        )
        self.assertEqual(self.action("categories", enfant["id"], "reactiver").status_code, 400)

    def test_services(self):
        self.assertEqual(
            self.poster("services", {"code": "DIR_T", "libelle": "Direction T", "niveau": "DIRECTION"}).status_code, 201
        )
        self.assertEqual(
            self.poster(
                "services", {"code": "SRV_T", "libelle": "Service T", "niveau": "SERVICE", "parent": "DIR_T"}
            ).status_code,
            201,
        )
        # une direction n'a pas de parent ; niveau inconnu refusé
        self.assertEqual(
            self.poster(
                "services", {"code": "DIR_U", "libelle": "U", "niveau": "DIRECTION", "parent": "DIR_T"}
            ).status_code,
            400,
        )
        self.assertEqual(self.poster("services", {"code": "SRV_V", "libelle": "V", "niveau": "AUTRE"}).status_code, 400)
        direction = next(e for e in self.client.get(URL + "services/").data["elements"] if e["code"] == "DIR_T")
        self.assertEqual(self.action("services", direction["id"], "desactiver").status_code, 400)  # service actif rattaché
        # un service qui a des comptes actifs ne se désactive pas
        self.assertEqual(self.action("services", self.service.pk, "desactiver").status_code, 400)
        self.service.refresh_from_db()
        self.assertTrue(self.service.actif)


class NiveauxEtRelationsTests(BaseReferentiels):
    def test_niveaux_rangs_proteges(self):
        niveau = NiveauConfidentialite.objects.order_by("rang").first() or NiveauConfidentialite.objects.create(
            code="public", libelle="Public", rang=1
        )
        rang = niveau.rang
        self.connecter(self.resp)
        self.assertEqual(self.poster("niveaux", {"code": "nouveau", "libelle": "N", "rang": 9}).status_code, 400)
        self.assertEqual(self.action("niveaux", niveau.pk, "desactiver").status_code, 400)
        self.assertEqual(self.modifier("niveaux", niveau.pk, {"rang": 9}).status_code, 400)
        self.assertEqual(self.modifier("niveaux", niveau.pk, {"libelle": "Public (libellé modifié)"}).status_code, 200)
        niveau.refresh_from_db()
        self.assertEqual((niveau.rang, niveau.libelle), (rang, "Public (libellé modifié)"))
        self.connecter(self.admin)
        self.assertEqual(self.modifier("niveaux", niveau.pk, {"libelle": "Piraté"}).status_code, 403)

    def test_types_relation_inverse_apparie(self):
        self.connecter(self.resp)
        self.assertEqual(self.poster("types-relation", {"code": "rel_a", "libelle": "Rel A"}).status_code, 201)
        reponse = self.poster(
            "types-relation", {"code": "rel_b", "libelle": "Rel B", "est_principal": False, "inverse": "rel_a"}
        )
        self.assertEqual(reponse.status_code, 201)
        a, b = TypeRelation.objects.get(code="rel_a"), TypeRelation.objects.get(code="rel_b")
        self.assertEqual(a.inverse_id, b.pk)  # l'appariement se fait dans les deux sens
        self.assertEqual(b.inverse_id, a.pk)
        self.assertFalse(b.est_principal)
        # un type qui a déjà un inverse n'en reçoit pas un second ; l'inverse ne se modifie plus
        self.assertEqual(
            self.poster("types-relation", {"code": "rel_c", "libelle": "C", "inverse": "rel_a"}).status_code, 400
        )
        self.assertEqual(self.modifier("types-relation", b.pk, {"inverse": "rel_b"}).status_code, 400)
        self.assertEqual(self.modifier("types-relation", b.pk, {"est_principal": True}).status_code, 400)
        self.assertEqual(self.modifier("types-relation", b.pk, {"effet_sur_statut": True}).status_code, 200)