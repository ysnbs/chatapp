# 💬 Real-Time Chat Backend

Backend de messagerie temps réel développé avec :

* **FastAPI** — API REST et WebSockets
* **PostgreSQL** — stockage persistant des données
* **Redis Pub/Sub** — communication temps réel entre plusieurs instances FastAPI
* **Docker / Docker Compose** — déploiement des différents services

L'architecture permet de déployer **FastAPI, PostgreSQL et Redis sur des machines différentes**.

---

# 📁 Structure du projet

```text
project/
│
├── api/
│   ├── Dockerfile
│   ├── docker-compose.yml       ← FastAPI
│   ├── .env                     ← Configuration de l'API
│   └── app/
│
├── postgres/
│   └── docker-compose.yml       ← PostgreSQL
│
└── redis/
    └── docker-compose.yml       ← Redis
```

Les trois services sont indépendants.

```text
┌──────────────────────┐
│      API Server      │
│                      │
│      FastAPI         │
│       :8000          │
└─────────┬────────────┘
          │
          ├───────────────► PostgreSQL :5432
          │
          └───────────────► Redis :6379
```

---

# 🏗️ Architecture multi-machines

PostgreSQL et Redis peuvent être déployés de deux manières.

## Option 1 — PostgreSQL et Redis sur la même machine

```text
                 Infrastructure Server
                   192.168.1.50
                         │
                ┌────────┴────────┐
                │                 │
         PostgreSQL             Redis
           :5432                :6379
                ▲                 ▲
                │                 │
                └────────┬────────┘
                         │
                    API Server
```

Dans ce cas :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.50:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

---

## Option 2 — PostgreSQL et Redis sur deux machines différentes

```text
┌──────────────────────┐
│ PostgreSQL Server    │
│ 192.168.1.50:5432    │
└──────────▲───────────┘
           │
           │
      ┌────┴─────┐
      │ API      │
      │ Server   │
      └────┬─────┘
           │
           │
┌──────────▼───────────┐
│ Redis Server         │
│ 192.168.1.60:6379    │
└──────────────────────┘
```

Dans ce cas :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.60:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

> `192.168.1.50` et `192.168.1.60` sont uniquement des exemples. Ils doivent être remplacés par les adresses IP réelles des serveurs.

---

# 🐘 1. Démarrer PostgreSQL

Se placer dans le dossier :

```bash
cd postgres
```

Le `docker-compose.yml` :

```yaml
services:
  db:
    image: postgres:16-alpine
    container_name: chat-postgres
    restart: unless-stopped

    environment:
      POSTGRES_USER: chat
      POSTGRES_PASSWORD: chat
      POSTGRES_DB: chat

    ports:
      - "5432:5432"

    volumes:
      - pgdata:/var/lib/postgresql/data

    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U chat -d chat"]
      interval: 3s
      timeout: 3s
      retries: 10

volumes:
  pgdata:
```

Démarrer PostgreSQL :

```bash
docker compose up -d
```

Vérifier :

```bash
docker compose ps
```

Voir les logs :

```bash
docker compose logs -f
```

PostgreSQL écoute sur :

```text
5432
```

---

# 🔴 2. Démarrer Redis

Se placer dans :

```bash
cd redis
```

Le `docker-compose.yml` :

```yaml
services:
  redis:
    image: redis:7-alpine
    container_name: chat-redis
    restart: unless-stopped

    ports:
      - "6379:6379"

    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 3s
      timeout: 3s
      retries: 10
```

Démarrer Redis :

```bash
docker compose up -d
```

Vérifier :

```bash
docker compose ps
```

Tester Redis :

```bash
docker exec chat-redis redis-cli ping
```

Résultat attendu :

```text
PONG
```

Redis écoute sur :

```text
6379
```

---

# ⚙️ 3. Créer le fichier `.env`

Le fichier `.env` se trouve dans :

```text
api/
├── Dockerfile
├── docker-compose.yml
├── .env
└── app/
```

Il faut **créer le fichier manuellement** (ou copier `api/.env.example`).

`SECRET_KEY` est **obligatoire** : elle signe les tokens JWT. Si elle n'est pas
définie, `docker compose` refuse de démarrer. Générer une valeur :

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

## Linux

Depuis le dossier `api` :

```bash
cd api
touch .env
```

Puis :

```bash
nano .env
```

## Windows PowerShell

```powershell
cd api
New-Item .env -ItemType File
```

Puis :

```powershell
notepad .env
```

---

# 📝 4. Configurer `.env`

## PostgreSQL et Redis sur la même machine

Si les deux services sont sur :

```text
192.168.1.50
```

mettre dans `api/.env` :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.50:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

---

## PostgreSQL et Redis sur deux machines différentes

Par exemple :

```text
PostgreSQL → 192.168.1.50
Redis      → 192.168.1.60
```

mettre :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.60:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

---

# 🐳 5. Docker Compose de l'API

Dans :

```text
api/docker-compose.yml
```

```yaml
services:
  api:
    build: .
    container_name: chat-api

    ports:
      - "8000:8000"

    environment:
      DATABASE_URL: ${DATABASE_URL:?set DATABASE_URL in api/.env}
      REDIS_URL: ${REDIS_URL:?set REDIS_URL in api/.env}
      SECRET_KEY: ${SECRET_KEY:?set SECRET_KEY in api/.env}

    volumes:
      - ./app:/code/app

    command: >
      uvicorn app.main:app
      --host 0.0.0.0
      --port 8000
      --reload

    restart: unless-stopped
```

Le fichier `.env` est automatiquement utilisé par Docker Compose.

Par exemple :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.60:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

est transmis au container comme variables d'environnement.

---

# 🚀 6. Démarrer l'API

Se placer dans `api/` :

```bash
cd api
```

Construire et démarrer :

```bash
docker compose up -d --build
```

Vérifier :

```bash
docker compose ps
```

Voir les logs :

```bash
docker compose logs -f api
```

L'API écoute sur :

```text
http://<API_SERVER_IP>:8000
```

---

# 🔄 7. Comment fonctionne l'application ?

Lorsqu'un utilisateur se connecte :

```text
Client
   │
   │ HTTP / WebSocket
   ▼
FastAPI
   │
   ├──────────────► PostgreSQL
   │                 │
   │                 └── Users
   │                     Conversations
   │                     Messages
   │
   └──────────────► Redis
                     │
                     └── Pub/Sub
```

---

# 💬 8. Envoi d'un message

Supposons que :

```text
Client A → API Server A
Client B → API Server B
```

Client A envoie un message :

```text
Client A
   │
   ▼
API Server A
   │
   ├──► PostgreSQL
   │       sauvegarde
   │
   └──► Redis
          publish
             │
             ▼
        API Server B
             │
             ▼
          Client B
```

### PostgreSQL

Le message est enregistré dans PostgreSQL afin d'être conservé.

### Redis

Redis transmet le message aux autres instances FastAPI qui doivent le recevoir.

---

# 📡 9. Redis Pub/Sub

Chaque API Server peut être connecté au même Redis.

Exemple :

```text
API Server A ─────┐
                  │
API Server B ─────┼────► Redis
                  │
API Server C ─────┘
```

Lorsqu'un serveur publie :

```text
API A
 │
 │ publish
 ▼
Redis
 │
 ├──► API B
 │
 └──► API C
```

Cela permet à plusieurs instances FastAPI de communiquer.

---

# ⚠️ Redis Pub/Sub n'est pas un stockage

Redis Pub/Sub ne conserve pas les messages pour une réception ultérieure.

Si :

```text
API A → Redis
```

publie alors qu'aucun serveur n'est abonné :

```text
Redis
  │
  └── message perdu
```

C'est pourquoi PostgreSQL reste le stockage permanent.

```text
PostgreSQL → persistance
Redis      → temps réel
```

---

# 🌐 10. Plusieurs API Servers

Le même projet peut être lancé sur plusieurs machines.

```text
                    PostgreSQL
                        ▲
                        │
          ┌─────────────┼─────────────┐
          │             │             │
     API Server A   API Server B   API Server C
          │             │             │
          └─────────────┼─────────────┘
                        │
                       Redis
```

Chaque API Server possède :

```text
api/
├── Dockerfile
├── docker-compose.yml
├── .env
└── app/
```

Le `.env` peut contenir les **mêmes adresses PostgreSQL et Redis** sur tous les API Servers.

Exemple :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@192.168.1.50:5432/chat
REDIS_URL=redis://192.168.1.60:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

---

# 🧪 11. Tester la connexion à PostgreSQL

Depuis un API Server :

```bash
nc -zv <POSTGRES_SERVER_IP> 5432
```

Exemple :

```bash
nc -zv 192.168.1.50 5432
```

---

# 🧪 12. Tester la connexion à Redis

```bash
nc -zv <REDIS_SERVER_IP> 6379
```

Exemple :

```bash
nc -zv 192.168.1.60 6379
```

---

# 🧪 12 bis. Tests end-to-end

Une fois la stack démarrée :

```bash
pip install pytest httpx websockets
API_URL=http://localhost:8000 pytest api/tests -v
```

> ⚠️ Si un PostgreSQL est déjà installé sur la machine hôte (service Windows/Linux
> sur le port 5432), `host.docker.internal:5432` ou `localhost:5432` pointent vers
> **ce serveur-là** et non vers le conteneur `chat-postgres`. Arrêter le service local
> ou changer le port publié (`"5433:5432"`).

---

# 🔐 13. Sécurité

Le fichier `.env` contient potentiellement des informations sensibles.

Ajouter dans `.gitignore` :

```gitignore
.env
```

Ne jamais commit le `.env` :

```bash
git add .
git commit -m "..."
```

Le fichier `.env` doit rester uniquement sur les serveurs où l'application est déployée.

En production, PostgreSQL et Redis devraient être accessibles uniquement par les API Servers autorisés.

---

# 📋 14. Ordre de démarrage

Pour démarrer toute l'application :

### 1. PostgreSQL

```bash
cd postgres
docker compose up -d
```

### 2. Redis

```bash
cd redis
docker compose up -d
```

### 3. Créer `.env`

```bash
cd api
touch .env
```

Configurer :

```env
DATABASE_URL=postgresql+asyncpg://chat:chat@{{POSTGRES_SERVER_IP}}:5432/chat
REDIS_URL=redis://{{REDIS_SERVER_IP}}:6379/0
SECRET_KEY=<une_longue_chaine_aleatoire>
```

### 4. Démarrer FastAPI

```bash
docker compose up -d --build
```

---

# 🧩 15. Résumé de l'architecture

```text
project/
│
├── api/
│   ├── Dockerfile
│   ├── docker-compose.yml
│   ├── .env
│   └── app/
│
├── postgres/
│   └── docker-compose.yml
│
└── redis/
    └── docker-compose.yml
```

### Services

| Service    |   Port | Rôle                |
| ---------- | -----: | ------------------- |
| FastAPI    | `8000` | API + WebSockets    |
| PostgreSQL | `5432` | Stockage persistant |
| Redis      | `6379` | Pub/Sub temps réel  |

### Architecture réseau

```text
                 ┌──────────────────┐
                 │   FastAPI API    │
                 │      :8000       │
                 └───────┬──────────┘
                         │
                ┌────────┴────────┐
                │                 │
                ▼                 ▼
        ┌──────────────┐   ┌──────────────┐
        │  PostgreSQL  │   │    Redis     │
        │    :5432     │   │    :6379     │
        └──────────────┘   └──────────────┘
           Persistent          Real-time
            storage             Pub/Sub
```

PostgreSQL et Redis peuvent être sur **la même machine ou sur deux machines différentes**. Le seul élément à modifier côté API est le `.env`, en indiquant l'adresse du serveur PostgreSQL et l'adresse du serveur Redis.
