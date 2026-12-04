"""Compactage de la zone brute vers la zone affinée.

Deux problèmes réglés en une passe.

**Les petits fichiers.** La couche temps réel ferme une tranche toutes les
5 minutes ou tous les 200 000 relevés, soit quelques centaines d'objets par
jour et par partition. C'est le bon compromis pour la latence d'écriture, et
le mauvais pour la lecture : un moteur de requête paie un aller-retour par
objet. Le compactage les rassemble en un objet par heure.

**L'ordre.** Les relevés arrivent dans l'ordre du courtier, c'est-à-dire
mélangés. Trier par (véhicule, horodatage) avant d'écrire fait tomber la
taille d'un facteur 3,4, mesuré sur une heure de flux réel : les positions
d'un même véhicule deviennent contiguës, donc une marche régulière que
l'encodage par colonnes représente en quelques bits au lieu d'un flottant
complet. Détail de la mesure dans `outils/mesure_volumetrie.py`.
"""
import gzip
import io
import json
import os
from datetime import datetime, timezone

import boto3

SEAU_BRUT = os.environ.get("LAC_SEAU_BRUT", "brut")
SEAU_AFFINE = os.environ.get("LAC_SEAU_AFFINE", "affine")
SEAU_QUARANTAINE = os.environ.get("LAC_SEAU_QUARANTAINE", "quarantaine")

CHAMPS = ("vehicule_id horodatage latitude longitude vitesse_kmh "
          "batterie_pct statut precision_m type_vehicule").split()

# Emprise de l'agglomération et vocabulaire fermé, repris du bloc 3 : le lac
# ne redéfinit pas les règles de qualité, il applique les mêmes.
EMPRISE = (47.70, 48.10, 1.65, 2.15)
STATUTS = {"disponible", "en_location", "maintenance", "hors_service"}


def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )


def _motif_rejet(releve):
    """Un seul motif par relevé, le premier rencontré, pour que la raison
    d'un rejet soit lisible sans interprétation."""
    if not releve.get("vehicule_id"):
        return "vehicule_absent"
    if not releve.get("horodatage"):
        return "horodatage_absent"
    if releve.get("statut") not in STATUTS:
        return "statut_hors_vocabulaire"
    lat, lon = releve.get("latitude"), releve.get("longitude")
    if lat is None or lon is None:
        return "position_absente"
    if not (EMPRISE[0] <= lat <= EMPRISE[1] and EMPRISE[2] <= lon <= EMPRISE[3]):
        return "position_hors_emprise"
    return None


def compacter(source, jour, tri, s3=None):
    """Compacte une journée de zone brute. Idempotent : réécrit les mêmes clés."""
    s3 = s3 or _client()
    produits, retenus, rejetes = [], 0, 0

    for heure in range(24):
        prefixe = f"{source}/date={jour}/heure={heure:02d}/"
        pages = s3.get_paginator("list_objects_v2").paginate(
            Bucket=SEAU_BRUT, Prefix=prefixe)

        releves, rebut = [], []
        for page in pages:
            for objet in page.get("Contents", []):
                corps = s3.get_object(Bucket=SEAU_BRUT, Key=objet["Key"])["Body"].read()
                for ligne in gzip.decompress(corps).splitlines():
                    if not ligne.strip():
                        continue
                    releve = json.loads(ligne)
                    motif = _motif_rejet(releve)
                    if motif:
                        rebut.append({**releve, "motif_rejet": motif,
                                      "objet_source": objet["Key"]})
                    else:
                        releves.append(releve)

        if not releves and not rebut:
            continue

        # Le tri, qui porte le gain de taille. Voir l'en-tête du module.
        releves.sort(key=lambda r: tuple(str(r.get(c, "")) for c in tri))

        if releves:
            cle = f"{source}/date={jour}/heure={heure:02d}/part-00000.jsonl.gz"
            _ecrire(s3, SEAU_AFFINE, cle, releves, source, jour)
            produits.append(cle)
            retenus += len(releves)

        # Une ligne écartée n'est jamais supprimée en silence : elle part en
        # quarantaine avec son motif et l'objet d'où elle vient, donc elle
        # reste dénombrable et le rejet reste contestable.
        if rebut:
            _ecrire(s3, SEAU_QUARANTAINE,
                    f"{source}/date={jour}/heure={heure:02d}/rejets.jsonl.gz",
                    rebut, source, jour)
            rejetes += len(rebut)

    return {"source": source, "jour": jour, "objets": produits,
            "lignes_retenues": retenus, "lignes_rejetees": rejetes,
            "zone": SEAU_AFFINE}


def _ecrire(s3, seau, cle, lignes, source, jour):
    tampon = io.BytesIO()
    with gzip.GzipFile(fileobj=tampon, mode="wb") as gz:
        for ligne in lignes:
            gz.write((json.dumps(ligne, separators=(",", ":"),
                                 ensure_ascii=False) + "\n").encode())
    s3.put_object(
        Bucket=seau, Key=cle, Body=tampon.getvalue(),
        ContentType="application/gzip",
        Metadata={"source": source, "jour": jour, "lignes": str(len(lignes)),
                  "compacte-le": datetime.now(timezone.utc).isoformat()},
    )
