"""Données ouvertes de mobilité — instantané quotidien.

Le fournisseur publie un **état complet** à chaque appel (GBFS), pas un
différentiel. Chercher à n'ingérer que les changements supposerait une date
de modification que le format ne porte pas ; on date donc l'instantané. La
conséquence pratique est qu'un jeu du lac est toujours « l'état vu le
15 octobre », jamais « l'état au 15 octobre » — nuance que l'analyste doit
voir, donc la date de collecte est dans le chemin et dans les métadonnées.

Licence : les données sont ouvertes mais pas libres de toute obligation.
L'attribution exigée par la licence est stockée à côté du jeu, pour qu'elle
survive à son usage.
"""
import gzip
import io
import json
import os
from datetime import datetime, timezone

import boto3
import requests

SEAU_BRUT = os.environ.get("LAC_SEAU_BRUT", "brut")
RACINE_GBFS = os.environ.get("GBFS_URL", "https://exemple-metropole.fr/gbfs/gbfs.json")
DELAI = (5, 30)


def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )


def collecter_instantane(jour, s3=None, racine=RACINE_GBFS):
    """Suit le manifeste GBFS et dépose chaque flux déclaré en zone brute."""
    s3 = s3 or _client()
    collecte_le = datetime.now(timezone.utc)
    session = requests.Session()
    session.headers["User-Agent"] = "velopolis-lake/1.0 (data@velopolis.fr)"

    manifeste = session.get(racine, timeout=DELAI).json()
    # Le manifeste est multilingue : on prend la première langue publiée
    # plutôt que de supposer « fr », qui n'est pas garanti.
    langues = manifeste.get("data", {})
    flux = next(iter(langues.values()), {}).get("feeds", [])

    deposes, lignes = [], 0
    for entree in flux:
        nom, url = entree.get("name"), entree.get("url")
        if not nom or not url:
            continue
        reponse = session.get(url, timeout=DELAI)
        reponse.raise_for_status()
        contenu = reponse.json()

        cle = f"opendata/date={jour}/{nom}.json.gz"
        tampon = io.BytesIO()
        with gzip.GzipFile(fileobj=tampon, mode="wb") as gz:
            gz.write(json.dumps(contenu, ensure_ascii=False).encode())
        s3.put_object(
            Bucket=SEAU_BRUT, Key=cle, Body=tampon.getvalue(),
            ContentType="application/gzip",
            Metadata={
                "source": "opendata-mobilite", "flux": nom, "url": url[:200],
                "collecte-le": collecte_le.isoformat(),
                "licence": manifeste.get("license_url", "non-declaree")[:200],
                "nature": "instantane-complet",
            },
        )
        deposes.append(cle)
        donnees = contenu.get("data", {})
        lignes += sum(len(v) for v in donnees.values() if isinstance(v, list))

    return {"source": "opendata", "jour": jour, "objets": deposes,
            "flux": len(deposes), "lignes_retenues": lignes, "zone": SEAU_BRUT}
