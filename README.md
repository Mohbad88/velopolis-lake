# Vélopolis Lake

Lac de données de la flotte étendue — vélos, trottinettes et scooters, après
le rachat du concurrent. Quatre sources, trois zones, un catalogue.

Bloc 4 du titre Data Engineer (RNCP 37638), compétences C18 à C21. Fait suite
à [`velopolis-data-platform`](../velopolis-data-platform) (bloc 2) et à
[`velopolis-dw`](../velopolis-dw) (bloc 3), dont il reprend les règles de
qualité et le vocabulaire.

## Ce que contient le lac

| Source | Méthode | Volume mesuré ou posé | Zone brute | Zone affinée |
|---|---|---|---|---|
| GPS haute fréquence | Flux continu, compactage quotidien | 17,28 M relevés/jour ; 3,39 Gio/jour bruts, 0,05 Gio/jour compactés | 30 j | 13 mois |
| Images embarquées | Lot sur dépôt, floutage à l'ingestion | Hypothèse : 12 images/véhicule/jour à 400 Kio = 13,7 Gio/jour | 7 j | 30 j |
| Mentions sociales | Flux à faible débit, collecte bornée | Hypothèse : 2 000 mentions/jour, volume négligeable | 30 j | 6 mois |
| Données ouvertes | Lot, instantané complet daté | Hypothèse : ~100 Mio/jour | 90 j | — |

Les chiffres du GPS sont **mesurés** par `outils/mesure_volumetrie.py` ; les
autres sont des hypothèses, posées et justifiées dans le rapport E7 parce que
le dossier ne les fournit pas.

## Installation en environnement de test

Prérequis : Docker avec Compose v2, 8 Gio de mémoire disponibles, 20 Gio de
disque. Tout est jetable : `docker compose down -v` ne laisse rien.

### 1. Paramètres

```bash
cp .env.example .env
# Renseigner les quatre secrets. Aucune valeur par défaut n'est fournie
# pour les mots de passe : le compose refuse de démarrer sans eux, ce qui
# vaut mieux qu'un lac qui démarre avec « minioadmin ».
```

### 2. Démarrage

```bash
docker compose up -d
docker compose logs -f minio-init     # attendre « Initialisation terminée. »
```

Ce que `minio-init` crée, de façon idempotente : les quatre zones, le
versionnage de la zone brute, les règles de cycle de vie, les six politiques
et les six groupes.

### 3. Contrôles d'installation

```bash
# Stockage : quatre zones, règles de cycle de vie posées
docker compose exec minio mc ls lac
docker compose exec minio mc ilm rule ls lac/brut

# Courtier : deux sujets, grappe saine
docker compose exec redpanda rpk cluster health
docker compose exec redpanda rpk topic list

# Ordonnanceur : la chaîne quotidienne est chargée, sans erreur d'import
docker compose exec airflow airflow dags list
docker compose exec airflow airflow dags list-import-errors

# Monitorage : les cibles répondent, les règles sont chargées
curl -s localhost:9090/api/v1/targets | grep -o '"health":"[a-z]*"' | sort | uniq -c
curl -s localhost:9090/api/v1/rules   | grep -c '"name"'
```

Les quatre blocs doivent passer avant toute ingestion. Un lac dont le
monitorage n'est pas debout ingère sans que personne sache s'il ingère.

### 4. Catalogue

Fichier de déploiement séparé, comparatif et procédure dans
[`catalogue/README.md`](catalogue/README.md).

### 5. Première ingestion

```bash
# Injecter un échantillon de flux pour vérifier la chaîne de bout en bout
docker compose exec airflow python /opt/airflow/dags/../outils/injecteur.py --minutes 5

# Le consommateur écrit une tranche toutes les 5 minutes ou 200 000 lignes
docker compose logs -f streaming

# Déclencher la chaîne quotidienne sur la journée courante
docker compose exec airflow airflow dags trigger lac_quotidien
```

### 6. Démonstration de l'alerte

Une alerte qui n'a jamais été déclenchée n'est pas une alerte. Celle-ci se
vérifie en arrêtant le courtier :

```bash
docker compose stop redpanda
# Au bout de 2 minutes : CourtierInjoignable passe en « firing »
curl -s localhost:9090/api/v1/alerts | grep -o '"alertname":"[A-Za-z]*"'
curl -s localhost:9093/api/v2/alerts | grep -o '"alertname":"[A-Za-z]*"'
docker compose start redpanda
```

### 7. Remise à zéro

```bash
docker compose down -v        # supprime les volumes : rien ne survit
```

## Organisation du dépôt

```
docker-compose.yml           socle de test : stockage, courtier, batch, monitorage
ingestion/                   une méthode d'alimentation par source
  stream_vers_lac.py         consommateur temps réel, tranches, au moins une fois
  compactage.py              zone brute -> zone affinée, tri et quarantaine
  floutage.py                images : floutage et retrait EXIF à l'ingestion
  opendata.py                instantané GBFS daté
  social.py                  mentions : dédoublonnage et pseudonymisation
  catalogue.py               publication des métadonnées
  dag_quotidien.py           ordonnancement des quatre chaînes
cycle_de_vie/purge.py        suppressions évènementielles et contrôle des règles
gouvernance/
  init_minio.sh              zones, cycles de vie, politiques, groupes
  groupes.md                 droits par groupe et procédure de mise à jour
  registre_des_traitements.md  registre article 30 et procédures de tri
monitorage/                  prometheus, règles d'alerte, alertmanager, grafana
catalogue/README.md          comparatif OpenMetadata / DataHub et installation
outils/mesure_volumetrie.py  mesure du coût d'un relevé en octets
```

## Limite connue

La procédure ci-dessus est écrite pour être rejouée telle quelle, mais elle
**n'a pas été exécutée** : l'environnement de rédaction n'a pas de moteur de
conteneurs. Ce qui a été vérifié : le fichier `docker-compose.yml` est résolu
sans erreur par `docker compose config`, les quatre fichiers de monitorage
sont du YAML valide, et tous les modules Python compilent. Ce qui reste à
faire est le premier `docker compose up` et les contrôles de l'étape 3.
