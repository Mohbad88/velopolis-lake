"""Cycle de vie des données : ce que les règles du stockage ne savent pas faire.

Les règles de cycle de vie posées sur les seaux (`gouvernance/init_minio.sh`)
suppriment ce qui a dépassé sa durée. Elles couvrent la limitation de
conservation, qui dépend du temps. Elles ne couvrent pas les suppressions
qui dépendent d'un **évènement** — une demande d'effacement, le retrait d'un
traitement du registre, la fin d'un contrat partenaire. C'est l'objet de ce
module.

Il vérifie aussi que les règles ont bien tourné. Une règle de cycle de vie
qui échoue silencieusement produit exactement ce qu'on veut éviter : des
données conservées au-delà de leur durée, sans que personne le sache.
"""
import json
import os
from datetime import datetime, timedelta, timezone

import boto3

ZONES = ["brut", "affine", "expose", "quarantaine"]
SEAU_JOURNAL = os.environ.get("LAC_SEAU_JOURNAL", "expose")
CLE_JOURNAL = "exploitation/journal_suppressions.jsonl"

# Durées déclarées au registre des traitements. Elles doivent coïncider avec
# les règles posées sur les seaux : l'écart entre les deux est précisément ce
# que `verifier_regles` cherche.
DUREES = {
    ("brut", "gps/"): 30,
    ("brut", "images/"): 7,
    ("brut", "social/"): 30,
    ("brut", "opendata/"): 90,
    ("affine", "gps/"): 395,
    ("affine", "images/"): 30,
    ("affine", "social/"): 183,
    ("quarantaine", ""): 90,
}


def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )


def tracer(s3, evenement):
    """Toute suppression est journalisée. Une purge non tracée n'est pas une
    purge prouvable : c'est une disparition."""
    evenement["horodatage"] = datetime.now(timezone.utc).isoformat()
    try:
        ancien = s3.get_object(Bucket=SEAU_JOURNAL, Key=CLE_JOURNAL)["Body"].read()
    except s3.exceptions.NoSuchKey:
        ancien = b""
    s3.put_object(
        Bucket=SEAU_JOURNAL, Key=CLE_JOURNAL,
        Body=ancien + (json.dumps(evenement, ensure_ascii=False) + "\n").encode(),
        ContentType="application/x-ndjson",
    )


def verifier_regles(s3=None):
    """Signale les objets qui auraient dû être supprimés et ne l'ont pas été."""
    s3 = s3 or _client()
    maintenant = datetime.now(timezone.utc)
    survivants = []

    for (seau, prefixe), jours in DUREES.items():
        limite = maintenant - timedelta(days=jours)
        pages = s3.get_paginator("list_objects_v2").paginate(
            Bucket=seau, Prefix=prefixe)
        for page in pages:
            for objet in page.get("Contents", []):
                if objet["LastModified"] < limite:
                    survivants.append({"seau": seau, "cle": objet["Key"],
                                       "age_jours": (maintenant - objet["LastModified"]).days,
                                       "duree_declaree": jours})
    return survivants


def effacer_personne(identifiant, s3=None):
    """Droit à l'effacement : retire tout ce qui se rattache à une personne.

    Le lac ne conserve pas d'identité directe — l'auteur d'une mention est
    pseudonymisé, les images sont floutées. L'effacement porte donc sur ce
    qui reste rattachable : le pseudonyme. L'opération est journalisée avec
    le nombre d'objets touchés, car c'est ce nombre que le demandeur et le
    DPO peuvent contrôler.
    """
    s3 = s3 or _client()
    import hashlib
    sel = os.environ["VELOPOLIS_SEL"]
    pseudo = hashlib.blake2b(identifiant.encode(), key=sel.encode(),
                             digest_size=16).hexdigest()

    touches = 0
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket="affine", Prefix="social/")
    for page in pages:
        for objet in page.get("Contents", []):
            corps = s3.get_object(Bucket="affine", Key=objet["Key"])["Body"].read()
            import gzip
            lignes = gzip.decompress(corps).splitlines()
            gardees = [l for l in lignes
                       if json.loads(l).get("auteur_pseudo") != pseudo]
            if len(gardees) == len(lignes):
                continue
            touches += len(lignes) - len(gardees)
            tampon = gzip.compress(b"\n".join(gardees) + b"\n")
            s3.put_object(Bucket="affine", Key=objet["Key"], Body=tampon,
                          ContentType="application/gzip")

    tracer(s3, {"type": "droit_effacement", "pseudonyme": pseudo,
                "mentions_supprimees": touches})
    return {"pseudonyme": pseudo, "mentions_supprimees": touches}


def retirer_traitement(traitement, s3=None):
    """Supprime tout ce qu'un traitement retiré du registre avait collecté."""
    s3 = s3 or _client()
    import gzip
    touches = 0
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket="affine", Prefix="social/")
    for page in pages:
        for objet in page.get("Contents", []):
            corps = s3.get_object(Bucket="affine", Key=objet["Key"])["Body"].read()
            lignes = gzip.decompress(corps).splitlines()
            gardees = [l for l in lignes
                       if json.loads(l).get("traitement") != traitement]
            if len(gardees) == len(lignes):
                continue
            touches += len(lignes) - len(gardees)
            s3.put_object(Bucket="affine", Key=objet["Key"],
                          Body=gzip.compress(b"\n".join(gardees) + b"\n"),
                          ContentType="application/gzip")
    tracer(s3, {"type": "retrait_traitement", "traitement": traitement,
                "lignes_supprimees": touches})
    return {"traitement": traitement, "lignes_supprimees": touches}


def appliquer(jour, s3=None):
    """Tâche quotidienne : contrôle des règles, et alerte si elles ont glissé."""
    s3 = s3 or _client()
    survivants = verifier_regles(s3)
    tracer(s3, {"type": "controle_cycle_de_vie", "jour": jour,
                "objets_hors_duree": len(survivants)})
    if survivants:
        # Remonté en échec de tâche : l'ordonnanceur alerte, et un dépassement
        # de durée de conservation ne reste pas dans un journal que personne lit.
        raise RuntimeError(
            f"{len(survivants)} objets dépassent leur durée de conservation. "
            f"Premier : {survivants[0]}")
    return {"objets_hors_duree": 0, "jour": jour}
