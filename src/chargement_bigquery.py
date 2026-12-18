"""
Chargement des fichiers JSON Hub'Eau dans la zone raw de BigQuery, sans doublons.

Ce que fait le script :
1. lit tous les fichiers JSON produits par collecte_hubeau.py (data/raw/...) ;
2. calcule pour chaque ligne un hash (empreinte MD5) des 4 colonnes clés :
   code_prelevement + code_parametre + code_unite + code_lieu_analyse ;
3. récupère les hash déjà présents dans BigQuery ;
4. n'envoie que les lignes dont le hash est nouveau (WRITE_APPEND).

On peut donc le relancer autant de fois qu'on veut : il n'ajoute jamais deux fois
la même ligne. Il ajoute trois colonnes techniques, préfixées par « _ » :
_hash, _fichier_source et _date_chargement.

Le hash est calculé exactement comme resultat_id dans le modèle dbt de staging
(MD5 en hexadécimal des 4 colonnes séparées par « | »), pour que les deux concordent.

Configuration (.env) : GCP_PROJECT_ID, BIGQUERY_DATASET_RAW, GOOGLE_APPLICATION_CREDENTIALS,
HUBEAU_DOSSIER_SORTIE, et en option BIGQUERY_TABLE_RAW (« hubeau_resultats » par défaut)
et BIGQUERY_LOCATION (« EU » par défaut). Le dataset est créé s'il n'existe pas.

Lancement : uv run python src/chargement_bigquery.py
"""

import hashlib
import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv
from google.api_core.exceptions import NotFound
from google.cloud import bigquery

RACINE = Path(__file__).resolve().parent.parent
COLONNES_CLES = ["code_prelevement", "code_parametre", "code_unite", "code_lieu_analyse"]
TAILLE_LOT = 100_000   # lignes envoyées par job de chargement

log = logging.getLogger("chargement_bigquery")

# Schéma explicite de la table raw.
# On ne laisse pas BigQuery le deviner : la détection automatique pourrait
# transformer des codes comme « 02400138708 » en nombres (perte du zéro de tête),
# et une colonne toujours vide (libelle_parametre_web) ferait échouer le chargement.
SCHEMA = [
    bigquery.SchemaField("code_departement", "STRING"),
    bigquery.SchemaField("nom_departement", "STRING"),
    bigquery.SchemaField("code_prelevement", "STRING"),
    bigquery.SchemaField("code_parametre", "STRING"),
    bigquery.SchemaField("code_parametre_se", "STRING"),
    bigquery.SchemaField("code_parametre_cas", "STRING"),
    bigquery.SchemaField("libelle_parametre", "STRING"),
    bigquery.SchemaField("libelle_parametre_maj", "STRING"),
    bigquery.SchemaField("libelle_parametre_web", "STRING"),
    bigquery.SchemaField("code_type_parametre", "STRING"),
    bigquery.SchemaField("code_lieu_analyse", "STRING"),
    bigquery.SchemaField("resultat_alphanumerique", "STRING"),
    bigquery.SchemaField("resultat_numerique", "FLOAT64"),
    bigquery.SchemaField("libelle_unite", "STRING"),
    bigquery.SchemaField("code_unite", "STRING"),
    bigquery.SchemaField("limite_qualite_parametre", "STRING"),
    bigquery.SchemaField("reference_qualite_parametre", "STRING"),
    bigquery.SchemaField("code_commune", "STRING"),
    bigquery.SchemaField("nom_commune", "STRING"),
    bigquery.SchemaField("nom_uge", "STRING"),
    bigquery.SchemaField("nom_distributeur", "STRING"),
    bigquery.SchemaField("nom_moa", "STRING"),
    bigquery.SchemaField("date_prelevement", "TIMESTAMP"),
    bigquery.SchemaField("conclusion_conformite_prelevement", "STRING"),
    bigquery.SchemaField("conformite_limites_bact_prelevement", "STRING"),
    bigquery.SchemaField("conformite_limites_pc_prelevement", "STRING"),
    bigquery.SchemaField("conformite_references_bact_prelevement", "STRING"),
    bigquery.SchemaField("conformite_references_pc_prelevement", "STRING"),
    bigquery.SchemaField("reference_analyse", "STRING"),
    bigquery.SchemaField("code_installation_amont", "STRING"),
    bigquery.SchemaField("nom_installation_amont", "STRING"),
    bigquery.SchemaField("reseaux", "RECORD", mode="REPEATED", fields=[
        bigquery.SchemaField("code", "STRING"),
        bigquery.SchemaField("nom", "STRING"),
        bigquery.SchemaField("debit", "STRING"),
    ]),
    # Colonnes techniques ajoutées par ce script
    bigquery.SchemaField("_hash", "STRING", mode="REQUIRED"),
    bigquery.SchemaField("_fichier_source", "STRING"),
    bigquery.SchemaField("_date_chargement", "TIMESTAMP"),
]
COLONNES_CONNUES = {champ.name for champ in SCHEMA}


def calculer_hash(ligne: dict) -> str:
    """Empreinte MD5 des 4 colonnes clés (une valeur vide compte comme une chaîne vide)."""
    texte = "|".join("" if ligne.get(c) is None else str(ligne[c]) for c in COLONNES_CLES)
    return hashlib.md5(texte.encode("utf-8")).hexdigest()


def preparer_table(client: bigquery.Client, table_id: str) -> None:
    """Crée la table si elle n'existe pas : partitionnée par mois de prélèvement, triée par commune."""
    try:
        client.get_table(table_id)
        return
    except NotFound:
        pass
    table = bigquery.Table(table_id, schema=SCHEMA)
    table.time_partitioning = bigquery.TimePartitioning(
        type_=bigquery.TimePartitioningType.MONTH, field="date_prelevement")
    table.clustering_fields = ["code_departement", "code_commune"]
    table.description = "Résultats bruts du contrôle sanitaire de l'eau potable (API Hub'Eau)"
    client.create_table(table)
    log.info("Table créée : %s", table_id)


def hash_existants(client: bigquery.Client, table_id: str) -> set[str]:
    """Liste des hash déjà chargés dans BigQuery."""
    requete = f"SELECT DISTINCT _hash FROM `{table_id}`"
    return {ligne["_hash"] for ligne in client.query(requete).result()}


def envoyer(client: bigquery.Client, table_id: str, lignes: list[dict]) -> None:
    """Envoie un lot de lignes. Un job de chargement est atomique : tout passe, ou rien."""
    config = bigquery.LoadJobConfig(
        schema=SCHEMA,
        write_disposition=bigquery.WriteDisposition.WRITE_APPEND,
        source_format=bigquery.SourceFormat.NEWLINE_DELIMITED_JSON,
    )
    job = client.load_table_from_json(lignes, table_id, job_config=config)
    job.result()  # attend la fin du job et lève une erreur en cas d'échec
    log.info("Lot de %s lignes chargé", len(lignes))


def main() -> None:
    load_dotenv(RACINE / ".env")
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(RACINE / "logs" / "chargement_bigquery.log", encoding="utf-8")],
    )

    projet = os.environ["GCP_PROJECT_ID"]
    dataset = os.getenv("BIGQUERY_DATASET_RAW", "raw")
    table_id = f"{projet}.{dataset}.{os.getenv('BIGQUERY_TABLE_RAW', 'hubeau_resultats')}"
    dossier = RACINE / os.getenv("HUBEAU_DOSSIER_SORTIE", "data/raw/hubeau_eau_potable")

    client = bigquery.Client(project=projet)
    # Crée le dataset s'il n'existe pas encore (région EU, comme le profil dbt)
    ds = bigquery.Dataset(f"{projet}.{dataset}")
    ds.location = os.getenv("BIGQUERY_LOCATION", "EU")
    client.create_dataset(ds, exists_ok=True)
    preparer_table(client, table_id)

    deja_charges = hash_existants(client, table_id)
    log.info("%s lignes déjà présentes dans %s", len(deja_charges), table_id)

    fichiers = sorted(dossier.glob("dep=*/*.json"))
    log.info("%s fichiers JSON à examiner dans %s", len(fichiers), dossier)

    maintenant = datetime.now(timezone.utc).isoformat()
    lot: list[dict] = []
    total_lu, total_nouveau, colonnes_inconnues = 0, 0, set()

    for fichier in fichiers:
        with open(fichier, encoding="utf-8") as f:
            lignes = json.load(f)
        total_lu += len(lignes)
        for ligne in lignes:
            empreinte = calculer_hash(ligne)
            if empreinte in deja_charges:
                continue  # déjà dans BigQuery, ou déjà vue dans un autre fichier
            deja_charges.add(empreinte)
            colonnes_inconnues |= set(ligne) - COLONNES_CONNUES
            ligne = {k: v for k, v in ligne.items() if k in COLONNES_CONNUES}
            ligne["_hash"] = empreinte
            ligne["_fichier_source"] = f"{fichier.parent.name}/{fichier.name}"
            ligne["_date_chargement"] = maintenant
            lot.append(ligne)
            if len(lot) >= TAILLE_LOT:
                envoyer(client, table_id, lot)
                total_nouveau += len(lot)
                lot = []

    if lot:
        envoyer(client, table_id, lot)
        total_nouveau += len(lot)

    if colonnes_inconnues:
        log.warning("Colonnes ignorées (absentes du schéma, nouvelles dans l'API ?) : %s",
                    sorted(colonnes_inconnues))
    log.info("Terminé : %s lignes lues, %s nouvelles lignes chargées, "
             "%s lignes ignorées (déjà dans BigQuery ou en double)",
             total_lu, total_nouveau, total_lu - total_nouveau)


if __name__ == "__main__":
    main()
