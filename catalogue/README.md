# Catalogue de données — comparatif et choix

## Ce que le catalogue doit faire ici

Le comparatif ne porte pas sur des listes de fonctionnalités mais sur quatre
exigences tirées du cas, dans cet ordre de priorité.

1. **Décrire des données non structurées.** Le lac contient des images et des
   mentions en texte libre, pas seulement des tables. Un catalogue qui ne sait
   décrire qu'un schéma relationnel laisserait hors de portée les deux sources
   les plus sensibles juridiquement — ce sont précisément celles qu'il faut
   pouvoir retrouver le jour d'un contrôle.
2. **Porter les droits par groupe.** C21 demande des droits attribués à des
   groupes et une procédure de mise à jour. Un catalogue sans modèle de rôles
   obligerait à tenir les droits à deux endroits, qui divergeraient.
3. **S'alimenter par programme.** Les fiches sont écrites par la chaîne
   quotidienne (`ingestion/catalogue.py`). Une saisie manuelle est juste le
   jour où on l'écrit, et fausse le mois suivant.
4. **Tenir sur l'infrastructure disponible.** Environnement de test sur un
   poste, production sur l'infrastructure de la DSI, non spécifiée à ce jour.
   Un catalogue qui suppose un cluster est un pari sur une contrainte inconnue.

## Les deux candidats retenus pour le comparatif

| Critère | **OpenMetadata** | **DataHub** |
|---|---|---|
| Données non structurées | Entités génériques (`container`, `topic`, `dashboard`) ; un objet de stockage se décrit sans être une table | Modèle d'entités extensible, plus riche, mais l'extension demande d'écrire un modèle |
| Droits | Rôles et politiques intégrés, règles par équipe et par balise, administrables à l'écran | Politiques par acteur et par ressource ; modèle plus fin, administration plus technique |
| Alimentation par programme | API REST directe, une fiche = un `PUT` | API GraphQL et émission d'évènements ; plus puissant, plus de code pour le cas simple |
| Traçabilité amont-aval | Correcte, surtout via les connecteurs | Point fort reconnu du produit |
| Empreinte en test | Base relationnelle + index + ordonnanceur, ~4 Gio | Plusieurs services, dont un bus de messages, ~8 Gio |
| Dépendance à une pile | Aucune particulière | Pensé pour un écosystème plus large |

## Choix retenu : OpenMetadata

**Parce que les droits et la description du non structuré sont les deux
exigences qui engagent la conformité**, et que ce sont celles où OpenMetadata
demande le moins de code. La traçabilité amont-aval, où DataHub est meilleur,
compte moins ici : la chaîne a quatre sources et trois zones, son graphe tient
sur une page, et il est déjà décrit dans le schéma d'architecture.

**L'empreinte tranche le reste.** Le double d'un catalogue sur un poste de
test se paie à chaque démarrage, et l'environnement doit rester jetable pour
que la procédure d'installation soit rejouable.

**Ce que le choix coûte.** Si la métropole impose plus tard un catalogue
d'entreprise, la reprise se fait par ré-import : les fiches sont produites par
`ingestion/catalogue.py` à partir des métadonnées du lac, et non saisies à la
main, donc elles se régénèrent. C'est la raison pour laquelle l'alimentation
est scriptée dès maintenant, alors qu'avec 8 jeux une saisie manuelle serait
plus rapide.

**Écartés sans comparatif détaillé.** Apache Atlas, dont le modèle reste
adhérent à l'écosystème Hadoop que le projet n'utilise pas. Les catalogues
gérés des fournisseurs d'informatique en nuage, qui lieraient le lac à un
fournisseur avant que les contraintes IT de la DSI soient connues.

> Les caractéristiques ci-dessus sont celles des versions évaluées en octobre
> 2026. Les deux produits évoluent vite ; le comparatif est à rejouer avant
> toute décision d'entreprise, et c'est la grille de critères, plus que le
> verdict, qui est destinée à durer.

## Installation en environnement de test

Le catalogue n'est pas dans le `docker-compose.yml` principal : il embarque sa
base, son index et son ordonnanceur, et les mêler empêcherait de redémarrer le
lac sans redémarrer le catalogue.

```bash
# 1. Récupérer le fichier de déploiement de la version visée
curl -fsSL -o docker-compose-catalogue.yml \
  https://github.com/open-metadata/OpenMetadata/releases/download/1.6.5-release/docker-compose.yml

# 2. Démarrer sur le même réseau que le lac
docker compose -p velopolis-lake -f docker-compose-catalogue.yml up -d

# 3. Attendre que l'API réponde (2 à 4 minutes au premier démarrage)
until curl -sf http://localhost:8585/api/v1/system/version; do sleep 10; done

# 4. Créer le service de stockage et le jeton de la chaîne
#    (écran Settings > Services > Storage, puis Settings > Bots)
#    Reporter le jeton dans .env : CATALOGUE_JETON=...
```

Contrôle : `python ingestion/catalogue.py` depuis le conteneur d'ingestion doit
créer les fiches, et elles doivent apparaître dans la recherche du catalogue.

> **Mémoire.** Compter 8 Gio disponibles pour le lac et le catalogue ensemble.
> En dessous, démarrer le catalogue seul, faire la démonstration, puis le
> stopper avant de relancer le lac.
