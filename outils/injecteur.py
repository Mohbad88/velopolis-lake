"""Injecteur de flux GPS — pour la recette, pas pour la production.

Produit un flux réaliste sur le sujet `gps-haute-frequence`, au rythme réel
d'un relevé par véhicule toutes les 15 secondes. Sert à vérifier la chaîne
de bout en bout avant de brancher les vrais boîtiers.

Deux réalismes qu'un injecteur naïf n'a pas, et qui changent ce que la
chaîne voit : chaque boîtier a son propre décalage d'horloge, et l'ordre
d'arrivée au courtier est brassé à chaque tour. Sans eux, les tranches
écrites se compriment bien mieux qu'elles ne le feront en vrai, et le
dimensionnement du stockage serait faux.

    python injecteur.py --minutes 5
    python injecteur.py --minutes 1 --vehicules 300 --acceleration 10
"""
import argparse
import json
import os
import random
import time
from datetime import datetime, timedelta, timezone

from kafka import KafkaProducer

LAT0, LAT1 = 47.70, 48.10
LON0, LON1 = 1.65, 2.15
TYPES = ["velo", "velo", "velo", "trottinette", "trottinette", "scooter"]
STATUTS = ["en_location", "disponible", "disponible", "maintenance", "hors_service"]


def flotte(n, graine=37638):
    alea = random.Random(graine)
    return [{
        "id": f"VP-{alea.choice('BTS')}-{i:05d}",
        "lat": alea.uniform(LAT0, LAT1),
        "lon": alea.uniform(LON0, LON1),
        "bat": alea.randint(20, 100),
        "type": alea.choice(TYPES),
        "statut": alea.choice(STATUTS),
        "offset": alea.uniform(-7.0, 7.0),      # décalage d'horloge du boîtier
    } for i in range(n)]


def principal():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument("--minutes", type=float, default=5)
    arg.add_argument("--vehicules", type=int, default=3000)
    arg.add_argument("--pas", type=int, default=15, help="secondes entre relevés")
    arg.add_argument("--acceleration", type=float, default=1.0,
                     help="1 = temps réel ; 10 = dix fois plus vite")
    arg.add_argument("--courtier",
                     default=os.environ.get("KAFKA_BROKERS", "redpanda:29092"))
    arg.add_argument("--sujet",
                     default=os.environ.get("KAFKA_TOPIC", "gps-haute-frequence"))
    opt = arg.parse_args()

    producteur = KafkaProducer(
        bootstrap_servers=opt.courtier.split(","),
        value_serializer=lambda v: json.dumps(v, separators=(",", ":"),
                                              ensure_ascii=False).encode(),
        # La clé est l'identifiant du véhicule : les relevés d'un même
        # véhicule tombent donc toujours dans la même partition et gardent
        # leur ordre, ce dont le compactage a besoin.
        key_serializer=lambda k: k.encode(),
        linger_ms=50, batch_size=65536, compression_type="gzip",
    )

    vehicules = flotte(opt.vehicules)
    alea = random.Random(1)
    tours = max(1, int(opt.minutes * 60 / opt.pas))
    envoyes = 0
    depart = time.monotonic()

    for tour in range(tours):
        base = datetime.now(timezone.utc)
        ordre = vehicules[:]
        alea.shuffle(ordre)                     # ordre d'arrivée non déterministe
        for v in ordre:
            en_route = v["statut"] == "en_location"
            if en_route:
                v["lat"] += alea.gauss(0, 0.00012)
                v["lon"] += alea.gauss(0, 0.00012)
                if alea.random() < 0.0005:
                    v["bat"] = max(0, v["bat"] - 1)
            horo = base + timedelta(seconds=v["offset"] + alea.uniform(-0.4, 0.4))
            producteur.send(opt.sujet, key=v["id"], value={
                "vehicule_id": v["id"],
                "horodatage": horo.isoformat(sep=" ", timespec="milliseconds"),
                "latitude": round(v["lat"], 6),
                "longitude": round(v["lon"], 6),
                "vitesse_kmh": round(alea.uniform(0, 24), 1) if en_route else 0.0,
                "batterie_pct": v["bat"],
                "statut": v["statut"],
                "precision_m": alea.choice([3, 4, 5, 6, 8, 12, 25]),
                "type_vehicule": v["type"],
            })
            envoyes += 1

        producteur.flush()
        print(f"tour {tour + 1}/{tours} — {envoyes} relevés envoyés", flush=True)

        # Attendre le tour suivant, sauf si l'envoi a déjà pris plus longtemps
        # que le pas : dans ce cas l'injecteur est le goulot, pas le lac.
        attendu = (tour + 1) * opt.pas / opt.acceleration
        reste = attendu - (time.monotonic() - depart)
        if reste > 0:
            time.sleep(reste)

    producteur.close()
    duree = time.monotonic() - depart
    print(f"Terminé : {envoyes} relevés en {duree:.0f} s "
          f"({envoyes / duree:.0f} msg/s)")


if __name__ == "__main__":
    principal()
