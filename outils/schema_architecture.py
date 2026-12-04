"""Schéma d'architecture du lac — formalisme : sources, flux, zones, usages.

Volontairement pas une juxtaposition de logos : chaque bloc porte la nature
de la donnée, son volume et sa vitesse, et chaque flèche part d'un bloc pour
arriver sur un autre. Un trait qui ne relie rien n'est pas dessiné.

La hauteur de chaque bloc est calculée à partir du nombre de lignes qu'il
porte, et les blocs d'une colonne sont empilés depuis le haut : aucun texte
ne peut déborder de son cadre, et aucun cadre ne peut en recouvrir un autre.
"""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

MARINE, BLEU, GRIS = "#1F3864", "#2E5C8A", "#5A6B7D"
FOND, FOND2 = "#EEF3F9", "#F7F9FC"
AMBRE, VERT, VIOLET, BLANC = "#C2700F", "#2E7D32", "#7D4E9E", "#FFFFFF"

plt.rcParams.update({"font.family": "DejaVu Sans"})

fig, ax = plt.subplots(figsize=(13.6, 7.9))
fig.patch.set_facecolor(BLANC)
ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")

HAUT, BAS = 0.898, 0.150        # bande utile, entre les en-têtes et les bandeaux
MARGE_T, PAS_L, MARGE_B = 0.072, 0.034, 0.024


def hauteur(n):
    return MARGE_T + max(0, n - 1) * PAS_L + MARGE_B


def bloc(x, y, w, titre, lignes, couleur=MARINE, fond=BLANC, ts=9.3, ls=7.6):
    h = hauteur(len(lignes))
    ax.add_patch(FancyBboxPatch((x, y), w, h,
                 boxstyle="round,pad=0,rounding_size=0.012",
                 facecolor=fond, edgecolor=couleur, linewidth=1.6, zorder=3))
    ax.text(x + w / 2, y + h - 0.034, titre, ha="center", va="center",
            fontsize=ts, fontweight="bold", color=couleur, zorder=4)
    for i, l in enumerate(lignes):
        ax.text(x + w / 2, y + h - MARGE_T - i * PAS_L, l, ha="center",
                va="center", fontsize=ls, color=GRIS, zorder=4)
    return h


def colonne(x, w, items, ecart, **kw):
    """Empile les blocs depuis le haut et rend le centre vertical de chacun."""
    centres, y = [], HAUT
    for titre, lignes, propre in items:
        h = hauteur(len(lignes))
        y -= h
        bloc(x, y, w, titre, lignes, **{**kw, **propre})
        centres.append(y + h / 2)
        y -= ecart
    return centres


def fleche(x0, y0, x1, y1, couleur=BLEU, etiquette=None, rad=0.0, dy=0.020,
           zordre=5):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>",
                 mutation_scale=12, linewidth=1.6, color=couleur,
                 connectionstyle=f"arc3,rad={rad}", zorder=zordre))
    if etiquette:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2 + dy, etiquette, ha="center",
                va="bottom", fontsize=7.1, color=couleur, style="italic",
                zorder=6, bbox=dict(boxstyle="round,pad=0.18", facecolor=BLANC,
                                    edgecolor="none"))


# --- en-têtes de colonnes --------------------------------------------------
X_SRC, W_SRC = 0.004, 0.196
X_ACQ, W_ACQ = 0.228, 0.158
X_ZON, W_ZON = 0.436, 0.296
X_USG, W_USG = 0.760, 0.236

for titre, x, w in [("SOURCES", X_SRC, W_SRC), ("ACQUISITION", X_ACQ, W_ACQ),
                    ("ZONES DU LAC", X_ZON, W_ZON), ("USAGES", X_USG, W_USG)]:
    ax.add_patch(FancyBboxPatch((x, 0.930), w, 0.050,
                 boxstyle="round,pad=0,rounding_size=0.010",
                 facecolor=MARINE, edgecolor=MARINE, zorder=3))
    ax.text(x + w / 2, 0.955, titre, ha="center", va="center", fontsize=9.2,
            fontweight="bold", color=BLANC, zorder=4)

# --- sources ---------------------------------------------------------------
# Ordonnées pour que les flèches vers l'acquisition ne se croisent pas :
# les deux sources en flux d'abord, les deux sources en lot ensuite.
src = colonne(X_SRC, W_SRC, [
    ("GPS haute fréquence", ["non structuré → tabulaire", "17,3 M relevés/jour",
                             "200 msg/s · pic 600"], {}),
    ("Mentions sociales", ["semi-structuré · texte", "~2 000/jour (hypothèse)",
                           "continu, faible débit"], {}),
    ("Caméras embarquées", ["non structuré · image", "13,7 Gio/jour (hypothèse)",
                            "déclenchées par évènement"], {}),
    ("Données ouvertes", ["semi-structuré · JSON", "~100 Mio/jour (hypothèse)",
                          "1 instantané par jour"], {}),
], ecart=0.028, couleur=BLEU, fond=FOND2, ts=9.4)

# --- acquisition -----------------------------------------------------------
acq = colonne(X_ACQ, W_ACQ, [
    ("TEMPS RÉEL", ["Redpanda — API Kafka", "", "Tranches : 5 min",
                    "ou 200 000 lignes", "", "Livraison au moins",
                    "une fois, clé", "déterministe"],
     {"couleur": AMBRE}),
    ("LOT", ["Airflow — 4 chaînes", "quotidiennes, 03 h", "",
             "Floutage à l'ingestion", "Instantané daté", "",
             "3 reprises, délai", "exponentiel"],
     {"couleur": VERT}),
], ecart=0.075, fond=FOND2, ts=9.8)

# --- zones -----------------------------------------------------------------
zon = colonne(X_ZON, W_ZON, [
    ("ZONE BRUTE · stockage objet S3",
     ["Immuable et versionnée — reflet exact de la source",
      "GPS 30 j · images 7 j · social 30 j · ouvert 90 j",
      "Seule zone portant des données non floutées",
      "Écriture g-ingestion · lecture g-dpo seul"], {}),
    ("ZONE AFFINÉE",
     ["Triée par (véhicule, horodatage) — ×3,4 mesuré",
      "Images floutées et EXIF retiré · auteurs pseudonymisés",
      "GPS 13 mois · images 30 j · social 6 mois"], {}),
    ("ZONE EXPOSÉE",
     ["Agrégats métier, seuil de 5 observations par cellule",
      "Un préfixe dédié par partenaire"], {}),
    ("QUARANTAINE · 90 jours",
     ["Toute ligne écartée, avec son motif et son objet d'origine"],
     {"couleur": AMBRE, "fond": BLANC, "ts": 8.6, "ls": 7.4}),
], ecart=0.034, couleur=MARINE, fond=FOND, ts=9.4)

# --- usages ----------------------------------------------------------------
# Ordonnés sur la zone qui les alimente, du haut vers le bas.
usg = colonne(X_USG, W_USG, [
    ("g-dpo", ["les 4 zones, lecture seule"], {}),
    ("g-science", ["zones affinée et exposée", "sauf les images"], {}),
    ("g-analystes", ["zone exposée"], {}),
    ("g-partenaires", ["expose/partenaires/<nom>/"], {}),
    ("g-exploitation", ["métriques et administration", "Deny sur le contenu"], {}),
], ecart=0.040, couleur=BLEU, fond=FOND2, ts=9.0, ls=7.4)

# --- flux ------------------------------------------------------------------
D_SRC, G_ACQ, D_ACQ = X_SRC + W_SRC, X_ACQ, X_ACQ + W_ACQ
G_ZON, D_ZON, G_USG = X_ZON, X_ZON + W_ZON, X_USG

fleche(D_SRC, src[0], G_ACQ, acq[0] + 0.045, AMBRE)
fleche(D_SRC, src[1], G_ACQ, acq[0] - 0.045, AMBRE, rad=0.10)
fleche(D_SRC, src[2], G_ACQ, acq[1] + 0.045, VERT, rad=-0.10)
fleche(D_SRC, src[3], G_ACQ, acq[1] - 0.045, VERT)

fleche(D_ACQ, acq[0], G_ZON, zon[0] - 0.020, MARINE, "tranches", rad=0.06)
# Droite et non arc : entre les deux colonnes la droite reste dans la
# gouttière, là où un arc traverserait la zone affinée.
fleche(D_ACQ, acq[1], G_ZON, zon[0] - 0.070, MARINE, rad=0.0)
ax.text((D_ACQ + G_ZON) / 2, acq[1] - 0.030, "dépôts\ndatés", fontsize=7.1,
        color=MARINE, style="italic", ha="center", va="top", zorder=6)

fleche(X_ZON + W_ZON / 2, zon[0] - 0.100, X_ZON + W_ZON / 2, zon[1] + 0.082,
       MARINE, "compactage · tri · floutage", dy=0.006)
fleche(X_ZON + W_ZON / 2, zon[1] - 0.082, X_ZON + W_ZON / 2, zon[2] + 0.065,
       MARINE, "agrégation", dy=0.004)
# Les rejets longent la colonne par l'extérieur : les faire passer au
# travers recouvrirait la zone exposée, qui n'a rien à voir avec eux.
fleche(X_ZON + 0.018, zon[1] - 0.052, X_ZON + 0.018, zon[3] + 0.030,
       AMBRE, rad=0.0, zordre=1)
ax.text(X_ZON + 0.030, (zon[1] + zon[3]) / 2 + 0.010, "rejets",
        fontsize=7.1, color=AMBRE, style="italic", rotation=90,
        va="center", ha="center", zorder=6)

fleche(D_ZON, zon[0], G_USG, usg[0], GRIS, rad=-0.06)
fleche(D_ZON, zon[1] + 0.030, G_USG, usg[1], BLEU, rad=-0.06)
fleche(D_ZON, zon[2] + 0.020, G_USG, usg[2], BLEU, rad=-0.06)
fleche(D_ZON, zon[2] - 0.020, G_USG, usg[3], BLEU, rad=0.06)

# --- bandeaux transverses, sous les colonnes -------------------------------
for y, h, titre, couleur, fond, texte in [
    (0.072, 0.050, "CATALOGUE", VIOLET, "#F3EAF7",
     "OpenMetadata — fiches écrites par la chaîne : origine, fraîcheur, volume, "
     "durée de conservation, groupe lecteur autorisé"),
    (0.012, 0.050, "MONITORAGE", AMBRE, "#FDF3E7",
     "Prometheus · Alertmanager — espace disque, mémoire, rupture de service, "
     "retard du consommateur ; alerte vérifiée en coupant le courtier"),
]:
    ax.add_patch(FancyBboxPatch((X_SRC, y), 0.992, h,
                 boxstyle="round,pad=0,rounding_size=0.010",
                 facecolor=fond, edgecolor=couleur, linewidth=1.4, zorder=2))
    ax.text(X_SRC + 0.014, y + h / 2, titre, fontsize=8.8, fontweight="bold",
            color=couleur, va="center", zorder=4)
    ax.text(X_SRC + 0.125, y + h / 2, texte, fontsize=7.6, color=GRIS,
            va="center", zorder=4)

fig.savefig("/home/claude/e7/architecture.png", dpi=170, bbox_inches="tight",
            pad_inches=0.05, facecolor=BLANC)
print("écrit : /home/claude/e7/architecture.png")
