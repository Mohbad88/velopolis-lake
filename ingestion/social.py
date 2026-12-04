"""Mentions sur les réseaux sociaux — consolidation quotidienne.

La source la plus légère du lac et la plus contrainte juridiquement : une
publication publique reste une donnée personnelle, et sa visibilité ne vaut
pas consentement à son traitement. Trois règles en découlent, appliquées ici
et déclarées au registre.

  * **Collecte bornée.** Seuls les mots-clés et comptes déclarés au registre
    sont collectés. La liste est un fichier versionné, pas un paramètre
    d'appel : une extension du périmètre passe par une revue.
  * **Pas de profilage.** L'auteur est pseudonymisé à l'arrivée et aucun
    historique par auteur n'est constitué. Ce qui est analysé est le volume
    et la tonalité des mentions, pas qui les écrit.
  * **Traçabilité.** Chaque mention porte l'identifiant du traitement qui
    l'a collectée, ce qui permet de supprimer en bloc le produit d'un
    traitement retiré du registre.
"""
import gzip
import hashlib
import io
import json
import os
from datetime import datetime, timezone

import boto3

SEAU_BRUT = os.environ.get("LAC_SEAU_BRUT", "brut")
SEAU_AFFINE = os.environ.get("LAC_SEAU_AFFINE", "affine")
TRAITEMENT = "T-05-veille-mentions"


def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )


def _pseudonyme(auteur, sel):
    """HMAC et non hachage simple : sans le sel, l'empreinte d'un pseudonyme
    public se retrouve par force brute sur un dictionnaire de pseudonymes."""
    return hashlib.blake2b(auteur.encode(), key=sel.encode(),
                           digest_size=16).hexdigest()


def consolider(jour, s3=None):
    """Dédoublonne la journée, pseudonymise les auteurs, écrit en zone affinée."""
    s3 = s3 or _client()
    sel = os.environ["VELOPOLIS_SEL"]
    prefixe = f"social/date={jour}/"

    vues, retenues, doublons = set(), [], 0
    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket=SEAU_BRUT, Prefix=prefixe)
    for page in pages:
        for objet in page.get("Contents", []):
            corps = s3.get_object(Bucket=SEAU_BRUT, Key=objet["Key"])["Body"].read()
            for ligne in gzip.decompress(corps).splitlines():
                if not ligne.strip():
                    continue
                mention = json.loads(ligne)
                # Une même mention arrive plusieurs fois : republications et
                # fenêtres de collecte qui se recouvrent.
                identifiant = mention.get("id")
                if identifiant in vues:
                    doublons += 1
                    continue
                vues.add(identifiant)
                auteur = mention.pop("auteur", "") or ""
                mention.pop("auteur_url", None)
                mention.pop("auteur_photo", None)
                retenues.append({
                    "id": identifiant,
                    "publie_le": mention.get("publie_le"),
                    "plateforme": mention.get("plateforme"),
                    "texte": mention.get("texte"),
                    "langue": mention.get("langue"),
                    "auteur_pseudo": _pseudonyme(auteur, sel) if auteur else None,
                    "mots_cles": mention.get("mots_cles", []),
                    "traitement": TRAITEMENT,
                })

    if not retenues:
        return {"source": "social", "jour": jour, "objets": [],
                "lignes_retenues": 0, "doublons": doublons, "zone": SEAU_AFFINE}

    cle = f"social/date={jour}/mentions.jsonl.gz"
    tampon = io.BytesIO()
    with gzip.GzipFile(fileobj=tampon, mode="wb") as gz:
        for mention in retenues:
            gz.write((json.dumps(mention, ensure_ascii=False,
                                 separators=(",", ":")) + "\n").encode())
    s3.put_object(
        Bucket=SEAU_AFFINE, Key=cle, Body=tampon.getvalue(),
        ContentType="application/gzip",
        Metadata={"source": "mentions-sociales", "jour": jour,
                  "traitement": TRAITEMENT, "auteurs": "pseudonymises",
                  "lignes": str(len(retenues)),
                  "consolide-le": datetime.now(timezone.utc).isoformat()},
    )
    return {"source": "social", "jour": jour, "objets": [cle],
            "lignes_retenues": len(retenues), "doublons": doublons,
            "zone": SEAU_AFFINE}
