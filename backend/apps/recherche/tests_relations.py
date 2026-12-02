import json
from datetime import date

from django.utils import timezone

from apps.accounts import roles
from apps.ged.models import Document, Version
from apps.juridique.models import RelationJuridique, StatutHistorique, TexteJuridique
from apps.publication.models import Publication
from apps.referentiels.models import (
    Autorite,
    NiveauConfidentialite,
    StatutJuridique,
    TypeDocument,
    TypeRelation,
    TypeTexte,
)

from .tests import Fabrique


class FichePubliqueJuridiqueTests(Fabrique):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.resp = cls.creer_utilisateur("valideur_xyz", roles.RESPONSABLE_JURIDIQUE, cls.service_a)

    def creer_texte_public(self, numero, publie=True):
        document = Document.objects.create(
            titre=f"Arrêté {numero}",
            type_document=TypeDocument.objects.get(code="texte_juridique"),
            service=self.service_a,
            proprietaire=self.agent,
            niveau_confidentialite=NiveauConfidentialite.objects.get(code="public"),
            est_juridique=True,
        )
        texte = TexteJuridique.objects.create(
            document=document,
            type_texte=TypeTexte.objects.get(code="arrete"),
            numero=numero,
            annee=2026,
            titre_officiel=f"Arrêté {numero}",
            date_texte=date(2026, 9, 24),
            autorite=Autorite.objects.get(code="ministere_transports"),
            source="Journal officiel n° 3891",
            statut=StatutJuridique.objects.get(code="en_vigueur"),
            cree_par=self.agent,
        )
        version = Version.objects.create(
            document=document,
            numero=1,
            fichier_chemin="x",
            nom_original="x.pdf",
            mime="application/pdf",
            taille_octets=1,
            sha256="a" * 64,
            auteur=self.agent,
            statut="VALIDEE",
            validateur=self.resp,
            date_validation=timezone.now(),
        )
        if publie:
            Publication.objects.create(document=document, version=version, publie_par=self.resp)
        return texte

    def relier(self, source, cible, code="modifie", validee=True):
        valeurs = {}
        if validee:
            valeurs = {"valide_par": self.resp, "date_validation": timezone.now()}
        return RelationJuridique.objects.create(
            texte_source=source,
            texte_cible=cible,
            type_relation=TypeRelation.objects.get(code=code),
            cree_par=self.agent,
            **valeurs,
        )

    def fiche(self, texte):
        return self.client.get(f"/api/public/documents/{texte.document.public_id}/")

    def test_fiche_juridique_complete(self):
        texte = self.creer_texte_public("2026-041")
        reponse = self.fiche(texte)
        self.assertEqual(reponse.status_code, 200)
        juridique = reponse.data["texte_juridique"]
        self.assertEqual(juridique["numero"], "2026-041")
        self.assertEqual(juridique["annee"], 2026)
        self.assertEqual(juridique["type"]["code"], "arrete")
        self.assertEqual(juridique["statut"]["code"], "en_vigueur")
        self.assertEqual(juridique["source"] if "source" in juridique else reponse.data["source"],
                         "Journal officiel n° 3891")
        self.assertIn("date_derniere_verification", juridique)
        self.assertEqual(juridique["relations"], [])

    def test_texte_disparait_du_portail_si_statut_devient_non_publiable(self):
        texte = self.creer_texte_public("ZEBRATEST")
        titre_document = texte.document.titre

        # Avant le changement de statut, le texte est publi? et visible.
        url_recherche = "/api/public/recherche/"
        avant = self.client.get(url_recherche, {"q": "ZEBRATEST"})
        self.assertEqual(avant.status_code, 200)
        titres_avant = {r["titre"] for r in avant.data["results"]}
        self.assertIn(titre_document, titres_avant)
        self.assertEqual(self.fiche(texte).status_code, 200)

        # Le statut ? ? v?rifier ? interdit la publication publique.
        texte.statut = StatutJuridique.objects.get(code="a_verifier")
        texte.save(update_fields=["statut"])
        texte.refresh_from_db()
        self.assertFalse(texte.statut.autorise_publication)

        # La publication existe toujours, mais le texte ne doit plus ?tre visible.
        apres = self.client.get(url_recherche, {"q": "ZEBRATEST"})
        self.assertEqual(apres.status_code, 200)
        titres_apres = {r["titre"] for r in apres.data["results"]}
        self.assertNotIn(titre_document, titres_apres)
        self.assertEqual(self.fiche(texte).status_code, 404)
        url_fichier = f"/api/public/documents/{texte.document.public_id}/fichier/"
        self.assertEqual(self.client.get(url_fichier).status_code, 404)
    def test_relations_dans_les_deux_sens(self):
        a, b = self.creer_texte_public("A"), self.creer_texte_public("B")
        self.relier(a, b, "modifie")
        direct = TypeRelation.objects.get(code="modifie").libelle
        inverse = TypeRelation.objects.get(code="est_modifie_par").libelle

        relations_a = self.fiche(a).data["texte_juridique"]["relations"]
        self.assertEqual(len(relations_a), 1)
        self.assertEqual(relations_a[0]["relation"], direct)
        self.assertEqual(relations_a[0]["texte"]["public_id"], str(b.document.public_id))

        relations_b = self.fiche(b).data["texte_juridique"]["relations"]
        self.assertEqual(len(relations_b), 1)
        self.assertEqual(relations_b[0]["relation"], inverse)
        self.assertEqual(relations_b[0]["texte"]["public_id"], str(a.document.public_id))

    def test_relation_vers_un_texte_non_publie_ne_fuit_pas(self):
        a = self.creer_texte_public("A")
        projet = self.creer_texte_public("PROJET", publie=False)
        self.relier(a, projet, "modifie")  # A -> projet
        self.relier(projet, a, "complete")  # projet -> A
        reponse = self.fiche(a)
        self.assertEqual(reponse.data["texte_juridique"]["relations"], [])
        self.assertNotIn("PROJET", json.dumps(reponse.data, default=str))

    def test_relation_non_validee_n_apparait_pas(self):
        a, b = self.creer_texte_public("A"), self.creer_texte_public("B")
        self.relier(a, b, "modifie", validee=False)
        self.assertEqual(self.fiche(a).data["texte_juridique"]["relations"], [])
        self.assertEqual(self.fiche(b).data["texte_juridique"]["relations"], [])

    def test_historique_ne_montre_que_les_statuts_valides(self):
        texte = self.creer_texte_public("A")
        StatutHistorique.objects.create(
            texte=texte,
            statut=StatutJuridique.objects.get(code="en_vigueur"),
            date_effet_debut=date(2026, 1, 1),
            date_effet_fin=date(2026, 12, 31),
            propose_par=self.agent,
            valide_par=self.resp,
            date_validation=timezone.now(),
        )
        StatutHistorique.objects.create(
            texte=texte,
            statut=StatutJuridique.objects.get(code="a_verifier"),
            date_effet_debut=date(2027, 1, 1),
            propose_par=self.agent,
        )
        historique = self.fiche(texte).data["texte_juridique"]["historique_statuts"]
        self.assertEqual([h["statut"]["code"] for h in historique], ["en_vigueur"])

    def test_aucun_nom_d_agent_sur_le_portail(self):
        a, b = self.creer_texte_public("A"), self.creer_texte_public("B")
        self.relier(a, b, "modifie")
        brut = json.dumps(self.fiche(a).data, default=str).lower()
        self.assertNotIn("valideur_xyz", brut)
        self.assertNotIn('"agent"', brut)
