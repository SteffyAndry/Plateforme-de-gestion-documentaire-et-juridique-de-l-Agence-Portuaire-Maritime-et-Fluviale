# Matrice des droits de JDoc APMF

Document établi à partir du code (`backend/apps/accounts/policy.py`, `roles.py`) le 2026-10-20.
Toutes les décisions sont prises **côté serveur**, à partir de la base de données : connaître l'URL
d'un document ne donne jamais accès à ce document (CDC §14, §40).

## 1. Rôles

| Code | Rôle | Accès automatique au contenu |
|---|---|---|
| `ROLE_ADMIN_SYSTEME` | Administrateur système | Non (CDC §6.1) |
| `ROLE_ADMIN_APPLICATIF` | Administrateur applicatif | Non |
| `ROLE_AGENT_JURIDIQUE` | Agent juridique | Oui (rôle de contenu, rôle juridique) |
| `ROLE_RESPONSABLE_JURIDIQUE` | Responsable du Service juridique | Oui (rôle de contenu, rôle juridique) |
| `ROLE_AGENT_APMF` | Agent APMF | Oui (rôle de contenu) |

Un compte anonyme, désactivé ou expiré n'a aucun rôle. Seuls les trois rôles de contenu donnent accès
aux documents : les administrateurs n'y ont pas accès automatiquement.

## 2. Niveaux d'accès à un document

| Niveau | Valeur | Contenu |
|---|---|---|
| Aucun | 0 | Refus |
| Lecture | 1 | Consulter |
| Téléchargement | 2 | Consulter, télécharger |
| Écriture | 3 | + modifier |
| Gestion | 4 | + gérer les droits d'accès |

Le niveau retenu est le **maximum** des règles suivantes :

1. Document supprimé logiquement : niveau 0, quelles que soient les autres règles.
2. Utilisateur sans rôle de contenu : niveau 0.
3. Selon la confidentialité du document :
   - Public ou Interne (rang 1 ou 2) : niveau 2 pour un document non juridique ; pour un document
     juridique, niveau 2 **seulement s'il est publié**, sinon 0.
   - Confidentiel (rang 3) : niveau 2 si le document appartient au service de l'utilisateur ou à l'un de
     ses sous-services, sinon 0.
   - Restreint (rang 4 et plus) : niveau 0 par cette règle.
4. Droits explicites (table `DroitAcces`) non expirés, donnés à l'utilisateur ou à l'un de ses groupes,
   sur le document ou sur un dossier avec héritage : niveau du droit (lecture 1, téléchargement 2,
   écriture 3, gestion 4).
5. Propriétaire du document : au moins 3.
6. Agent ou responsable juridique sur un document juridique : au moins 3, quel que soit le niveau de
   confidentialité.

## 3. Actions et conditions

Toute action exige d'abord un niveau supérieur à 0.

| Action | Conditions (toutes requises) |
|---|---|
| Consulter | niveau ≥ 1 |
| Télécharger | niveau ≥ 2 |
| Modifier | document actif ; niveau ≥ 3 ; pour un document juridique : pas de workflow, ou workflow à l'état Brouillon, Préparation ou Retour pour correction |
| Valider | Responsable du Service juridique ; document juridique ; workflow à l'état Validation |
| Publier | Responsable du Service juridique ; document juridique actif ; workflow à l'état Validation ; version courante au statut Validée |
| Retirer ou suspendre la publication | Responsable du Service juridique ; document juridique ; publication à l'état Publié ou Suspendu |
| Gérer les droits d'accès | niveau 4, ou Responsable du Service juridique sur un document juridique |

Les listes de documents (`queryset_visible`) appliquent la même logique que le niveau d'accès : un
utilisateur ne voit dans une liste que les documents qu'il pourrait consulter.

## 4. Portail public (sans compte)

Un document apparaît sur le portail public si **toutes** les conditions suivantes sont réunies :

- une publication à l'état Publié existe pour ce document ;
- le document est actif (ni archivé ni supprimé logiquement) ;
- son niveau de confidentialité est Public (rang 1) ;
- s'il est juridique : le statut juridique du texte a le réglage « autorise la publication ».

## 5. Menu de l'interface interne, par rôle

Le menu ci-dessous est celui de l'interface (`EspaceInterne.tsx`). C'est un confort d'affichage : les
droits réels sont toujours appliqués par le serveur, point d'accès par point d'accès.

| Entrée du menu | Rôles qui la voient |
|---|---|
| Documents, Déposer un document | Agent APMF, Agent juridique, Responsable juridique |
| À traiter, Qualité du corpus | Agent juridique, Responsable juridique |
| Référentiels | Administrateur applicatif, Agent juridique, Responsable juridique |
| Journal d'audit | Administrateur système, Administrateur applicatif, Responsable juridique |
| Utilisateurs | Administrateur applicatif |
| Tableau de bord, Notifications, Mon compte | Tous les rôles internes |

## 6. Points à faire valider avec l'APMF et le Service juridique

1. **« Interne » = tout l'APMF.** Un document non juridique de niveau Interne est téléchargeable par
   tous les agents de tous les services. Est-ce bien l'intention ?
2. **Accès des rôles juridiques.** Un agent ou responsable juridique a au moins le niveau Écriture sur
   tout texte juridique, y compris de niveau Restreint. Cohérent avec la responsabilité du Service
   juridique sur le corpus (CDC §7), mais à confirmer.
3. **Statuts publiables.** Le réglage « autorise la publication » de chaque statut juridique décide
   quels textes peuvent apparaître sur le portail public : c'est une décision juridique, pas technique.
4. **Niveau Restreint.** Sans droit explicite, propriétaire ou rôle juridique sur un texte juridique,
   personne n'y accède. Vérifier que ce comportement convient.