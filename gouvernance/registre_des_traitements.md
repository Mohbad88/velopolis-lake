# Registre des traitements — lac de données Vélopolis

Responsable de traitement : Vélopolis. Tenu au titre de l'article 30 du RGPD.
Dernière mise à jour : octobre 2026.

Ce registre et les règles techniques doivent dire la même chose. Les durées
ci-dessous sont celles posées sur les seaux par `gouvernance/init_minio.sh` et
contrôlées chaque nuit par `cycle_de_vie/purge.py`. **Une durée modifiée ici
sans l'être là, ou l'inverse, fait mentir le registre** ; le contrôle
quotidien échoue précisément dans ce cas.

## T-01 — Supervision technique de la flotte

| | |
|---|---|
| Finalité | Connaître l'état et la disponibilité des véhicules en temps réel |
| Base légale | Intérêt légitime — exploitation d'un service de mobilité |
| Personnes concernées | Aucune directement : la donnée porte sur le véhicule |
| Données | Identifiant de véhicule, position, vitesse, batterie, statut |
| Point de vigilance | La position d'un véhicule en location est **indirectement** une donnée personnelle : croisée à la location, elle décrit le trajet d'un abonné. Le lac ne contient pas la table des locations ; le rapprochement n'est possible que dans l'entrepôt, où il est encadré |
| Zone brute | 30 jours |
| Zone affinée | 13 mois — comparaison d'une saison à la même saison |
| Destinataires | `g-science`, `g-exploitation` (métriques seulement) |
| Sous-traitants | Fournisseur des boîtiers embarqués |

## T-02 — Détection d'incidents par caméra embarquée

| | |
|---|---|
| Finalité | Constater les chocs, chutes et stationnements gênants |
| Base légale | Intérêt légitime — sécurité des usagers et de la flotte |
| Personnes concernées | Passants, usagers, conducteurs de véhicules tiers |
| Données | Image fixe déclenchée par évènement, horodatage, position |
| Minimisation | Capture **sur évènement** et non flux continu. Floutage des visages et de la zone des plaques **à l'ingestion**, suppression des métadonnées EXIF. L'image non floutée n'existe qu'en zone brute |
| Zone brute | 7 jours — délai de contestation d'un constat |
| Zone affinée | 30 jours, images floutées uniquement |
| Destinataires | `g-dpo` pour la zone brute ; aucune équipe n'accède aux images non floutées |
| Point de vigilance | Le floutage est automatique, donc faillible. La passe de sécurité floute toute la bande basse de l'image, qu'un visage ait été détecté ou non |

## T-03 — Rapprochement partenaires

| | |
|---|---|
| Finalité | Fournir aux partenaires de mobilité les indicateurs prévus au contrat |
| Base légale | Exécution du contrat de partenariat |
| Données | Agrégats par station, zone et créneau — aucun individu |
| Conservation | Durée du contrat, puis 12 mois |
| Destinataires | `g-partenaires`, restreint au préfixe du partenaire concerné |
| Point de vigilance | Un agrégat sur un effectif faible réidentifie. Les jeux exposés aux partenaires appliquent un seuil minimal de 5 observations par cellule |

## T-04 — Enrichissement par données ouvertes de mobilité

| | |
|---|---|
| Finalité | Replacer l'activité Vélopolis dans l'offre de mobilité du territoire |
| Base légale | Intérêt légitime |
| Données | Aucune donnée personnelle — offre, stations, disponibilités |
| Conservation | 90 jours en zone brute ; les agrégats ne sont pas limités |
| Point de vigilance | Données ouvertes n'est pas données libres : l'attribution exigée par la licence est stockée avec le jeu |

## T-05 — Veille sur les mentions publiques

| | |
|---|---|
| Finalité | Mesurer le volume et la tonalité des mentions du service |
| Base légale | Intérêt légitime, après mise en balance |
| Personnes concernées | Auteurs de publications publiques mentionnant le service |
| Données | Texte, plateforme, date, mots-clés, auteur **pseudonymisé** |
| Minimisation | Collecte bornée aux mots-clés déclarés ici. Aucun historique par auteur, aucun profilage. Nom, photo et lien de profil écartés à l'ingestion |
| Zone brute | 30 jours |
| Zone affinée | 6 mois |
| Destinataires | `g-analystes` |
| Point de vigilance | Une publication publique n'est pas une donnée librement traitable. Chaque mention porte l'identifiant du traitement, ce qui permet d'effacer en bloc le produit d'un traitement retiré de ce registre (`purge.retirer_traitement`) |

## Procédures de tri et de suppression

| Procédure | Fréquence | Mise en œuvre | Trace |
|---|---|---|---|
| Expiration par durée, zone brute | Quotidienne | Règles de cycle de vie du stockage objet | Journal du stockage |
| Expiration par durée, zone affinée | Quotidienne | Idem | Journal du stockage |
| Contrôle de l'application des règles | Quotidienne, 03 h | `cycle_de_vie/purge.appliquer` — **échoue** si un objet dépasse sa durée | `expose/exploitation/journal_suppressions.jsonl` |
| Droit à l'effacement | À la demande, sous 1 mois | `cycle_de_vie/purge.effacer_personne` | Idem, avec le nombre d'objets touchés |
| Retrait d'un traitement du registre | À la décision | `cycle_de_vie/purge.retirer_traitement` | Idem |
| Revue du registre | Annuelle, ou à chaque nouvelle source | Revue DPO et exploitation | Journal des versions du dépôt |

Le contrôle quotidien est volontairement en **échec bloquant** et non en
avertissement. Une règle de cycle de vie qui cesse de tourner ne produit aucun
symptôme visible : les données restent là, tout fonctionne, et le dépassement
ne se découvre qu'au contrôle. Faire échouer la tâche est le seul moyen que
quelqu'un l'apprenne le lendemain plutôt qu'un an après.
