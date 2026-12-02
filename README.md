# JDoc APMF

**Plateforme de gestion documentaire et juridique de l'Agence Portuaire Maritime et Fluviale (APMF), Madagascar.**

JDoc APMF centralise la gestion des documents, leur circuit de validation et de publication, leur conservation, leur recherche et leur suivi.

## Architecture technique

Le projet est organisé autour des composants suivants :

| Composant | Technologie |
|---|---|
| Backend | Python 3.12, Django 5.2, Django REST Framework |
| Base de données | PostgreSQL 17 |
| Frontend | React 19, TypeScript, Vite |
| Serveur web | Nginx |
| OCR | Tesseract (fra, eng, osd) |
| Conteneurisation | Docker et Docker Compose |

Les services Docker comprennent :

- `db` : serveur PostgreSQL.
- `storage-init` : initialisation du volume de stockage GED.
- `migrate` : application des migrations Django.
- `backend` : API Django exécutée par Gunicorn.
- `indexation` : traitement automatique des tâches d'indexation.
- `ocr` : traitement automatique des tâches OCR.
- `frontend` : application React servie par Nginx.

## Déploiement avec Docker

Docker Compose est la méthode recommandée pour lancer l'application. Python, PostgreSQL et Node.js ne doivent pas être installés séparément sur le poste pour ce mode de déploiement.

### Prérequis

- Git.
- Docker Desktop sur Windows, avec le moteur Docker démarré.
- Docker Compose v2 (`docker compose`).

Vérifier les installations :

```powershell
git --version
docker --version
docker compose version
```

### 1. Récupérer le projet

```powershell
git clone https://github.com/SteffyAndry/Plateforme-de-gestion-documentaire-et-juridique-de-l-Agence-Portuaire-Maritime-et-Fluviale.git jdoc-apmf
cd jdoc-apmf
```

Remplacer `URL_DU_DEPOT_GITHUB` par l'adresse HTTPS réelle du dépôt.

### 2. Préparer l'environnement

Créer le dossier local de stockage GED, puis copier le modèle de configuration :

```powershell
New-Item -ItemType Directory -Force .\stockage | Out-Null
Copy-Item .env.docker.example .env.docker
notepad .env.docker
```

Le fichier `.env.docker` est local et ne doit jamais être publié sur GitHub.

Remplacer les valeurs `A_REMPLACER_...` par des valeurs secrètes longues et uniques pour cet environnement.

Pour générer une valeur aléatoire avec Python :

```powershell
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Générer des valeurs différentes pour :

- `POSTGRES_PASSWORD`
- `DB_OWNER_PASSWORD`
- `DB_PASSWORD`
- `DJANGO_SECRET_KEY`

Ne pas réutiliser un mot de passe entre les rôles PostgreSQL. Conserver les valeurs secrètes dans un emplacement sûr.

Pour un accès depuis un autre nom de domaine, adapter également `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` et `JDOC_SITE_URL`. La configuration HTTP fournie dans le modèle est destinée à un lancement local, pas à une exposition directe sur Internet.

### 3. Vérifier la configuration Docker

Depuis la racine du projet :

```powershell
docker compose --env-file .env.docker -f compose.yaml config --quiet
```

La commande doit se terminer sans erreur.

### 4. Construire et démarrer l'application

```powershell
docker compose --env-file .env.docker -f compose.yaml up -d --build
```

Docker Compose construit les images, initialise PostgreSQL, prépare le stockage, applique les migrations et démarre les services applicatifs.

Vérifier leur état :

```powershell
docker compose --env-file .env.docker -f compose.yaml ps -a
```

### 5. Accéder à JDoc APMF

Ouvrir dans le navigateur :

http://localhost:8080

Le frontend est exposé sur le port 8080. PostgreSQL et le backend restent accessibles aux autres services sur le réseau Docker interne.

Les workers d'indexation et d'OCR démarrent automatiquement avec la pile Docker.

### 6. Consulter les journaux

Backend :

```powershell
docker compose --env-file .env.docker -f compose.yaml logs -f backend
```

Indexation et OCR :

```powershell
docker compose --env-file .env.docker -f compose.yaml logs -f indexation ocr
```

PostgreSQL :

```powershell
docker compose --env-file .env.docker -f compose.yaml logs -f db
```

Contrôler Django dans le backend :

```powershell
docker compose --env-file .env.docker -f compose.yaml exec backend python manage.py check --database default
```

### 7. Arrêter l'application

```powershell
docker compose --env-file .env.docker -f compose.yaml down
```

Cette commande arrête et supprime les conteneurs, mais conserve les volumes nommés et donc les données persistantes.

**Attention :** ne pas utiliser `docker compose down -v` pour un arrêt ordinaire. L'option `-v` supprime également les volumes, notamment la base PostgreSQL et le stockage GED.

## Stockage et données

Les données persistantes sont placées dans les volumes Docker :

| Volume | Contenu |
|---|---|
| `jdoc_pgdata` | Base PostgreSQL |
| `jdoc_stockage` | Fichiers GED |
| `jdoc_logs` | Journaux de l'application |

Le dossier local `stockage/` sert de source lors de la première initialisation du volume GED, lorsque celui-ci est vide. Sur une installation neuve, il peut rester vide.

Les documents métier, les fichiers privés, les bases de données et les sauvegardes ne sont pas inclus dans le dépôt GitHub.

Une nouvelle installation démarre avec une base de données neuve. Pour transférer une instance existante, les sauvegardes PostgreSQL et les fichiers GED doivent être transférés séparément par un moyen sécurisé, sans les publier dans Git.

## Structure du projet

```text
jdoc-apmf/
├── backend/
│   ├── apps/
│   ├── config/
│   ├── Dockerfile
│   ├── requirements.txt
│   └── requirements.lock.txt
├── database/
│   ├── docker-init/
│   ├── Dockerfile
│   ├── docker-post-restore.sql
│   └── scripts SQL
├── frontend/
│   ├── src/
│   ├── nginx/
│   ├── Dockerfile
│   └── package.json
├── stockage/              # Fichiers locaux, non versionnés
├── compose.yaml
├── .env.docker.example
└── README.md
```

## Développement et tests

Le backend contient les tests Django et les scripts de validation du projet. Les dépendances Python sont décrites dans `requirements.txt` et verrouillées dans `requirements.lock.txt`.

Le frontend dispose des scripts npm :

```powershell
cd frontend
npm ci
npm run typecheck
npm run build
```

Pour une vérification Django dans l'environnement Docker :

```powershell
docker compose --env-file .env.docker -f compose.yaml exec backend python manage.py check --database default
```

## Sécurité

- Ne jamais publier `.env`, `.env.docker` ou un fichier contenant des mots de passe.
- Ne jamais publier les sauvegardes PostgreSQL ou les fichiers GED privés.
- Utiliser des secrets distincts pour chaque environnement.
- Conserver les volumes Docker et effectuer des sauvegardes régulières.
- En déploiement distant, configurer un domaine, HTTPS, les hôtes autorisés et les origines CSRF avant toute exposition publique.