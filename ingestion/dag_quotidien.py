"""Chaîne quotidienne du lac — une méthode d'alimentation par source.

Quatre sources, quatre méthodes, parce qu'elles ne posent pas le même
problème. Une méthode unique pour les quatre serait plus courte à écrire et
fausse sur au moins trois d'entre elles.

  ===================  =================  ==========================================
  Source               Méthode            Ce qui impose la méthode
  ===================  =================  ==========================================
  GPS haute fréquence  flux + compactage  200 msg/s en continu ; la latence compte
                                          pour la disponibilité, le tri compte pour
                                          le coût de lecture (facteur 3,4 mesuré)
  Images embarquées    lot, sur dépôt     Objets lourds et unitaires ; le floutage
                                          doit précéder toute mise à disposition,
                                          donc rien ne doit court-circuiter l'étape
  Mentions sociales    flux, débit faible Volume négligeable, mais quota d'API et
                                          régime juridique strict : collecte bornée
                                          et traçable plutôt que massive
  Données ouvertes     lot, instantané    Le fournisseur publie un état complet, pas
                                          un différentiel : on date l'instantané
  ===================  =================  ==========================================
"""
from datetime import datetime, timedelta

from airflow.decorators import dag, task

PAR_DEFAUT = {
    "owner": "exploitation-lac",
    "retries": 3,
    "retry_delay": timedelta(minutes=5),
    "retry_exponential_backoff": True,
}


@dag(
    dag_id="lac_quotidien",
    description="Alimentation quotidienne du lac Vélopolis, une méthode par source",
    schedule="0 3 * * *",
    start_date=datetime(2026, 10, 1),
    catchup=False,
    max_active_runs=1,
    default_args=PAR_DEFAUT,
    tags=["lac", "ingestion"],
)
def lac_quotidien():

    @task
    def compacter_gps(ds=None):
        """Réécrit la veille de flux en colonnes triées par (véhicule, horodatage).

        Le tri n'est pas cosmétique : mesuré sur une heure de flux réel, il
        fait passer le relevé de 11,3 à 3,3 octets, soit un facteur 3,4. La
        raison tient aux colonnes de position, qui deviennent une marche
        régulière une fois les relevés d'un même véhicule contigus — 2,35
        octets en ordre d'arrivée, 0,36 après tri.
        """
        from compactage import compacter
        return compacter(source="gps", jour=ds,
                         tri=["vehicule_id", "horodatage"])

    @task
    def ingerer_images(ds=None):
        """Floute visages et plaques, puis dépose en zone affinée.

        Le floutage est dans l'ingestion et non dans l'exposition : une
        image non floutée ne doit jamais exister ailleurs qu'en zone brute,
        dont la rétention est de 7 jours et l'accès réservé au DPO.
        """
        from floutage import flouter_depot
        return flouter_depot(jour=ds)

    @task
    def ingerer_opendata(ds=None):
        """Instantané quotidien des données ouvertes de mobilité (GBFS).

        Le fournisseur republie un état complet à chaque appel. On date donc
        l'instantané au lieu de chercher un différentiel qui n'existe pas :
        c'est la date de collecte, et non une date de modification absente,
        qui fait foi.
        """
        from opendata import collecter_instantane
        return collecter_instantane(jour=ds)

    @task
    def consolider_mentions(ds=None):
        """Dédoublonne et borne la collecte des mentions de la veille.

        Volume négligeable, contrainte maximale : la collecte est bornée aux
        comptes et mots-clés déclarés au registre, et chaque mention conserve
        l'identifiant du traitement qui l'a collectée.
        """
        from social import consolider
        return consolider(jour=ds)

    @task
    def publier_au_catalogue(resultats):
        """Pousse les métadonnées des jeux produits vers le catalogue.

        Exécuté après les quatre alimentations et non avant : un jeu annoncé
        au catalogue mais absent du lac est pire qu'un jeu non annoncé, parce
        qu'un analyste construit dessus avant de découvrir qu'il n'existe pas.
        """
        from catalogue import publier
        return publier(resultats)

    @task
    def appliquer_cycle_de_vie(ds=None):
        """Supprime ce qui a dépassé sa durée, et trace chaque suppression.

        Les règles de cycle de vie du stockage objet font l'essentiel ; cette
        tâche traite ce qu'elles ne savent pas faire — les suppressions
        conditionnées à un évènement, comme une demande d'effacement — et
        vérifie que les règles ont bien tourné.
        """
        from cycle_de_vie.purge import appliquer
        return appliquer(jour=ds)

    sorties = [compacter_gps(), ingerer_images(),
               ingerer_opendata(), consolider_mentions()]
    publier_au_catalogue(sorties) >> appliquer_cycle_de_vie()


lac_quotidien()
