"""
Test de l'API Hub'Eau - Qualité de l'eau potable
Projet Wild Data Hub - Eau du robinet en Aquitaine

Objectif : vérifier que l'API répond, voir les champs disponibles
et compter les analyses récentes par département.

Installation : pip install requests pandas
Lancement   : python test_api_hubeau_eau_potable.py
"""

import json
from datetime import date, timedelta

import pandas as pd
import requests

URL = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis"

# Ancienne région Aquitaine (5 départements)
DEPARTEMENTS = {
    "24": "Dordogne",
    "33": "Gironde",
    "40": "Landes",
    "47": "Lot-et-Garonne",
    "64": "Pyrénées-Atlantiques",
}

# On teste sur les 90 derniers jours pour rester léger
DATE_MIN = (date.today() - timedelta(days=90)).isoformat()


def recuperer_resultats(code_departement: str, date_min: str, taille_page: int = 1000) -> list[dict]:
    """Récupère toutes les analyses d'un département depuis date_min (pagination incluse)."""
    params = {
        "code_departement": code_departement,
        "date_min_prelevement": date_min,
        "size": taille_page,
    }
    lignes = []
    url = URL
    while url:
        reponse = requests.get(url, params=params, timeout=60)
        reponse.raise_for_status()
        contenu = reponse.json()
        lignes.extend(contenu.get("data", []))
        # Hub'Eau renvoie l'URL de la page suivante dans "next" (déjà avec les paramètres)
        url = contenu.get("next")
        params = None
    return lignes


def main() -> None:
    tous = []
    for code, nom in DEPARTEMENTS.items():
        lignes = recuperer_resultats(code, DATE_MIN)
        print(f"{nom} ({code}) : {len(lignes)} résultats d'analyse depuis le {DATE_MIN}")
        tous.extend(lignes)

    if not tous:
        print("Aucune donnée reçue : vérifier les paramètres ou l'état de l'API (hubeau.eaufrance.fr/status).")
        return

    # Sauvegarde du JSON brut (c'est ce qui ira plus tard dans la zone raw de BigQuery)
    with open("echantillon_eau_potable_aquitaine.json", "w", encoding="utf-8") as f:
        json.dump(tous, f, ensure_ascii=False, indent=2)

    df = pd.DataFrame(tous)
    print("\nColonnes disponibles :")
    print(list(df.columns))

    colonnes_utiles = [
        "code_departement", "nom_commune", "date_prelevement",
        "libelle_parametre", "resultat_numerique", "libelle_unite",
        "conclusion_conformite_prelevement",
        "conformite_limites_bact_prelevement", "conformite_limites_pc_prelevement",
    ]
    print("\nAperçu :")
    print(df[[c for c in colonnes_utiles if c in df.columns]].head(10).to_string())

    if "code_prelevement" in df.columns:
        print(f"\nNombre de prélèvements distincts : {df['code_prelevement'].nunique()}")
    if "libelle_parametre" in df.columns:
        print("\nParamètres les plus analysés :")
        print(df["libelle_parametre"].value_counts().head(15).to_string())


if __name__ == "__main__":
    main()
