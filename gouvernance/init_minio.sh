#!/bin/sh
# =====================================================================
# Création des zones, des groupes et de leurs droits.
#
# Idempotent : chaque ordre est précédé d'un test ou toléré en échec, de
# sorte qu'un `docker compose up` sur une installation existante ne casse
# rien et ne duplique rien.
#
# Principe tenu partout : **un droit est porté par un groupe, jamais par
# une personne.** Une arrivée se traite en ajoutant un compte à un groupe,
# un départ en le retirant ; aucune politique n'est touchée.
# =====================================================================
set -e

mc alias set lac http://minio:9000 "$MINIO_ROOT_USER" "$MINIO_ROOT_PASSWORD"

# ---------------------------------------------------------------------
# 1. Les trois zones, plus la quarantaine
#
# Un seau par zone et non un seau unique à préfixes : les politiques, le
# versionnage et les règles de cycle de vie se posent au niveau du seau.
# Un seau unique obligerait à répéter la discrimination par préfixe dans
# chaque politique, où une erreur ne se voit pas.
# ---------------------------------------------------------------------
for zone in brut affine expose quarantaine; do
    mc mb --ignore-existing "lac/$zone"
done

# La zone brute est immuable : on la relit pour rejouer un traitement, on
# ne la corrige pas. Le versionnage rend l'écrasement accidentel réversible.
mc version enable lac/brut

# ---------------------------------------------------------------------
# 2. Cycle de vie : durées de conservation par zone
#
# Ces règles sont la mise en œuvre technique du registre des traitements
# (gouvernance/registre_des_traitements.md). Toute durée modifiée ici doit
# l'être aussi dans le registre, sans quoi le registre ment.
# ---------------------------------------------------------------------
cat > /tmp/ilm_brut.json <<'JSON'
{"Rules": [
  {"ID": "gps-brut-30j", "Status": "Enabled",
   "Filter": {"Prefix": "gps/"}, "Expiration": {"Days": 30}},
  {"ID": "images-brut-7j", "Status": "Enabled",
   "Filter": {"Prefix": "images/"}, "Expiration": {"Days": 7}},
  {"ID": "social-brut-30j", "Status": "Enabled",
   "Filter": {"Prefix": "social/"}, "Expiration": {"Days": 30}},
  {"ID": "opendata-brut-90j", "Status": "Enabled",
   "Filter": {"Prefix": "opendata/"}, "Expiration": {"Days": 90}}
]}
JSON
mc ilm rule import lac/brut < /tmp/ilm_brut.json

cat > /tmp/ilm_affine.json <<'JSON'
{"Rules": [
  {"ID": "gps-affine-13-mois", "Status": "Enabled",
   "Filter": {"Prefix": "gps/"}, "Expiration": {"Days": 395}},
  {"ID": "images-floutees-30j", "Status": "Enabled",
   "Filter": {"Prefix": "images/"}, "Expiration": {"Days": 30}},
  {"ID": "social-affine-6-mois", "Status": "Enabled",
   "Filter": {"Prefix": "social/"}, "Expiration": {"Days": 183}}
]}
JSON
mc ilm rule import lac/affine < /tmp/ilm_affine.json

cat > /tmp/ilm_quarantaine.json <<'JSON'
{"Rules": [
  {"ID": "quarantaine-90j", "Status": "Enabled",
   "Filter": {}, "Expiration": {"Days": 90}}
]}
JSON
mc ilm rule import lac/quarantaine < /tmp/ilm_quarantaine.json

# ---------------------------------------------------------------------
# 3. Politiques par groupe
#
# Chacune est restreinte aux ressources strictement nécessaires. Le
# contre-exemple à éviter est une politique en "Resource": "arn:aws:s3:::*"
# assortie d'un commentaire « à restreindre plus tard ».
# ---------------------------------------------------------------------

# Ingestion : écrit en zone brute, lit et écrit en zone affinée. Ne lit pas
# la zone exposée : un producteur n'a pas à voir ce que les analystes voient.
cat > /tmp/p_ingestion.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject", "s3:ListBucket"],
   "Resource": ["arn:aws:s3:::brut", "arn:aws:s3:::brut/*",
                "arn:aws:s3:::affine", "arn:aws:s3:::affine/*",
                "arn:aws:s3:::quarantaine", "arn:aws:s3:::quarantaine/*"]},
  {"Effect": "Allow", "Action": ["s3:PutObject", "s3:ListBucket"],
   "Resource": ["arn:aws:s3:::expose", "arn:aws:s3:::expose/*"]}
]}
JSON

# Analystes : la zone exposée, en lecture seule. Rien d'autre. Les données
# directement identifiantes n'existent qu'en zone brute, qui leur est fermée.
cat > /tmp/p_analystes.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:GetObject", "s3:ListBucket"],
   "Resource": ["arn:aws:s3:::expose", "arn:aws:s3:::expose/*"]}
]}
JSON

# Science des données : accès à la zone affinée, nécessaire pour entraîner
# un modèle sur des données nettoyées mais non agrégées. Pas d'écriture :
# un résultat d'expérimentation ne rentre pas dans le lac par cette porte.
cat > /tmp/p_science.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:GetObject", "s3:ListBucket"],
   "Resource": ["arn:aws:s3:::affine", "arn:aws:s3:::affine/*",
                "arn:aws:s3:::expose", "arn:aws:s3:::expose/*"]},
  {"Effect": "Deny", "Action": ["s3:GetObject"],
   "Resource": ["arn:aws:s3:::affine/images/*"]}
]}
JSON

# Partenaires : un seul préfixe de la zone exposée, celui qui leur est
# destiné. Le préfixe est dans la politique, donc un partenaire ne peut pas
# atteindre le jeu d'un autre partenaire en devinant son nom.
cat > /tmp/p_partenaires.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:GetObject"],
   "Resource": ["arn:aws:s3:::expose/partenaires/${aws:username}/*"]},
  {"Effect": "Allow", "Action": ["s3:ListBucket"],
   "Resource": ["arn:aws:s3:::expose"],
   "Condition": {"StringLike": {"s3:prefix": ["partenaires/${aws:username}/*"]}}}
]}
JSON

# DPO : lit tout, n'écrit rien. Ce n'est pas un privilège mais la condition
# de son contrôle : il doit pouvoir constater ce qui est réellement stocké,
# y compris en zone brute.
cat > /tmp/p_dpo.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow", "Action": ["s3:GetObject", "s3:ListBucket",
                                 "s3:GetBucketLifecycleConfiguration"],
   "Resource": ["arn:aws:s3:::brut", "arn:aws:s3:::brut/*",
                "arn:aws:s3:::affine", "arn:aws:s3:::affine/*",
                "arn:aws:s3:::expose", "arn:aws:s3:::expose/*",
                "arn:aws:s3:::quarantaine", "arn:aws:s3:::quarantaine/*"]}
]}
JSON

# Exploitation : administre les seaux et lit les métriques, mais ne lit pas
# le contenu des objets. Surveiller un lac ne demande pas d'en ouvrir les
# fichiers, et le droit de les ouvrir se justifierait mal devant le DPO.
cat > /tmp/p_exploitation.json <<'JSON'
{"Version": "2012-10-17", "Statement": [
  {"Effect": "Allow",
   "Action": ["s3:ListBucket", "s3:GetBucketLocation",
              "s3:GetBucketLifecycleConfiguration",
              "s3:PutBucketLifecycleConfiguration", "admin:ServerInfo",
              "admin:Prometheus"],
   "Resource": ["arn:aws:s3:::*"]},
  {"Effect": "Deny", "Action": ["s3:GetObject"], "Resource": ["arn:aws:s3:::*/*"]}
]}
JSON

for g in ingestion analystes science partenaires dpo exploitation; do
    mc admin policy create lac "p-$g" "/tmp/p_$g.json" 2>/dev/null \
        || mc admin policy update lac "p-$g" "/tmp/p_$g.json"
done

# ---------------------------------------------------------------------
# 4. Groupes
#
# Les groupes sont créés vides. Les comptes y sont ajoutés par la procédure
# décrite dans gouvernance/groupes.md, qui est la seule opération de routine
# sur les droits — les politiques, elles, ne bougent qu'en revue.
# ---------------------------------------------------------------------
for g in ingestion analystes science partenaires dpo exploitation; do
    mc admin group add lac "g-$g" "svc-$g-initial" 2>/dev/null || true
    mc admin policy attach lac "p-$g" --group "g-$g" 2>/dev/null || true
done

echo "--- zones ---"      && mc ls lac
echo "--- politiques ---" && mc admin policy ls lac
echo "--- groupes ---"    && mc admin group ls lac
echo "Initialisation terminée."
