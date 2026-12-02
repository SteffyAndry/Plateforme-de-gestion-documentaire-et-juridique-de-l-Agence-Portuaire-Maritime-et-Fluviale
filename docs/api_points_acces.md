# Points d'accès de l'API de JDoc APMF

Inventaire des routes (hors interface d'administration Django `admin/`), relevé le 2026-10-20.

**Statut du document :** inventaire des chemins uniquement. Les méthodes HTTP, les paramètres et les
formats de réponse ne sont pas encore décrits : la spécification OpenAPI complète (livrable du CDC §44)
reste à produire. Par défaut, toute route exige une session authentifiée (`IsAuthenticated`) ; les
routes `api/public/` sont accessibles sans compte. Les requêtes modifiant des données exigent le jeton
CSRF (`api/auth/csrf/`).

## Authentification et compte
- `api/auth/csrf/`, `api/auth/login/`, `api/auth/logout/`
- `api/auth/moi/`, `api/auth/compte/`
- `api/auth/mfa/activation/`, `api/auth/mfa/activation/confirmer/`, `api/auth/mfa/verifier/`, `api/auth/mfa/annuler/`
- `api/auth/mot-de-passe/changer/`, `api/auth/mot-de-passe/definir/`, `api/auth/mot-de-passe/verifier/`

## Administration des utilisateurs
- `api/admin/utilisateurs/`, `api/admin/utilisateurs/<id>/`
- `api/admin/utilisateurs/<id>/desactiver/`, `reactiver/`, `deverrouiller/`, `lien/`, `roles/`
- `api/admin/utilisateurs/options/`

## Documents (GED)
- `api/documents/`, `api/documents/<public_id>/`
- `api/documents/<public_id>/fichier/` (téléchargement de la version courante)
- `api/documents/<public_id>/versions/`, `api/documents/<public_id>/versions/<numero>/fichier/`
- `api/interne/options-depot/`

## Référentiel juridique
- `api/documents/<public_id>/juridique/` (fiche juridique)
- `api/documents/<public_id>/relations/`, `.../relations/<relation_id>/`, `.../relations/<relation_id>/valider/`
- `api/juridique/textes/`

## Workflow de validation
- `api/documents/<public_id>/workflow/`, `api/documents/<public_id>/workflow/<code>/`
- `api/workflow/a-traiter/`

## Recherche
- `api/recherche/` (interne), `api/public/recherche/` (public)

## Portail public (sans compte)
- `api/public/categories/`, `api/public/recents/`
- `api/public/documents/<public_id>/`, `api/public/documents/<public_id>/fichier/`

## Tableau de bord, qualité du corpus, notifications
- `api/interne/tableau-de-bord/`
- `api/qualite/`, `api/qualite/<code>/`
- `api/notifications/`, `.../<id>/lue/`, `.../compteur/`, `.../tout-lire/`

## Référentiels
- `api/interne/referentiels/`, `api/referentiels/`, `api/referentiels/<rubrique>/`
- `api/referentiels/<rubrique>/<id>/`, `.../desactiver/`, `.../reactiver/`

## Journal d'audit
- `api/audit/`, `api/audit/<rang>/`, `api/audit/export/`, `api/audit/options/`, `api/audit/verifier/`