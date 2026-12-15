"""
Collecte des résultats du contrôle sanitaire de l'eau potable (API Hub'Eau).

Ce que fait le script :
1. découpe la période demandée en tranches (15 jours par défaut) ;
2. pour chaque département et chaque tranche, vérifie le nombre de résultats
   et redécoupe la tranche en deux si elle dépasse la limite de l'API (20 000) ;
3. récupère toutes les pages de résultats (pagination via le champ « next ») ;
4. enregistre le JSON brut, un fichier par département et par tranche,
   dans data/raw/ (c'est ce qui sera chargé dans la zone raw de BigQuery).

Reprise : une tranche déjà téléchargée n'est pas retéléchargée, sauf si elle
est récente (les données des derniers mois peuvent encore être complétées).

Configuration : fichier .env (voir .env.example), ou options en ligne de commande.

Exemples :
    python src/collecte_hubeau.py                          # utilise le .env
    python src/collecte_hubeau.py --debut 2025-01-01       # depuis le 1er janvier 2025
    python src/collecte_hubeau.py --departements 33 24     # plusieurs départements
"""

import argparse
import json
import logging
import os
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from dotenv import load_dotenv

URL_API = "https://hubeau.eaufrance.fr/api/v1/qualite_eau_potable/resultats_dis"
LIMITE_API = 20_000          # nombre maximal de résultats accessibles par requête
NB_ESSAIS = 4                # nombre de tentatives en cas d'erreur réseau ou serveur
PAUSE_ENTRE_REQUETES = 0.2   # secondes, par politesse envers l'API

RACINE = Path(__file__).resolve().parent.parent
log = logging.getLogger("collecte_hubeau")


# --------------------------------------------------------------------------
# Configuration
# --------------------------------------------------------------------------

def charger_config() -> argparse.Namespace:
    """Lit le .env puis les options de la ligne de commande (qui sont prioritaires)."""
    load_dotenv(RACINE / ".env")

    parser = argparse.ArgumentParser(description="Collecte Hub'Eau – qualité de l'eau potable")
    parser.add_argument("--departements", nargs="+",
                        default=os.getenv("HUBEAU_DEPARTEMENTS", "33").replace(",", " ").split(),
                        help="Codes des départements (ex. 33 24)")
    parser.add_argument("--debut", default=os.getenv("HUBEAU_DATE_DEBUT", "2016-01-01"),
                        help="Date de début AAAA-MM-JJ")
    parser.add_argument("--fin", default=os.getenv("HUBEAU_DATE_FIN") or date.today().isoformat(),
                        help="Date de fin AAAA-MM-JJ (incluse). Par défaut : aujourd'hui")
    parser.add_argument("--jours-par-tranche", type=int,
                        default=int(os.getenv("HUBEAU_JOURS_PAR_TRANCHE", "15")))
    parser.add_argument("--taille-page", type=int,
                        default=int(os.getenv("HUBEAU_TAILLE_PAGE", "5000")))
    parser.add_argument("--jours-a-recollecter", type=int,
                        default=int(os.getenv("HUBEAU_JOURS_A_RECOLLECTER", "120")),
                        help="Les tranches plus récentes que ce nombre de jours sont toujours retéléchargées")
    parser.add_argument("--sortie", default=os.getenv("HUBEAU_DOSSIER_SORTIE", "data/raw/hubeau_eau_potable"))
    config = parser.parse_args()

    config.debut = date.fromisoformat(config.debut)
    config.fin = date.fromisoformat(config.fin)
    config.sortie = RACINE / config.sortie
    if config.debut > config.fin:
        parser.error("La date de début est postérieure à la date de fin.")
    return config


def configurer_logs() -> None:
    dossier_logs = RACINE / "logs"
    dossier_logs.mkdir(exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)-7s %(message)s",
        handlers=[logging.StreamHandler(),
                  logging.FileHandler(dossier_logs / "collecte_hubeau.log", encoding="utf-8")],
    )


# --------------------------------------------------------------------------
# Découpage de la période
# --------------------------------------------------------------------------

def decouper_periode(debut: date, fin: date, jours: int) -> list[tuple[date, date]]:
    """
    Découpe [debut, fin] en tranches [d1, d2[ de `jours` jours.
    La borne de fin de chaque tranche est EXCLUE : elle sert de borne de début
    à la tranche suivante. On n'oublie ainsi aucun jour, quelle que soit la façon
    dont l'API interprète une date sans heure. Les quelques lignes qui tomberaient
    pile sur une borne seront dédoublonnées par le hash au chargement.
    """
    tranches = []
    d1 = debut
    fin_exclue = fin + timedelta(days=1)
    while d1 < fin_exclue:
        d2 = min(d1 + timedelta(days=jours), fin_exclue)
        tranches.append((d1, d2))
        d1 = d2
    return tranches


# --------------------------------------------------------------------------
# Appels à l'API
# --------------------------------------------------------------------------

class ErreurAPI(Exception):
    """Erreur renvoyée par l'API (requête refusée, paramètre invalide…)."""


def appeler_api(url: str, params: dict | None = None) -> dict:
    """
    Appelle l'API et renvoie le JSON.
    - 200 ou 206 : succès (206 = il reste des pages à récupérer).
    - 4xx : erreur de notre requête, inutile de réessayer -> ErreurAPI avec le message de l'API.
    - 5xx, coupure réseau, délai dépassé : on réessaie, en attendant de plus en plus longtemps.
    """
    for essai in range(1, NB_ESSAIS + 1):
        try:
            reponse = requests.get(url, params=params, timeout=120)
        except requests.RequestException as erreur:
            motif = f"erreur réseau : {erreur}"
        else:
            if reponse.status_code in (200, 206):
                time.sleep(PAUSE_ENTRE_REQUETES)
                return reponse.json()
            if 400 <= reponse.status_code < 500:
                raise ErreurAPI(f"{reponse.status_code} – {reponse.text[:300]}")
            motif = f"erreur serveur {reponse.status_code}"

        if essai == NB_ESSAIS:
            raise ErreurAPI(f"Abandon après {NB_ESSAIS} essais ({motif})")
        attente = 2 ** essai
        log.warning("%s – nouvel essai dans %s s (%s/%s)", motif, attente, essai, NB_ESSAIS)
        time.sleep(attente)
    raise ErreurAPI("Inattendu")  # pour les vérificateurs de types


def parametres_tranche(departement: str, d1: date, d2: date) -> dict:
    return {
        "code_departement": departement,
        "date_min_prelevement": d1.isoformat(),
        "date_max_prelevement": d2.isoformat(),
    }


def compter_resultats(departement: str, d1: date, d2: date) -> int:
    """Nombre de résultats d'une tranche, sans les télécharger (on demande une seule ligne)."""
    params = parametres_tranche(departement, d1, d2) | {"size": 1}
    return appeler_api(URL_API, params).get("count", 0)


def recuperer_tranche(departement: str, d1: date, d2: date, taille_page: int) -> list[dict]:
    """Récupère toutes les pages d'une tranche (qui doit rester sous la limite de l'API)."""
    params = parametres_tranche(departement, d1, d2) | {"size": taille_page}
    lignes: list[dict] = []
    url: str | None = URL_API
    while url:
        contenu = appeler_api(url, params)
        lignes.extend(contenu.get("data", []))
        url = contenu.get("next")   # l'URL suivante contient déjà tous les paramètres
        params = None
    return lignes


def collecter(departement: str, d1: date, d2: date, taille_page: int) -> list[dict]:
    """
    Récupère une tranche. Si elle dépasse la limite de l'API, la coupe en deux
    et recommence sur chaque moitié (jusqu'à une journée).
    """
    nombre = compter_resultats(departement, d1, d2)
    if nombre <= LIMITE_API:
        lignes = recuperer_tranche(departement, d1, d2, taille_page)
        if len(lignes) != nombre:
            log.warning("Dép. %s %s→%s : %s lignes reçues pour %s annoncées",
                        departement, d1, d2, len(lignes), nombre)
        return lignes

    if (d2 - d1).days <= 1:
        raise ErreurAPI(f"Plus de {LIMITE_API} résultats en une journée ({departement}, {d1}) : "
                        "il faudrait découper par commune.")
    milieu = d1 + (d2 - d1) / 2
    milieu = date(milieu.year, milieu.month, milieu.day)
    log.info("Dép. %s %s→%s : %s résultats > %s, tranche coupée en deux",
             departement, d1, d2, nombre, LIMITE_API)
    return (collecter(departement, d1, milieu, taille_page)
            + collecter(departement, milieu, d2, taille_page))


# --------------------------------------------------------------------------
# Enregistrement
# --------------------------------------------------------------------------

def chemin_fichier(sortie: Path, departement: str, d1: date, d2: date) -> Path:
    return sortie / f"dep={departement}" / f"{d1.isoformat()}_{d2.isoformat()}.json"


def enregistrer(chemin: Path, lignes: list[dict]) -> None:
    """Écrit d'abord un fichier temporaire, puis le renomme : jamais de fichier à moitié écrit."""
    chemin.parent.mkdir(parents=True, exist_ok=True)
    temporaire = chemin.with_suffix(".tmp")
    with open(temporaire, "w", encoding="utf-8") as f:
        json.dump(lignes, f, ensure_ascii=False)
    temporaire.replace(chemin)


def a_telecharger(chemin: Path, d2: date, jours_a_recollecter: int) -> bool:
    """Une tranche est (re)téléchargée si elle n'existe pas encore, ou si elle est récente."""
    recente = d2 > date.today() - timedelta(days=jours_a_recollecter)
    return recente or not chemin.exists()


# --------------------------------------------------------------------------
# Programme principal
# --------------------------------------------------------------------------

def main() -> None:
    config = charger_config()
    configurer_logs()
    tranches = decouper_periode(config.debut, config.fin, config.jours_par_tranche)
    log.info("Collecte du %s au %s – départements %s – %s tranches de %s jours",
             config.debut, config.fin, ", ".join(config.departements),
             len(tranches), config.jours_par_tranche)

    total_lignes, nb_ignorees, echecs = 0, 0, []
    for departement in config.departements:
        for d1, d2 in tranches:
            chemin = chemin_fichier(config.sortie, departement, d1, d2)
            if not a_telecharger(chemin, d2, config.jours_a_recollecter):
                nb_ignorees += 1
                continue
            try:
                lignes = collecter(departement, d1, d2, config.taille_page)
            except ErreurAPI as erreur:
                log.error("Dép. %s %s→%s : échec – %s", departement, d1, d2, erreur)
                echecs.append((departement, d1, d2))
                continue
            enregistrer(chemin, lignes)
            total_lignes += len(lignes)
            log.info("Dép. %s %s→%s : %s lignes", departement, d1, d2, len(lignes))

    log.info("Terminé : %s lignes téléchargées, %s tranches déjà présentes, %s échecs",
             total_lignes, nb_ignorees, len(echecs))
    if echecs:
        log.info("Relancez le script : seules les tranches manquantes seront retéléchargées.")
        raise SystemExit(1)


if __name__ == "__main__":
    main()
