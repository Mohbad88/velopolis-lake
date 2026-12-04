# Groupes d'accès, droits et procédure de mise à jour

## Règle tenue partout

**Un droit est porté par un groupe, jamais par une personne.** Une arrivée se
traite en ajoutant un compte à un groupe, un départ en le retirant ; aucune
politique n'est touchée. Des droits nominatifs se révisent compte par compte,
ce qui veut dire qu'ils ne se révisent pas.

Deuxième règle : **chaque politique nomme ses ressources.** Aucune n'utilise
`arn:aws:s3:::*` sur les objets. Un droit large assorti d'un commentaire « à
restreindre plus tard » reste large.

## Les six groupes

| Groupe | Qui | Peut | Ne peut pas | Pourquoi cette limite |
|---|---|---|---|---|
| `g-ingestion` | Comptes de service de la chaîne | Écrire en zones brute, affinée, quarantaine ; déposer en zone exposée | Lire la zone exposée | Un producteur n'a pas à voir ce que les analystes voient ; cela limite ce qu'un compte de service compromis donne |
| `g-analystes` | Marketing, exploitation, direction | Lire la zone exposée | Zones brute et affinée | Les données directement identifiantes n'existent qu'en zone brute. Rien à lire, donc rien à interdire au cas par cas |
| `g-science` | Science des données | Lire les zones affinée et exposée | Les images, même floutées ; écrire où que ce soit | Entraîner un modèle demande des données nettoyées, pas les images. Un résultat d'expérimentation n'entre pas dans le lac par cette porte |
| `g-partenaires` | Comptes de service des partenaires | Lire `expose/partenaires/<son nom>/` | Tout le reste, y compris le préfixe d'un autre partenaire | Le préfixe est dans la politique via `${aws:username}` : un partenaire ne peut pas atteindre le jeu d'un autre en devinant son nom |
| `g-dpo` | Délégué à la protection des données | Lire les quatre zones, consulter les règles de cycle de vie | Écrire | Ce n'est pas un privilège mais la condition du contrôle : constater ce qui est réellement stocké, y compris en zone brute |
| `g-exploitation` | Équipe d'exploitation | Administrer les seaux, lire les métriques, poser des règles de cycle de vie | **Lire le contenu des objets** (`Deny` explicite) | Surveiller un lac ne demande pas d'en ouvrir les fichiers, et le droit de les ouvrir se justifierait mal devant le DPO |

Le `Deny` sur `g-exploitation` est explicite et non une simple absence
d'autorisation : dans un modèle de politiques cumulatives, un refus explicite
survit à l'ajout d'une autre politique au même compte.

## Procédure de mise à jour

### Ajouter ou retirer une personne — opération de routine

```bash
mc admin user add    lac <identifiant>          # création du compte
mc admin group add   lac g-<groupe> <identifiant>
mc admin group rm    lac g-<groupe> <identifiant>   # départ ou changement
mc admin user remove lac <identifiant>          # départ définitif
```

Aucune politique n'est modifiée. C'est la seule opération que l'exploitation
exécute sans revue.

### Modifier les droits d'un groupe — opération soumise à revue

1. Modifier le fichier de politique dans `gouvernance/init_minio.sh`.
2. Ouvrir une demande de fusion. **La revue porte sur une question :
   quelle ressource devient accessible à qui, et au nom de quelle finalité
   déclarée au registre ?** Un élargissement sans finalité correspondante au
   registre est refusé — c'est le point de contrôle qui empêche le lac de
   dériver vers « tout le monde lit tout ».
3. Après fusion : `docker compose up minio-init` réapplique les politiques.
   Le script est idempotent, il met à jour sans recréer.
4. Contrôler :

```bash
mc admin policy info   lac p-<groupe>
mc admin group info    lac g-<groupe>
```

### Ouvrir l'accès à un nouveau partenaire

```bash
mc admin user add  lac <nom-partenaire>
mc admin group add lac g-partenaires <nom-partenaire>
mc mb --ignore-existing lac/expose          # le préfixe est créé au dépôt
```

Aucune politique à écrire : `${aws:username}` fait que la politique existante
restreint déjà chaque partenaire à son propre préfixe. Le retrait, le jour où
le contrat s'arrête, tient en un ordre : `mc admin user remove`.

### Revue périodique

Trimestrielle, conduite par l'exploitation avec le DPO. Deux questions, dans
cet ordre : chaque compte est-il encore dans le bon groupe, et chaque groupe
a-t-il encore besoin de chacune de ses ressources ? La seconde est celle qu'on
oublie, et c'est elle qui empêche les droits de s'accumuler.

```bash
mc admin group ls lac
for g in ingestion analystes science partenaires dpo exploitation; do
    echo "=== $g ==="; mc admin group info lac "g-$g"
done
```
