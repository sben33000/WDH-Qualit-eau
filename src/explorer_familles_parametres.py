"""
Explore les catégories présentes dans l'échantillon Hub'Eau et classe
chaque paramètre analysé dans une famille (bactériologie, pesticides, PFAS…).

L'API ne fournit AUCUN champ « famille » : les familles sont reconstruites ici
à partir du nom du paramètre et de sa limite de qualité. C'est une première
version à relire, pas une classification officielle.

Lancement : python src/explorer_familles_parametres.py
Sortie    : data/familles_parametres.csv (un paramètre par ligne, avec sa famille)
"""

import re
from pathlib import Path

import pandas as pd

RACINE = Path(__file__).resolve().parent.parent
FICHIER = RACINE / "echantillon_eau_potable_aquitaine.json"
SORTIE = RACINE / "data" / "familles_parametres.csv"

# Ordre important : la première règle qui correspond l'emporte.
REGLES_AVANT_PESTICIDES = [
    ("PFAS", r"pfas|perfluoro|fluorotélo|\bpf[a-z]{2,3}\b|6:2|8:2"),
    ("Cyanobactéries", r"biovolume|cellules\)|\bsp\b|cyanobact|microcyst|cylindrosperm|nodularine|anatoxin|saxitox"),
    # HAP (hydrocarbures) : certains ont la même limite que les pesticides, on les classe avant
    ("Solvants / COV / hydrocarbures", r"benzo|fluoranth|pérylène|pyrène|indéno|anthracène|\bhap\b"),
]
# Les pesticides sont repérés par leur limite de qualité réglementaire (0,1 µg/L, ou 0,03 µg/L
# pour quelques-uns), car leurs noms sont trop nombreux pour une liste de mots-clés.
LIMITES_PESTICIDES = {"<=0,1 µg/L", "<=0,03 µg/L"}
# Métabolites de pesticides (produits de dégradation), qui ont souvent une autre limite
METABOLITES = r"\b(esa|oxa|noa|ampa)\b|r4718|desphényl|métabolite|pesticide"
REGLES_APRES_PESTICIDES = [
    ("Bactériologie", r"bact|coli|entéroc|enteroc|spores|clostrid|germes|coliform|staphyl|pseudomonas|legionel"),
    ("Désinfection", r"chlore|chlorate|chlorite|bromate|trihalom|chloroforme|bromoforme|dibromochlor|bromodichlor|chlorodibromo|haloacét|bromoacét|chloroacét"),
    ("Nitrates / nitrites / azote", r"nitrat|nitrit|ammonium|azote"),
    ("Organoleptique", r"aspect|saveur|odeur|couleur|coloration|turbidit"),
    ("Minéralisation / équilibre", r"\bph\b|conductiv|titre|calcium|magnésium|sodium|potassium|chlorures|sulfates|carbonat|calco|agressiv|dureté|silice|résidu sec|oxygène dissous|phosphat|phosphore"),
    ("Métaux et éléments", r"\bfer\b|mangan|alumin|arsenic|plomb|cuivre|nickel|chrome|cadmium|mercure|antimoine|sélénium|bore|baryum|zinc|uranium|fluorure|cyanure"),
    ("Radioactivité", r"radio|tritium|alpha|bêta|radon|dose|activité"),
    ("Matière organique", r"carbone organique|oxydabilit"),
    ("Solvants / COV / hydrocarbures", r"benzène|toluène|xylène|tétrachlor|trichlor|dichlor|chlorure de vinyl|hydrocarb|benzo|fluoranth|naphtal|anthracène|anthraquinone|styrène|epichlor|acrylamide|bisphénol|nonylphenol|hexachlorobutadiène"),
    ("Température", r"température"),
]


def famille(libelle: str, limite) -> str:
    texte = libelle.lower()
    for nom, motif in REGLES_AVANT_PESTICIDES:
        if re.search(motif, texte):
            return nom
    if str(limite).replace(".", ",") in LIMITES_PESTICIDES or re.search(METABOLITES, texte):
        return "Pesticides"
    for nom, motif in REGLES_APRES_PESTICIDES:
        if re.search(motif, texte):
            return nom
    return "Autres"


def main() -> None:
    df = pd.read_json(FICHIER)
    print(f"{len(df)} lignes, {df['code_prelevement'].nunique()} prélèvements, "
          f"{df['libelle_parametre'].nunique()} paramètres distincts\n")

    # 1. Les catégories qui existent déjà dans l'API
    for colonne in ["code_type_parametre", "code_lieu_analyse"]:
        print(f"== {colonne}")
        print(df[colonne].value_counts(dropna=False).to_string(), "\n")

    # 2. La conformité, au niveau du prélèvement (une ligne par prélèvement)
    prelevements = df.drop_duplicates("code_prelevement")
    for colonne in [c for c in df.columns if c.startswith("conformite_")]:
        print(f"== {colonne} (par prélèvement)")
        print(prelevements[colonne].value_counts(dropna=False).to_string(), "\n")

    # 3. Les familles reconstruites
    parametres = (df[["code_parametre", "libelle_parametre", "limite_qualite_parametre", "libelle_unite"]]
                  .drop_duplicates("libelle_parametre"))
    parametres["famille"] = [famille(l, lim) for l, lim in
                             zip(parametres["libelle_parametre"], parametres["limite_qualite_parametre"])]
    df["famille"] = df["libelle_parametre"].map(dict(zip(parametres["libelle_parametre"], parametres["famille"])))

    resume = pd.DataFrame({
        "paramètres": parametres["famille"].value_counts(),
        "lignes": df["famille"].value_counts(),
    }).sort_values("lignes", ascending=False)
    print("== Familles reconstruites")
    print(resume.to_string(), "\n")
    print("Paramètres non classés :", parametres.loc[parametres["famille"] == "Autres", "libelle_parametre"].tolist())

    SORTIE.parent.mkdir(exist_ok=True)
    parametres.sort_values(["famille", "libelle_parametre"]).to_csv(SORTIE, index=False, encoding="utf-8")
    print(f"\nTable des familles enregistrée dans {SORTIE}")


if __name__ == "__main__":
    main()
