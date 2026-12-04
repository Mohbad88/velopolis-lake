"""Publication des métadonnées au catalogue, après chaque alimentation.

Le catalogue est alimenté par la chaîne et non à la main : une fiche saisie
manuellement est juste le jour où elle est écrite et fausse le mois suivant.
Ce qui est poussé est ce que la chaîne sait de source sûre — l'origine, la
fraîcheur, le volume, la zone, la durée de conservation et le groupe qui a
le droit de lire. Le reste (description métier, propriétaire) est saisi dans
le catalogue par les équipes et n'est jamais écrasé par ce script.
"""
import os

import requests

CATALOGUE = os.environ.get("CATALOGUE_URL", "http://openmetadata:8585/api/v1")
JETON = os.environ.get("CATALOGUE_JETON", "")
SERVICE = "velopolis-lake"
DELAI = (5, 30)

# Durée de conservation et lecteur autorisé, par source. Ces deux valeurs
# viennent du registre des traitements ; les publier au catalogue les met
# sous les yeux de qui consulte le jeu, au lieu de les laisser dans un
# document que personne n'ouvre.
REGIME = {
    "gps":      {"conservation_jours": 395, "groupe_lecteur": "g-science"},
    "images":   {"conservation_jours": 30,  "groupe_lecteur": "g-dpo"},
    "social":   {"conservation_jours": 183, "groupe_lecteur": "g-analystes"},
    "opendata": {"conservation_jours": 90,  "groupe_lecteur": "g-analystes"},
}


def publier(resultats, url=CATALOGUE, jeton=JETON):
    """Crée ou met à jour une fiche par source alimentée. Idempotent."""
    session = requests.Session()
    if jeton:
        session.headers["Authorization"] = f"Bearer {jeton}"
    session.headers["Content-Type"] = "application/json"

    publiees, erreurs = [], []
    for resultat in resultats:
        if not resultat:
            continue
        source = resultat["source"]
        regime = REGIME.get(source, {})
        fiche = {
            "name": f"{source}_{resultat.get('zone', 'affine')}",
            "displayName": f"{source} — zone {resultat.get('zone', 'affine')}",
            "service": SERVICE,
            "sourceUrl": f"s3://{resultat.get('zone')}/{source}/",
            "extension": {
                "derniereAlimentation": resultat.get("jour"),
                "lignesRetenues": resultat.get("lignes_retenues", 0),
                "lignesRejetees": resultat.get("lignes_rejetees", 0),
                "objets": len(resultat.get("objets", [])),
                "conservationJours": regime.get("conservation_jours"),
                "groupeLecteur": regime.get("groupe_lecteur"),
                "methodeAlimentation": {
                    "gps": "flux continu puis compactage quotidien",
                    "images": "lot sur dépôt, floutage à l'ingestion",
                    "social": "flux à faible débit, collecte bornée au registre",
                    "opendata": "lot, instantané complet daté",
                }.get(source),
            },
        }
        try:
            reponse = session.put(f"{url}/tables", json=fiche, timeout=DELAI)
            reponse.raise_for_status()
            publiees.append(fiche["name"])
        except Exception as erreur:
            # L'échec du catalogue ne doit pas faire échouer l'alimentation :
            # un jeu présent et non catalogué vaut mieux qu'un jeu absent.
            erreurs.append(f"{source}: {erreur}")

    return {"fiches_publiees": publiees, "erreurs": erreurs}
