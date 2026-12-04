# CGM Service

Capteur de glycemie continu (Continuous Glucose Monitor) pour la boucle fermée de gestion d'insuline.

## Description

Le CGM Service lit la glycemie depuis le Patient Simulator toutes les 5 minutes et expose un endpoint REST pour permettre aux autres services de consulter la derniere valeur.

Depuis le module 5, chaque mesure lue est aussi publiee sur le sujet Pub/Sub `glucose-readings`, avec le patient et l'horodatage de la mesure. Le CGM Service ne connait pas les abonnes du sujet. `GET /glucose` ne publie rien.

Sur Cloud Run, Cloud Scheduler appelle `POST /poll` toutes les 5 minutes (job `cgm-poll`, compte de service `cgm-scheduler`, jeton OIDC), et la boucle de polling est desactivee par `CGM_POLLING_ENABLED=false`. En local, la boucle de polling lit le patient toutes les 5 minutes. Les deux font la meme lecture, `read_and_publish`.

## Endpoints

| Endpoint | Methode | Description |
|----------|---------|-------------|
| `/glucose` | GET | Retourne la derniere lecture de glycemie |
| `/poll` | POST | Fait une lecture : lit le patient, ecrit le cache, publie la mesure (appele par Cloud Scheduler) |
| `/health` | GET | Vérifie la santé du service |
| `/docs` | GET | Documentation Swagger |

## Configuration

Le service utilise Dynaconf pour la configuration. Les paramètres peuvent être surchargés via variables d'environnement préfixées par `CGM_`.

| Variable | Description | Defaut |
|----------|-------------|--------|
| `CGM_PATIENT_URL` | URL du Patient Simulator | settings.toml |
| `CGM_POLLING_INTERVAL` | Intervalle de polling (secondes) | 300 |
| `CGM_POLLING_ENABLED` | Boucle de polling au demarrage (false sur Cloud Run) | true |
| `CGM_RATE_LIMIT` | Limite de requêtes | 20/minute |
| `CGM_FIRESTORE_DATABASE` | Nom de la base Firestore | patient-simulator-db |
| `CGM_CGM_CACHE_COLLECTION` | Collection Firestore pour le cache | cgm_cache |
| `CGM_CGM_CACHE_DOCUMENT_ID` | ID du document cache | latest |
| `CGM_PROJECT_ID` | Projet Google Cloud du sujet `glucose-readings` | settings.toml |
| `CGM_GLUCOSE_READINGS_TOPIC` | Sujet des mesures | glucose-readings |
| `CGM_PATIENT_ID` | Patient lu et publie | demo-patient |

## Développement

### Installation

    git clone https://github.com/VOTRE_USERNAME/cgm-service.git
    cd cgm-service
    uv sync

### Lancer le service

    uv run uvicorn main:app --reload

### Tests

    # Tests unitaires et integration, publication Pub/Sub et POST /poll comprises
    uv run pytest tests/test_unit.py tests/test_integration.py tests/test_pubsub.py -v

    # Tests E2E (service déployé)
    CGM_SERVICE_URL=$(gcloud run services describe cgm-service --region=europe-west1 --format='value(status.url)') uv run pytest tests/test_e2e.py -v

## Déploiement

    gcloud run deploy cgm-service \
      --source . \
      --region europe-west1 \
      --allow-unauthenticated \
      --set-env-vars="CGM_PATIENT_URL=$(gcloud run services describe patient-simulator --region=europe-west1 --format='value(status.url)'),CGM_PROJECT_ID=$(gcloud config get-value project),CGM_POLLING_ENABLED=false"

    # Compte de service du planificateur, autorisé à appeler cgm-service seulement (module 5)
    gcloud iam service-accounts create cgm-scheduler \
      --display-name="Cloud Scheduler - appel du CGM Service"
    gcloud run services add-iam-policy-binding cgm-service \
      --region=europe-west1 \
      --member="serviceAccount:cgm-scheduler@$(gcloud config get-value project).iam.gserviceaccount.com" \
      --role=roles/run.invoker

    # Job Cloud Scheduler : POST /poll toutes les 5 minutes, avec un jeton OIDC
    gcloud scheduler jobs create http cgm-poll \
      --location=europe-west1 \
      --schedule="*/5 * * * *" \
      --uri="$(gcloud run services describe cgm-service --region=europe-west1 --format='value(status.url)')/poll" \
      --http-method=POST \
      --oidc-service-account-email=cgm-scheduler@$(gcloud config get-value project).iam.gserviceaccount.com \
      --oidc-token-audience="$(gcloud run services describe cgm-service --region=europe-west1 --format='value(status.url)')"

    # Fin de séance, puis reprise
    gcloud scheduler jobs pause cgm-poll --location=europe-west1
    gcloud scheduler jobs resume cgm-poll --location=europe-west1

## Architecture

Toutes les 5 minutes, Cloud Scheduler appelle le CGM Service (module 5) :

    ┌─────────────────┐                     ┌─────────────┐
    │ Cloud Scheduler │ ──── POST /poll ──> │ CGM Service │
    │ job cgm-poll    │   jeton OIDC de     └─────────────┘
    └─────────────────┘   cgm-scheduler

Le CGM Service communique avec le Patient Simulator pour lire la glycemie et utilise Firestore pour stocker le cache :

    ┌─────────────┐                          ┌───────────────────┐
    │ CGM Service │ ──── GET /status ──────> │ Patient Simulator │
    └──────┬──────┘                          └───────────────────┘
           │
           │ Chaque lecture
           ▼
    ┌──────────────────┐
    │ Firestore        │
    │ Collection:      │
    │ cgm_cache        │
    │ Document: latest │
    └──────────────────┘

Chaque mesure est publiee sur le sujet `glucose-readings` (module 5), que recoit l'Insulin Controller :

    ┌─────────────┐                         ┌─────────┐                      ┌────────────────────┐
    │ CGM Service │ ── glucose-readings ──> │ Pub/Sub │ ── chaque mesure ──> │ Insulin Controller │
    └─────────────┘                         └─────────┘                      └────────────────────┘

Le Bolus Controller utilise le CGM Service pour obtenir la glycemie :

    ┌─────────────────┐                      ┌─────────────┐
    │ Bolus Controller│ ──── GET /glucose ─> │ CGM Service │
    └─────────────────┘                      └──────┬──────┘
                                                     │
                                                     │ Read cache
                                                     ▼
                                              ┌──────────────┐
                                              │ Firestore    │
                                              │ cgm_cache    │
                                              └──────────────┘

**Architecture stateless** :
- Le cache est stocké dans Firestore (collection `cgm_cache`, document `latest`)
- Toutes les instances Cloud Run partagent le même cache
- Fallback sur appel direct au Patient Simulator si cache vide (cold start)
- Base de données : `patient-simulator-db` (même base que Patient Simulator)

## Technologies

- **Framework** : FastAPI (Python 3.11)
- **HTTP Client** : httpx avec retry (tenacity)
- **Configuration** : Dynaconf
- **Messages** : Pub/Sub, publication sur `glucose-readings`
- **Planification** : Cloud Scheduler, job `cgm-poll` toutes les 5 minutes
- **Cache** : Google Cloud Firestore (stateless, partagé entre instances)
- **Déploiement** : Google Cloud Run (europe-west1)
- **Observabilite** : Cloud Logging

## Tests

| Type | Fichier | Nombre |
|------|---------|--------|
| Unitaires | test_unit.py | 9 |
| Integration | test_integration.py | 10 |
| Publication Pub/Sub et POST /poll | test_pubsub.py | 5 |
| E2E | test_e2e.py | 6 |
| **Total** | | **30** |