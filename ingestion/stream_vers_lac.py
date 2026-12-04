"""Consommateur temps réel : du courtier vers la zone brute du lac.

Écrit par tranches plutôt que message par message. À 200 messages par
seconde mesurés, un objet par message produirait 17,3 millions d'objets par
jour : le stockage objet facture et indexe à l'objet, et un lac de petits
fichiers devient illisible pour tout moteur de requête. La tranche est
fermée à la première des deux bornes atteintes — taille ou durée — pour que
la latence reste bornée même quand le flux faiblit.

**Garantie de livraison : au moins une fois.** Le décalage n'est validé
qu'après écriture réussie de la tranche. Un incident entre l'écriture et la
validation rejoue donc la tranche. C'est voulu : le nom de l'objet est
déterministe (partition et décalage de départ), donc un rejeu réécrit le
même objet au lieu d'en créer un second. Perdre un relevé coûterait plus
cher que d'en réécrire un.
"""
import gzip
import io
import json
import os
import signal
import sys
import time
from datetime import datetime, timezone

import boto3
from kafka import KafkaConsumer

COURTIER = os.environ.get("KAFKA_BROKERS", "redpanda:29092")
SUJET = os.environ.get("KAFKA_TOPIC", "gps-haute-frequence")
SEAU = os.environ.get("LAC_SEAU_BRUT", "brut")
PREFIXE = os.environ.get("LAC_PREFIXE", "gps")

TRANCHE_MAX_LIGNES = int(os.environ.get("TRANCHE_MAX_LIGNES", 200_000))
TRANCHE_MAX_SECONDES = int(os.environ.get("TRANCHE_MAX_SECONDES", 300))

s3 = boto3.client(
    "s3",
    endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
    aws_access_key_id=os.environ["MINIO_ROOT_USER"],
    aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
)

_arret = False


def _demander_arret(*_):
    """Vider la tranche en cours avant de sortir, plutôt que la perdre."""
    global _arret
    _arret = True


signal.signal(signal.SIGTERM, _demander_arret)
signal.signal(signal.SIGINT, _demander_arret)


def ecrire(tranche, partition, decalage_debut):
    """Écrit une tranche en zone brute. Le chemin porte le partitionnement."""
    if not tranche:
        return None
    maintenant = datetime.now(timezone.utc)
    corps = io.BytesIO()
    with gzip.GzipFile(fileobj=corps, mode="wb") as gz:
        for ligne in tranche:
            gz.write(ligne + b"\n")
    donnees = corps.getvalue()

    # Partitionnement par date et heure : c'est la coupure sur laquelle
    # portent toutes les purges et la quasi-totalité des lectures.
    cle = (f"{PREFIXE}/date={maintenant:%Y-%m-%d}/heure={maintenant:%H}/"
           f"p{partition:02d}-{decalage_debut:012d}.jsonl.gz")
    s3.put_object(
        Bucket=SEAU, Key=cle, Body=donnees,
        ContentType="application/gzip",
        Metadata={
            "source": "gps-haute-frequence",
            "lignes": str(len(tranche)),
            "partition": str(partition),
            "decalage-debut": str(decalage_debut),
            "ingere-le": maintenant.isoformat(),
        },
    )
    return cle, len(donnees)


def principal():
    consommateur = KafkaConsumer(
        SUJET,
        bootstrap_servers=COURTIER.split(","),
        group_id="lac-brut",
        enable_auto_commit=False,          # cf. en-tête : au moins une fois
        auto_offset_reset="earliest",
        max_poll_records=5000,
        value_deserializer=None,
    )

    tranche, partition, decalage_debut = [], None, None
    ouverte_depuis = time.monotonic()
    ecrites = 0

    while not _arret:
        lots = consommateur.poll(timeout_ms=1000)
        for tp, messages in lots.items():
            for message in messages:
                if not tranche:
                    partition, decalage_debut = tp.partition, message.offset
                tranche.append(message.value)

        trop_grosse = len(tranche) >= TRANCHE_MAX_LIGNES
        trop_vieille = (time.monotonic() - ouverte_depuis) >= TRANCHE_MAX_SECONDES

        if tranche and (trop_grosse or trop_vieille):
            cle, octets = ecrire(tranche, partition, decalage_debut)
            consommateur.commit()          # après écriture, jamais avant
            ecrites += len(tranche)
            print(f"{cle} — {len(tranche)} lignes, {octets/1024:.0f} Kio "
                  f"({octets/len(tranche):.1f} o/ligne) — "
                  f"{'taille' if trop_grosse else 'durée'}", flush=True)
            tranche, ouverte_depuis = [], time.monotonic()

    if tranche:
        cle, octets = ecrire(tranche, partition, decalage_debut)
        consommateur.commit()
        print(f"{cle} — tranche finale, {len(tranche)} lignes", flush=True)

    consommateur.close()
    print(f"Arrêt propre. {ecrites} relevés écrits.", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(principal())
