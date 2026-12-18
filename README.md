# Wild Data Hub – Qualité de l'eau du robinet en Gironde

Projet de certification Data Analyst (RNCP38616, option Data Analyse) – Wild Code School.

## Le cas métier

L'ARS Nouvelle-Aquitaine et les syndicats des eaux de Gironde veulent repérer les communes et les réseaux où l'eau du robinet est le plus souvent non conforme, comprendre quels paramètres en sont la cause et anticiper les prochains dépassements, afin de cibler leurs contrôles sanitaires et prioriser leurs investissements.

## La source de données

- **API Hub'Eau – Qualité de l'eau potable** (opération `resultats_dis`) : résultats du contrôle sanitaire de l'eau distribuée, commune par commune.
- Accès libre, sans clé d'API. Format JSON.
- Historique disponible depuis 2016. Mise à jour mensuelle, avec au moins un mois de décalage.
- Limite de 20 000 résultats par requête : la collecte est donc découpée en tranches de 15 jours.
- Périmètre MVP : la Gironde. Les 4 autres départements de l'Aquitaine sont prévus en bonus.

## L'architecture

```
API Hub'Eau ──► Python (collecte) ──► fichiers JSON bruts ──► BigQuery (zone raw) ──► dbt (schéma en étoile)
                                                                                         │
                                                              Power BI (tableau de bord) ◄┤
                                                              scikit-learn (prédictions) ◄┘
                                Automatisation quotidienne : GitHub Actions
```

En place : la collecte, le chargement dans BigQuery et l'analyse exploratoire. dbt, le Machine Learning, le tableau de bord et l'automatisation arrivent aux sprints suivants.

### La zone raw dans BigQuery

- Projet `data-quest-sonia`, dataset `kalito_raw` (région US), table `hubeau_resultats`.
- Table partitionnée par mois de prélèvement et classée par département et commune.
- Schéma écrit explicitement, pour que les codes (communes, prélèvements) restent du texte.
- Colonnes techniques ajoutées au chargement : `_hash`, `_fichier_source`, `_date_chargement`.
- **Dédoublonnage :** chaque ligne reçoit un hash MD5 de sa clé unique (`code_prelevement` + `code_parametre` + `code_unite` + `code_lieu_analyse`). Seules les lignes au hash nouveau sont ajoutées : on peut relancer le chargement sans créer de doublon.

## Organisation du dépôt

```
├── data/              Données locales (non versionnées : trop volumineuses, et reproductibles)
│   ├── raw/           JSON bruts de la collecte, un fichier par tranche de 15 jours
│   └── cache/         Résultats des requêtes BigQuery du notebook d'EDA
├── logs/              Journaux de la collecte et du chargement (non versionnés)
├── notebooks/         Analyse exploratoire (EDA), puis Machine Learning
├── src/               Scripts Python de collecte, de chargement et de test
├── wdh_kalit_o/       Projet dbt (en cours, Sprint 3)
├── .env.example       Modèle des variables d'environnement (sans secrets)
├── pyproject.toml     Dépendances du projet (gérées avec uv)
└── uv.lock            Versions exactes des dépendances
```

## Installation

Le projet utilise [uv](https://docs.astral.sh/uv/) pour gérer Python et les dépendances.

```bash
uv sync                      # crée le .venv et installe les dépendances de uv.lock
```

Puis créer le fichier de configuration :

```bash
cp .env.example .env         # à remplir ; .env n'est jamais versionné
```

| Variable | Rôle |
|---|---|
| `GCP_PROJECT_ID` | Identifiant du projet Google Cloud |
| `BIGQUERY_DATASET_RAW` | Dataset de la zone raw (`kalito_raw`) |
| `BIGQUERY_LOCATION` | Région du dataset, utilisée s'il doit être créé |
| `GOOGLE_APPLICATION_CREDENTIALS` | Chemin vers la clé JSON du compte de service, **rangée hors du dépôt** |
| `HUBEAU_*` | Paramètres de la collecte : départements, dates, taille des tranches et des pages, dossier de sortie |

La clé du compte de service ne doit jamais être copiée dans le dépôt, ni collée dans un ticket ou une page de documentation.

## Utilisation

```bash
uv run python src/collecte_hubeau.py         # télécharge les résultats dans data/raw/
uv run python src/chargement_bigquery.py     # charge les nouvelles lignes dans BigQuery
```

La collecte peut être relancée : les tranches déjà téléchargées sont sautées, sauf les 120 derniers jours, qui sont toujours retéléchargés car l'API les complète chaque mois.

## Scripts et notebooks

| Fichier | Rôle |
|---|---|
| `src/test_api_hubeau_eau_potable.py` | Teste l'API sur les 90 derniers jours et liste les champs disponibles |
| `src/verifier_historique_eau_potable.py` | Compte les résultats année par année pour mesurer la profondeur d'historique |
| `src/explorer_familles_parametres.py` | Classe chaque paramètre dans une famille (pesticides, bactériologie, PFAS…), absente de l'API ; produit `data/familles_parametres.csv` |
| `src/collecte_hubeau.py` | Collecte par tranches de 15 jours (redécoupées si elles dépassent 20 000 résultats), avec pagination, nouvelles tentatives en cas d'erreur et reprise |
| `src/chargement_bigquery.py` | Crée la table si besoin et charge les nouvelles lignes, dédoublonnées par hash |
| `src/test_bigquery.py` | Vérifie la connexion à BigQuery |
| `notebooks/01_eda_echantillon.ipynb` | EDA d'un échantillon de 5 départements : grain, clé unique, familles de paramètres |
| `notebooks/02_eda_historique.ipynb` | EDA de l'historique complet de la Gironde, calculée dans BigQuery |

Le notebook 01 lit `data/familles_parametres.csv`, qui n'est pas versionné : lancer d'abord `src/explorer_familles_parametres.py`.

## Les données en chiffres (Gironde, 2016 à octobre 2026)

- 1 724 916 résultats d'analyse, 50 537 prélèvements, 535 communes, 478 paramètres.
- Prélèvements stables (environ 4 800 par an), mais de plus en plus d'analyses par prélèvement : 29,5 en 2016, 39,2 en 2025. Le saut de 2022 vient de l'élargissement de la liste des pesticides recherchés.
- Taux de prélèvements non conformes :

| Indicateur | Taux |
|---|---|
| Limites de qualité bactériologiques | 0,10 % |
| Limites de qualité physico-chimiques | 0,53 % |
| Références de qualité bactériologiques | 0,75 % |
| Références de qualité physico-chimiques | 12,5 % |

- La moitié des dépassements de références physico-chimiques vient de la température de l'eau (référence de 25 °C), d'où un pic de non-conformité en juillet-août.

**Cible du Machine Learning :** la non-conformité aux références physico-chimiques **hors température** (ammonium, fer, équilibre calcocarbonique, conductivité, turbidité…). Les limites de qualité sont trop rares pour entraîner un modèle. Avec la température, le modèle apprendrait surtout la saison.

## Suivi du projet

- Backlog, sprints et kanban : Notion (outil de référence)
- Veille, registre des risques et journal de décisions : Notion
- Design Thinking : board Miro

## Avancement

- [x] Sprint 1 – Cadrage : source testée et documentée, cas métier
- [x] Sprint 2 – Collecte, chargement dans BigQuery, EDA
- [ ] Sprint 3 – Modèles dbt staging, RGPD
- [ ] Sprint 4 – Schéma en étoile testé et documenté
- [ ] Sprint 5 – Automatisation et Machine Learning
- [ ] Sprint 6 – Prédictions quotidiennes, tableau de bord, documentation
- [ ] Sprint 7 – Présentation
