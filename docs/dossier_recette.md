# Dossier de recette du MVP de JDoc APMF (CDC §43)

Établi le 2026-10-20. Chaque critère est relié à sa preuve. Les preuves chiffrées sont dans
`docs/recette/`. La colonne « À valider » liste ce qu'un test automatique ne peut pas établir :
le jugement du Service juridique, le vrai corpus, le serveur de production.

Légende : **Prouvé** = preuve technique disponible ; **Partiel** = preuve incomplète ; **À valider** =
dépend d'une personne ou du serveur final.

## 0. Suite de tests automatisés

445 tests automatisés, tous réussis le 2026-10-20 (285 s), répartis sur les applications `accounts`,
`audit`, `ged`, `indexation`, `juridique`, `notifications`, `publication`, `qualite`, `recherche`,
`referentiels`, `tableau` et `workflow`. Ils couvrent les droits d'accès, l'authentification à deux
facteurs, le dépôt et l'intégrité des fichiers, le workflow, la publication, la recherche et le portail
public, l'audit, ainsi qu'une suite de tests d'attaque (commit `7e82cbc`).

Commande, depuis le dossier `backend` : `.\manage-owner.ps1 test --noinput`

## 1. Les 14 critères du CDC §43

| # | Critère | État | Preuve technique | À valider |
|---|---|---|---|---|
| 1 | Le corpus juridique peut être importé | Partiel | Dépôt unitaire (interface et API) : `apps/ged/tests_depot.py`, `tests_api_fichiers.py` ; 200 PDF déposés à 44 doc/s, 0 échec (`import_indexation_telechargement_20261020.txt`) | Aucun outil d'import **par lot** n'a été identifié (commandes de gestion : `charger_demo`, `traiter_fichiers`, `traiter_ocr`). Décider avec le Service juridique du volume du premier corpus |
| 2 | Les métadonnées peuvent être renseignées | Prouvé | Fiche juridique (`api/documents/<id>/juridique/`), `apps/juridique/tests.py` | Champs minimaux du CDC §9.1 à confirmer |
| 3 | Le Service juridique peut valider les documents | Prouvé | Workflow : `apps/workflow/tests_circuit.py`, `tests_api.py` ; `apps/publication/tests.py` | Validation réelle par une personne du Service juridique, avec traçabilité du validateur |
| 4 | Les relations juridiques peuvent être créées | Prouvé | `apps/juridique/tests_relations_api.py`, `apps/recherche/tests_relations.py` | Exemple réel du CDC §10 (Décret A modifie Décret B...) |
| 5 | Les documents peuvent être recherchés | Prouvé | `apps/recherche/tests*.py` ; recherche simple et avancée mesurées à 20 017 documents (`charge_apres_correctif_20261020.txt`) | Pertinence du classement sur le vrai corpus |
| 6 | L'OCR fonctionne | Prouvé (limité) | 4 PDF numérisés fabriqués : 4/4 textes reconnus, retrouvés par la recherche, 1,4 s par page (`ocr_bout_en_bout_20261020.txt`) | Essai sur de **vrais scans** (pages penchées, tampons, faible résolution) |
| 7 | Les documents publics sont consultables sans compte | Prouvé | `apps/recherche/tests_public.py` ; mesures du portail public | Essai manuel dans un navigateur sans compte |
| 8 | Les documents internes sont protégés | Prouvé | `apps/accounts/tests_policy.py`, suite de tests d'attaque (commit `7e82cbc`) ; matrice : `docs/matrice_des_droits.md` | Validation de la matrice par l'APMF (points du §6 de la matrice) |
| 9 | Les versions sont conservées | Prouvé | Tests GED ; 24 822 versions restaurées à l'identique (`restauration_volume_20261020.txt`) | Politique de suppression à valider (CDC §49) |
| 10 | Les actions importantes sont auditées | Prouvé | `apps/audit/tests.py`, `tests_api.py` ; chaîne d'intégrité : 0 problème sur 7 891 événements après restauration | Liste des événements à confirmer avec l'APMF |
| 11 | Les sauvegardes fonctionnent | Partiel | `outils/tester_restauration.ps1` : dump de 18,24 Mo en 3,8 s, copie des fichiers, copie des réglages | Planification **automatique** et copie indépendante du serveur de production (CDC §26) à mettre en place |
| 12 | Une restauration complète a été testée | Prouvé (même serveur) | 0 écart sur 20 225 documents, 208 fichiers, audit, déclencheurs, droits ; restauration en 6,0 s, reconstruction des index en 2,7 s (`restauration_volume_20261020.txt`) | À refaire sur une **machine propre** au déploiement, avec recréation des rôles (le fichier `roles.sql` est écrit sans mots de passe) |
| 13 | Aucun accès public non autorisé n'est possible | Prouvé | `tests_public.py`, suite de tests d'attaque (commit `7e82cbc`) | Essai manuel : documents non publiés, retirés, de niveau interne |
| 14 | Les performances minimales sont respectées | Prouvé (avec réserves) | 42 mesures sur 42 dans l'objectif du CDC §34, 0 erreur, à 1, 10 et 30 utilisateurs simultanés, base de 20 017 documents (`charge_apres_correctif_20261020.txt`) | Voir les réserves ci-dessous |

## 2. Réserves sur les performances

- Les mesures ont été faites sur **une seule machine** (client, serveur et base ensemble), avec des utilisateurs
  qui enchaînent les requêtes sans pause : c'est plus sévère qu'un usage réel.
- La **limitation de débit** (120 requêtes par minute pour un anonyme, 600 pour un utilisateur, 10 pour la
  connexion) était **désactivée** pendant les mesures (`config/settings_charge.py`).
- La marge est faible sur la recherche publique, page 5, à 30 utilisateurs : 2,89 s pour un objectif de 3 s.
- Un défaut a été trouvé et corrigé pendant les mesures : le classement par pertinence sur le contenu
  coûtait plus de 3 s pour un terme fréquent. Il est désormais plafonné
  (`JDOC_RECHERCHE_PLAFOND_PERTINENCE`, 300 par défaut) ; le nombre de résultats et la pagination sont
  inchangés. Voir `apps/recherche/tests_plafond.py`.
- Non mesuré : 100 utilisateurs simultanés ou plus, 100 000 documents (CDC §4.3).
- Import : 44 doc/s et indexation : 61 tâches/s concernent de petits PDF à texte natif ; l'OCR (1,4 s par
  page sur pages nettes) domine pour les documents numérisés.
- Téléchargement : 10 Mo en 0,06 s et 50 Mo en 0,28 s, intégrité SHA-256 vérifiée, mesuré dans le processus
  Django, donc sans réseau.

## 3. Exigences du CDC hors des 14 critères

| Exigence | État |
|---|---|
| Antivirus à l'import (CDC §24, §41) | Implémenté et testé avec un analyseur factice (3/3, `antivirus_integration_20261020.txt`) ; **non activé** : ClamAV est à installer et à configurer sur le serveur (`JDOC_ANTIVIRUS_COMMANDE`), puis à éprouver avec le fichier de test EICAR |
| Authentification renforcée des administrateurs (CDC §22) | Fonction d'authentification à deux facteurs présente (`apps/accounts/tests_mfa.py`) ; l'obligation est désactivée par défaut (`JDOC_MFA_OBLIGATOIRE`), à activer en production |
| Verrouillage, mots de passe, sessions (CDC §22) | Réglages : 5 échecs puis 15 minutes de verrouillage ; 12 caractères minimum ; session de 30 minutes d'inactivité |
| TLS (CDC §41) | Prévu derrière Nginx (`DJANGO_HTTPS=true`, HSTS de 30 jours) : à déployer |
| Accessibilité du portail public (CDC §33) | **Non vérifiée** : à contrôler (clavier, contrastes, textes alternatifs) |
| Supervision, disponibilité (CDC §27, §28) | À définir avec le service informatique de l'APMF |
| Notifications par e-mail (CDC §29) | Désactivées par défaut ; SMTP à configurer |

## 4. Décisions à prendre avec l'APMF

1. Plateforme du serveur final (Windows ou Linux) : les scripts validés sont en PowerShell.
2. Volume du premier corpus juridique et besoin d'un outil d'import par lot.
3. Points de gouvernance de la matrice des droits (§6 de `docs/matrice_des_droits.md`).
4. Statuts juridiques qui autorisent la publication (décision du Service juridique).
5. Règles de conservation et de suppression (CDC §49).
6. Choix de l'antivirus et mode de mise à jour de ses signatures (accès Internet du serveur ?).

## 5. Déroulé de la séance de recette avec le Service juridique

1. Importer un échantillon réel de textes (lois, décrets, arrêtés) par l'interface.
2. Renseigner les fiches juridiques et créer au moins un exemple de relations (CDC §10).
3. Faire valider et publier par le Responsable du Service juridique ; vérifier sa trace dans l'audit.
4. Vérifier sur le portail public, **sans compte** : le texte publié apparaît, un texte non publié n'apparaît pas.
5. Retirer une publication et vérifier qu'elle disparaît du portail public.
6. Importer 2 ou 3 vrais scans et vérifier le résultat de l'OCR et la recherche dans leur contenu.
7. Vérifier qu'un agent d'un autre service ne voit pas un document confidentiel.
8. Consulter le journal d'audit des opérations ci-dessus.
9. Faire signer le procès-verbal de recette.
