# Wild Data Hub – Qualité de l'eau du robinet en Gironde

Projet de certification Data Analyst (RNCP38616, option Data Analyse) – Wild Code School.

## Le cas métier

L'ARS Nouvelle-Aquitaine et les syndicats des eaux de Gironde veulent repérer les communes et les réseaux où l'eau du robinet est le plus souvent non conforme, comprendre quels paramètres en sont la cause et anticiper les prochains dépassements, afin de cibler leurs contrôles sanitaires et prioriser leurs investissements.

## La source de données

- **API Hub'Eau – Qualité de l'eau potable** (opération `resultats_dis`) : résultats du contrôle sanitaire de l'eau distribuée, commune par commune.
- Accès libre, sans clé d'API. Format JSON.
- Historique disponible depuis 2016. Mise à jour mensuelle, avec au moins un mois de décalage.
- Périmètre MVP : la Gironde (environ 1,7 million de résultats d'analyse depuis 2016).

## L'architecture prévue

```
API Hub'Eau ──► Python (collecte) ──► BigQuery (zone raw) ──► dbt (schéma en étoile)
                                                                   │
                                        Power BI (tableau de bord) ◄┤
                                        scikit-learn (prédictions) ◄┘
                    Automatisation quotidienne : GitHub Actions
```

## Organisation du dépôt

```
├── data/         Données locales (non versionnées)
├── notebooks/    Analyse exploratoire (EDA) et Machine Learning
├── src/          Scripts Python de collecte et de test de l'API
├── .env.example  Modèle des variables d'environnement (sans secrets)
└── requirements.txt
```

## Installation

```bash
python -m venv .venv
.venv\Scripts\activate          # Windows
pip install -r requirements.txt
```

## Scripts disponibles

| Script | Rôle |
|---|---|
| `src/test_api_hubeau_eau_potable.py` | Teste l'API sur les 90 derniers jours et liste les champs disponibles |
| `src/verifier_historique_eau_potable.py` | Compte les résultats année par année pour mesurer la profondeur d'historique |

## Suivi du projet

- Backlog, sprints et kanban : Taiga et Notion
- Veille, registre des risques et journal de décisions : Notion
- Design thinking : Board Miro

## Avancement

- [x] Sprint 1 – Cadrage : source testée et documentée, cas métier
- [ ] Sprint 2 – Collecte, chargement dans BigQuery, EDA
- [ ] Sprint 3 – Modèles dbt staging, RGPD
- [ ] Sprint 4 – Schéma en étoile testé et documenté
- [ ] Sprint 5 – Automatisation et Machine Learning
- [ ] Sprint 6 – Prédictions quotidiennes, tableau de bord, documentation
- [ ] Sprint 7 – Présentation
