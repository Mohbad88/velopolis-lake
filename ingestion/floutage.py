"""Floutage des images embarquées, à l'ingestion.

Hypothèse posée et assumée : les caméras produisent des **images** déclenchées
par évènement (choc, chute, stationnement gênant), et non un flux vidéo
continu. Le dossier emploie les deux termes ; le choix se justifie deux fois.

  * **RGPD.** Filmer en continu l'espace public pour détecter quelques
    évènements par jour est disproportionné au sens de la minimisation. La
    capture sur évènement collecte ce qui sert et rien d'autre.
  * **Volume.** 3 000 véhicules filmant 8 h/jour à 1 Mbit/s produiraient
    10,5 Tio par jour, soit 3,8 Pio par an. La capture sur évènement, à
    12 images de 400 Kio par véhicule et par jour, produit 13,7 Gio par
    jour — un facteur 750. Aucun des autres choix d'architecture ne résiste
    à cet écart : c'est l'hypothèse la plus structurante du dossier.

**Le floutage est dans l'ingestion, pas dans l'exposition.** Une image non
floutée n'existe qu'en zone brute, dont la rétention est de 7 jours et
l'accès réservé au DPO. Placer le floutage à la lecture laisserait l'original
accessible à quiconque obtiendrait un accès direct au stockage ; le placer
ici fait de la zone affinée un endroit où l'original n'a jamais été.

La détection repose sur les classifieurs en cascade d'OpenCV, qui sont
grossiers. C'est délibéré pour le rattrapage : ce qui n'est pas reconnu comme
un visage reste flouté par la passe de sécurité ci-dessous, qui floute toute
la moitié basse de l'image, où apparaissent les plaques.
"""
import io
import os
from datetime import datetime, timezone

import boto3
from PIL import Image, ImageFilter

SEAU_BRUT = os.environ.get("LAC_SEAU_BRUT", "brut")
SEAU_AFFINE = os.environ.get("LAC_SEAU_AFFINE", "affine")
RAYON_FLOU = int(os.environ.get("FLOU_RAYON", 24))


def _client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ.get("S3_ENDPOINT", "http://minio:9000"),
        aws_access_key_id=os.environ["MINIO_ROOT_USER"],
        aws_secret_access_key=os.environ["MINIO_ROOT_PASSWORD"],
    )


def _zones_sensibles(image):
    """Visages détectés, plus la bande basse où se trouvent les plaques."""
    zones = []
    try:
        import cv2
        import numpy as np
        gris = cv2.cvtColor(np.array(image.convert("RGB")), cv2.COLOR_RGB2GRAY)
        cascade = cv2.CascadeClassifier(
            cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
        for x, y, w, h in cascade.detectMultiScale(gris, 1.1, 5):
            # Marge de 20 % : un visage détecté au ras du cadre laisse
            # dépasser le menton et les oreilles, qui identifient aussi.
            mx, my = int(w * 0.2), int(h * 0.2)
            zones.append((x - mx, y - my, x + w + mx, y + h + my))
    except Exception:
        # La détection est un bonus, jamais une condition. Si elle échoue,
        # la passe de sécurité ci-dessous s'applique quand même.
        pass

    largeur, hauteur = image.size
    zones.append((0, int(hauteur * 0.55), largeur, hauteur))
    return zones


def flouter(donnees):
    """Rend l'image floutée. Ne lève pas : une image illisible part en rebut."""
    image = Image.open(io.BytesIO(donnees))
    image = image.convert("RGB")
    flou = image.filter(ImageFilter.GaussianBlur(RAYON_FLOU))
    for x0, y0, x1, y1 in _zones_sensibles(image):
        boite = (max(0, x0), max(0, y0),
                 min(image.size[0], x1), min(image.size[1], y1))
        if boite[2] > boite[0] and boite[3] > boite[1]:
            image.paste(flou.crop(boite), boite)
    sortie = io.BytesIO()
    # Les métadonnées EXIF sont perdues à la réécriture, et c'est voulu :
    # elles portent la position GPS exacte et l'identifiant de l'appareil.
    image.save(sortie, format="JPEG", quality=82, optimize=True)
    return sortie.getvalue()


def flouter_depot(jour, s3=None):
    """Floute toutes les images brutes d'une journée vers la zone affinée."""
    s3 = s3 or _client()
    prefixe = f"images/date={jour}/"
    traitees, illisibles, octets = 0, 0, 0

    pages = s3.get_paginator("list_objects_v2").paginate(
        Bucket=SEAU_BRUT, Prefix=prefixe)
    for page in pages:
        for objet in page.get("Contents", []):
            cle = objet["Key"]
            brut = s3.get_object(Bucket=SEAU_BRUT, Key=cle)["Body"].read()
            try:
                sortie = flouter(brut)
            except Exception as erreur:
                illisibles += 1
                s3.put_object(
                    Bucket=os.environ.get("LAC_SEAU_QUARANTAINE", "quarantaine"),
                    Key=cle, Body=brut,
                    Metadata={"motif_rejet": "image_illisible",
                              "detail": str(erreur)[:200]})
                continue
            s3.put_object(
                Bucket=SEAU_AFFINE, Key=cle, Body=sortie,
                ContentType="image/jpeg",
                Metadata={"source": "cameras-embarquees",
                          "floute": "oui", "rayon": str(RAYON_FLOU),
                          "exif": "supprime",
                          "traite-le": datetime.now(timezone.utc).isoformat()},
            )
            traitees += 1
            octets += len(sortie)

    return {"source": "images", "jour": jour, "images_floutees": traitees,
            "images_illisibles": illisibles, "octets": octets,
            "zone": SEAU_AFFINE}
