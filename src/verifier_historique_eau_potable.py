"""
Vérifie la profondeur d'historique de l'API Hub'Eau - Qualité de l'eau potable,
année par année et département par département (ancienne région Aquitaine).

Astuce : on demande une seule ligne par requête (size=1) et on lit le champ
"count" de la réponse, qui donne le nombre total de résultats. C'est rapide
et ça ne télécharge presque rien.

Installation : pip install requests pandas
Lancement   : python verifier_historique_eau_potable.py
"""

import time
from datetime import date

import pandas as pd
import requests

URL = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis"

DEPARTEMENTS = {
    "24": "Dordogne",
    "33": "Gironde",
    "40": "Landes",
    "47": "Lot-et-Garonne",
    "64": "Pyrénées-Atlantiques",
}

ANNEE_DEBUT = 2010  # on part volontairement avant 2016 pour voir où l'historique commence
ANNEE_FIN = date.today().year
LIMITE_API = 20_000  # au-delà, une requête unique ne suffit pas


def compter_resultats(code_departement: str, annee: int) -> int | None:
    """Renvoie le nombre de résultats d'analyse pour un département et une année."""
    params = {
        "code_departement": code_departement,
        "date_min_prelevement": f"{annee}-01-01",
        "date_max_prelevement": f"{annee}-12-31",
        "size": 1,
    }
    try:
        reponse = requests.get(URL, params=params, timeout=60)
        if reponse.status_code >= 400:
            # L'API explique la plupart de ses refus dans le corps de la réponse
            print(f"  Erreur {reponse.status_code} pour {code_departement} en {annee} : {reponse.text[:300]}")
            return None
        return reponse.json().get("count", 0)
    except requests.RequestException as erreur:
        print(f"  Erreur réseau pour {code_departement} en {annee} : {erreur}")
        return None


def main() -> None:
    # Requête de contrôle : si elle échoue, inutile d'enchaîner 85 requêtes en erreur
    if compter_resultats("33", ANNEE_FIN - 1) is None:
        print("La requête de contrôle a échoué : voir le message de l'API ci-dessus.")
        return

    lignes = []
    for annee in range(ANNEE_DEBUT, ANNEE_FIN + 1):
        ligne = {"annee": annee}
        for code, nom in DEPARTEMENTS.items():
            ligne[nom] = compter_resultats(code, annee)
            time.sleep(0.2)  # petite pause par politesse envers l'API
        lignes.append(ligne)
        print(f"{annee} vérifiée")

    df = pd.DataFrame(lignes).set_index("annee")
    df = df.apply(pd.to_numeric, errors="coerce")  # None devient NaN, sans avertissement pandas
    df["Total"] = df.sum(axis=1, numeric_only=True).astype(int)

    print("\nNombre de résultats d'analyse par année :\n")
    print(df.to_string())

    # Première année avec des données, par département
    print("\nPremière année disponible :")
    for nom in DEPARTEMENTS.values():
        annees = df.index[df[nom].fillna(0) > 0]
        print(f"  {nom} : {annees.min() if len(annees) else 'aucune donnée'}")

    # Années où une requête annuelle dépasserait la limite de l'API
    print(f"\nAnnées qui dépassent {LIMITE_API} résultats (collecte à découper par mois) :")
    for nom in DEPARTEMENTS.values():
        trop = df.index[df[nom].fillna(0) > LIMITE_API].tolist()
        print(f"  {nom} : {trop if trop else 'aucune'}")

    df.to_csv("profondeur_historique_eau_potable.csv", encoding="utf-8")
    print("\nTableau enregistré dans profondeur_historique_eau_potable.csv")


if __name__ == "__main__":
    main()
