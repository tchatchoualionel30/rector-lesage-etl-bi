# Rector Lesage · Prototype ETL et Power BI

Ce projet personnel répond à l’offre **Data Analyst ETL – BI**. Il simule le rapprochement de commandes et d’expéditions de produits béton pour trois sites. Les commandes, les quantités, les sites de démonstration et les résultats sont fictifs. La source ERP est un export CSV simulé.

**Résultat testé** · Rejouer le lot conserve les 15 expéditions. Corriger la date d’une seule expédition fait passer le taux de commandes livrées à temps de 66,7 % à 75 %.

[Lire le rapport PDF](Rapport%20du%20projet%20-%20Livraisons%20et%20flux%20ETL.pdf) · [Télécharger le fichier Power BI](https://github.com/tchatchoualionel30/rector-lesage-etl-bi/raw/refs/heads/main/Livraisons%20et%20qualit%C3%A9%20ETL.pbix) · [Télécharger le projet complet en ZIP](https://github.com/tchatchoualionel30/rector-lesage-etl-bi/archive/refs/heads/main.zip)

## Aperçu Power BI

**Livraisons** · À l’arrêté du 27 novembre, 9 des 12 commandes échues sont livrées complètes à temps et 2 restent à relancer.

![Page Livraisons après correction avec les quatre indicateurs et la liste des commandes](captures/livraisons.png)

**Suivi du flux** · Le journal montre les trois chargements, les lignes rejetées et la correction de l’expédition EXP-002.

![Page Suivi du flux ETL avec le chargement initial, le rejeu et la correction](captures/suivi-flux-etl.png)

## Ouvrir la démonstration

1. Décompresser le ZIP. Le **rapport PDF** montre le scénario, les résultats des tests et les captures Power BI.
2. Ouvrir **Livraisons et qualité ETL.pbix** dans Power BI Desktop sous Windows. Avec le paramètre `FichierEtatBI` réglé sur `EMBARQUE`, les données de l’état corrigé sont déjà incluses.
3. Dans **Livraisons**, filtrer sur un site ou sur le statut **À relancer**. Enlever les filtres pour retrouver la commande **CMD-1001** en tête du tableau. Dans **Suivi du flux**, consulter les trois chargements, les rejets et le changement de date de l’expédition **EXP-002**.

## Reproduire le chargement et les tests

Prérequis du script sous Windows · Python 3.11 ou version ultérieure, bibliothèque standard uniquement. Ouvrir PowerShell dans le dossier extrait.

```powershell
python -B .\etl.py demo
python -B -m unittest discover -s tests -v
```

La commande `demo` crée un nouveau dossier dans `sorties` à chaque exécution. Elle initialise une base SQLite, puis exporte un fichier `etat-bi.json` par étape. Elle vérifie automatiquement que le rejeu conserve les commandes, les expéditions et les rejets. Les tests contrôlent aussi l’ancienne version, le conflit de version, les quantités par ligne et le filtre à la date d’arrêté.

### Recharger un état dans Power BI

Dans une copie du PBIX, ouvrir **Accueil → Transformer les données ▾ → Modifier les paramètres**. Remplacer `EMBARQUE` par le chemin complet vers le fichier `etat-bi.json` de l’étape voulue dans `sorties`. Valider et appliquer les modifications. Si Power BI conserve l’affichage précédent, cliquer sur **Actualiser**. Les dossiers `01-initial` et `02-rejeu` donnent 66,7 %, et `03-corrige` donne 75 %. Pour retrouver l’instantané autonome, remettre `EMBARQUE`, puis appliquer.

| Étape | Lignes lues | Insérées | Mises à jour | Rejetées | Ignorées | Expéditions | Commandes à temps |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Chargement initial | 34 | 31 | 0 | 3 | 0 | 15 | 8/12 · 66,7 % |
| Rejeu du lot initial | 34 | 0 | 0 | 0 | 34 | 15 | 8/12 · 66,7 % |
| Correction EXP-002 | 1 | 0 | 1 | 0 | 0 | 15 | 9/12 · 75 % |

Pour un chargement ciblé, utiliser `python -B .\etl.py charger --lot .\donnees\01-initial`. Le script écrit dans `sorties\entrepot.sqlite` et `sorties\etat-bi.json` par défaut. Avec la même base, rejouer le lot initial ou charger `donnees\02-correction`. Les options `--base`, `--sortie`, `--arrete AAAA-MM-JJ` et `--libelle` permettent de modifier ces valeurs.

## Règles de calcul et traçabilité

- Chaque ligne de commande est identifiée par le numéro de commande et le numéro de ligne. Chaque expédition a un identifiant stable et une version source.
- Un lot conserve les fichiers bruts en SQLite et leur empreinte SHA-256. Un fichier identique est ignoré au rejeu et l’exécution reste visible dans le journal. Une version plus récente met à jour la ligne courante et enregistre l’avant et l’après. Une version identique avec un contenu divergent est rejetée.
- Les expéditions associées à une ligne de commande inconnue, les quantités invalides et les dates invalides sont mises en quarantaine. Le journal conserve le fichier, le numéro de ligne, la référence et le motif.
- À l’arrêté du **27 novembre 2026**, chaque ligne d’une commande doit avoir été reçue en quantité suffisante au plus tard à la date promise pour compter dans le numérateur. Une quantité excédentaire ne compense pas un manque sur une autre ligne. Le dénominateur correspond aux commandes échues. Les commandes échues et encore incomplètes sont **À relancer**.

Le prototype utilise Python, SQLite, SQL, Power Query et Power BI Desktop. La connexion à un ERP SAP réel, SAP Data Services et Qlik Sense restent hors périmètre du scénario.
