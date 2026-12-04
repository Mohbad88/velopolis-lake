"""Volumétrie du flux GPS haute fréquence de la flotte étendue.

Le dossier ne donne qu'un seul chiffre : une remontée toutes les 15 secondes
par véhicule, pour environ 3 000 véhicules. Tout le reste du dimensionnement
en découle, donc le coût d'un relevé en octets ne doit pas être supposé.

On génère une heure de flux, puis on mesure quatre encodages :

  * JSON Lines brut      — ce que produit le courtier de messages
  * CSV brut             — référence de lisibilité
  * CSV + gzip           — compression ligne à ligne, naïve
  * colonnes + LZMA      — une colonne = un bloc compressé

Le dernier approche le comportement d'un fichier Parquet : la compression y
porte sur des colonnes homogènes et non sur des lignes hétérogènes. Un Parquet
réel ferait mieux, grâce au dictionnaire sur les colonnes à faible cardinalité
et au delta-encoding sur l'horodatage, tous deux absents ici. La mesure est
donc une borne haute de la taille.

Deux réalismes que la première version du script n'avait pas, et qui
changeaient le résultat d'un facteur 10 :

  * **Décalage d'horloge par boîtier.** Les 3 000 véhicules ne remontent pas
    à la même milliseconde ; chacun a son propre décalage. Des horodatages
    tous identiques se compriment à zéro et ce zéro n'existe pas en vrai.
  * **Ordre d'arrivée non déterministe.** Le courtier reçoit les véhicules
    dans un ordre qui change à chaque tour. Un ordre cyclique parfait crée un
    motif que LZMA exploite et qu'aucun flux réel n'offre.

On mesure donc l'encodage colonnaire deux fois : dans l'ordre d'arrivée, qui
est ce que la couche temps réel écrit, et trié par (véhicule, horodatage),
qui est ce que le travail de compactage écrit. L'écart entre les deux est le
gain propre au compactage.
"""
import gzip
import io
import json
import lzma
import random
from datetime import datetime, timedelta

random.seed(37638)

VEHICULES = 3000
PAS_S = 15
DUREE_H = 1

# Emprise de l'agglomération, reprise du bloc 3.
LAT0, LAT1 = 47.70, 48.10
LON0, LON1 = 1.65, 2.15

TYPES = ["velo", "velo", "velo", "trottinette", "trottinette", "scooter"]
STATUTS = ["en_location", "disponible", "disponible", "maintenance", "hors_service"]

NOMS = ("vehicule_id horodatage latitude longitude vitesse_kmh "
        "batterie_pct statut precision_m type_vehicule").split()

debut = datetime(2026, 10, 15, 8, 0, 0)

# --- génération ------------------------------------------------------------
flotte = []
for i in range(VEHICULES):
    flotte.append({
        "id": f"VP-{random.choice('BTS')}-{i:05d}",
        "lat": random.uniform(LAT0, LAT1),
        "lon": random.uniform(LON0, LON1),
        "bat": random.randint(20, 100),
        "type": random.choice(TYPES),
        "statut": random.choice(STATUTS),
        # Décalage d'horloge propre au boîtier, constant dans le temps.
        "offset": random.uniform(-7.0, 7.0),
    })

releves = []
pas = 3600 // PAS_S
for t in range(pas * DUREE_H):
    base = debut + timedelta(seconds=t * PAS_S)
    ordre = flotte[:]
    random.shuffle(ordre)            # ordre d'arrivée au courtier
    for v in ordre:
        en_route = v["statut"] == "en_location"
        if en_route:
            v["lat"] += random.gauss(0, 0.00012)
            v["lon"] += random.gauss(0, 0.00012)
            if random.random() < 0.0005:
                v["bat"] = max(0, v["bat"] - 1)
        horo = base + timedelta(seconds=v["offset"] + random.uniform(-0.4, 0.4))
        releves.append((
            v["id"],
            horo.isoformat(sep=" ", timespec="milliseconds"),
            round(v["lat"], 6),
            round(v["lon"], 6),
            round(random.uniform(0, 24), 1) if en_route else 0.0,
            v["bat"],
            v["statut"],
            random.choice([3, 4, 5, 6, 8, 12, 25]),
            v["type"],
        ))

lignes = len(releves)

# --- encodages -------------------------------------------------------------
tampon = io.StringIO()
for r in releves:
    tampon.write(json.dumps(dict(zip(NOMS, r)),
                            separators=(",", ":"), ensure_ascii=False) + "\n")
jsonl = tampon.getvalue().encode()

tampon = io.StringIO()
tampon.write(",".join(NOMS) + "\n")
for r in releves:
    tampon.write(",".join(str(x) for x in r) + "\n")
csv = tampon.getvalue().encode()

csv_gz = gzip.compress(csv, 6)

FILTRES = [{"id": lzma.FILTER_LZMA2, "preset": 6}]


def colonnaire(table):
    """Taille totale et détail par colonne, une colonne = un bloc compressé."""
    detail = {}
    for i, nom in enumerate(NOMS):
        brut = "\n".join(str(r[i]) for r in table).encode()
        detail[nom] = len(lzma.compress(brut, format=lzma.FORMAT_RAW,
                                        filters=FILTRES))
    return sum(detail.values()), detail


col_arrivee, detail_arrivee = colonnaire(releves)
tries = sorted(releves, key=lambda r: (r[0], r[1]))
col_trie, detail_trie = colonnaire(tries)

# --- restitution -----------------------------------------------------------
JOUR = VEHICULES * (86400 // PAS_S)
AN = JOUR * 365


def ligne(nom, octets):
    par_ligne = octets / lignes
    return (f"{nom:<30} {octets/1024/1024:>7.1f} Mo "
            f"{par_ligne:>6.1f} o/relevé "
            f"{par_ligne*JOUR/1024**3:>7.2f} Go/jour "
            f"{par_ligne*AN/1024**4:>6.2f} To/an")


esp = lambda n: f"{n:,}".replace(",", " ")

print(f"Échantillon : {esp(lignes)} relevés = {VEHICULES} véhicules x {DUREE_H} h "
      f"à 1 relevé / {PAS_S} s")
print(f"Extrapolation : {esp(JOUR)} relevés/jour, {esp(AN)} relevés/an")
print()
print(ligne("JSON Lines brut", len(jsonl)))
print(ligne("CSV brut", len(csv)))
print(ligne("CSV + gzip", len(csv_gz)))
print(ligne("colonnes + LZMA, ordre arrivée", col_arrivee))
print(ligne("colonnes + LZMA, trié", col_trie))
print()
print(f"Gain propre au compactage (tri) : x{col_arrivee/col_trie:.2f}")
print(f"Compression colonnaire triée vs JSON brut : x{len(jsonl)/col_trie:.0f}")
print()
print("Poids par colonne après tri (octets par relevé) :")
for c, o in sorted(detail_trie.items(), key=lambda kv: -kv[1]):
    print(f"  {c:<16} {o/lignes:>6.2f}   (ordre arrivée : "
          f"{detail_arrivee[c]/lignes:>6.2f})")
print()
print(f"Débit moyen : {JOUR/86400:.0f} messages/s | pic à x3 : "
      f"{3*JOUR/86400:.0f} messages/s")
print(f"Débit réseau en entrée (JSON brut) : "
      f"{len(jsonl)/lignes*JOUR/86400/1024:.0f} Kio/s moyen")
