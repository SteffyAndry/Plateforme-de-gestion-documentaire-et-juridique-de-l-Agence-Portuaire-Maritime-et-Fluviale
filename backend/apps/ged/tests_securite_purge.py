from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import UUID

from django.core.exceptions import ImproperlyConfigured
from django.test import SimpleTestCase, override_settings

from apps.ged import securite_purge


class SecuritePurgeTests(SimpleTestCase):

    def setUp(self):
        self.repertoire = TemporaryDirectory()
        self.addCleanup(self.repertoire.cleanup)

        self.chemin_cle = Path(self.repertoire.name) / "cle_test.key"
        self.chemin_cle.write_text("ab" * 32, encoding="ascii")

        self.configuration = override_settings(
            JDOC_PURGE_HMAC_KEY_FILE=str(self.chemin_cle)
        )
        self.configuration.enable()
        self.addCleanup(self.configuration.disable)

        self.parametres = {
            "transaction_id": 123456,
            "document_id": 42,
            "document_public_id": UUID(
                "12345678-1234-5678-1234-567812345678"
            ),
            "acteur_id": 19,
            "nonce": UUID(
                "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
            ),
        }

    def test_charge_une_cle_de_32_octets(self):
        cle = securite_purge.charger_cle()
        self.assertEqual(len(cle), 32)

    def test_message_canonique(self):
        message = securite_purge.construire_message(**self.parametres)

        attendu = (
            "JDOC-PURGE-DOCUMENT-V1|123456|42|"
            "12345678-1234-5678-1234-567812345678|19|"
            "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
        ).encode("ascii")

        self.assertEqual(message, attendu)

    def test_signature_valide(self):
        signature = securite_purge.signer_autorisation(**self.parametres)

        self.assertEqual(len(signature), 64)
        self.assertTrue(
            securite_purge.verifier_signature(
                signature,
                **self.parametres,
            )
        )

    def test_signature_refuse_un_autre_document(self):
        signature = securite_purge.signer_autorisation(**self.parametres)

        modifies = dict(self.parametres)
        modifies["document_id"] = 43

        self.assertFalse(
            securite_purge.verifier_signature(signature, **modifies)
        )

    def test_signature_refuse_un_autre_acteur(self):
        signature = securite_purge.signer_autorisation(**self.parametres)

        modifies = dict(self.parametres)
        modifies["acteur_id"] = 20

        self.assertFalse(
            securite_purge.verifier_signature(signature, **modifies)
        )

    def test_signature_refuse_une_autre_transaction(self):
        signature = securite_purge.signer_autorisation(**self.parametres)

        modifies = dict(self.parametres)
        modifies["transaction_id"] += 1

        self.assertFalse(
            securite_purge.verifier_signature(signature, **modifies)
        )

    def test_signature_refuse_un_autre_nonce(self):
        signature = securite_purge.signer_autorisation(**self.parametres)

        modifies = dict(self.parametres)
        modifies["nonce"] = UUID(
            "bbbbbbbb-cccc-4ddd-8eee-ffffffffffff"
        )

        self.assertFalse(
            securite_purge.verifier_signature(signature, **modifies)
        )

    def test_signature_mal_formee_refusee(self):
        self.assertFalse(
            securite_purge.verifier_signature(
                "signature-invalide",
                **self.parametres,
            )
        )

    def test_cle_invalide_refusee(self):
        self.chemin_cle.write_text("cle-invalide", encoding="ascii")

        with self.assertRaises(ImproperlyConfigured):
            securite_purge.charger_cle()

    def test_fichier_cle_absent_refuse(self):
        absent = Path(self.repertoire.name) / "inexistant.key"

        with override_settings(JDOC_PURGE_HMAC_KEY_FILE=str(absent)):
            with self.assertRaises(ImproperlyConfigured):
                securite_purge.charger_cle()

    def test_uuid_invalide_refuse(self):
        modifies = dict(self.parametres)
        modifies["nonce"] = "pas-un-uuid"

        with self.assertRaises(ValueError):
            securite_purge.construire_message(**modifies)