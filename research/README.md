# research/

Ce que produit la [flotte de recherche](../README.md).

| Dossier / fichier | Contenu | Écrit par |
|---|---|---|
| `split.json` | Découpage fixe de SHAD : train (83 nominales), dev (39), holdout (77), 16 séries à télémétrie cassée exclues | `python -m fleet split`, une fois |
| `detectors/` | Un fichier par détecteur, interface de `src/fleet/detector.py` | baselines à la main, puis les expérimentateurs |
| `results/` | Résultats **vérifiés** sur le holdout (3 graines), liés au hash SHA-256 du code | le vérificateur uniquement |
| `notes/` | Hypothèse, essais, conclusion de chaque expérience, échecs compris | les expérimentateurs |
| `runs/` | Journal de chaque campagne : verdicts + audit | le job `report` |
| `LEADERBOARD.md` | Classement généré depuis `results/` | `python -m fleet leaderboard` |

Les données (`data/*.npz`) ne sont pas versionnées : `python -m fleet prepare --shad-root <shad>`.
SHAD est distribué par Scality sous licence AGPL-3.0 ; ce dépôt ne contient que des identifiants
de séries, pas les données.
