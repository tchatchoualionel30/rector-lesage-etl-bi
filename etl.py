"""Importe les commandes et expéditions, puis exporte un état pour Power BI."""

import argparse
from contextlib import closing
import csv
from datetime import UTC, date, datetime
from hashlib import sha256
from io import StringIO
import json
from pathlib import Path
import sqlite3
import tempfile


RACINE = Path(__file__).resolve().parent
ARRETE = "2026-11-27"
SOURCES = {
    "commandes": ("commandes_erp.csv", ("commande", "ligne", "site", "produit", "echeance", "quantite", "version"),
                  ("commande", "ligne")),
    "expeditions": ("expeditions.csv", ("expedition", "commande", "ligne", "date_livraison", "quantite", "version"),
                    ("expedition",)),
}
COMPTEURS = ("recus", "nouvelles", "maj", "rejets", "ignorees", "fichiers_rejoues")


def ouvrir_base(chemin):
    chemin.parent.mkdir(parents=True, exist_ok=True)
    connexion = sqlite3.connect(chemin, timeout=15)
    connexion.row_factory = sqlite3.Row
    connexion.executescript((RACINE / "sql" / "schema.sql").read_text(encoding="utf-8"))
    return connexion


def date_iso(valeur):
    try:
        resultat = date.fromisoformat(valeur)
    except ValueError as erreur:
        raise ValueError("Date invalide") from erreur
    if resultat.isoformat() != valeur:
        raise ValueError("Date invalide")
    return valeur


def entier_positif(valeur, champ):
    try:
        nombre = int(valeur)
    except ValueError:
        nombre = 0
    if not 1 <= nombre <= 1_000_000_000:
        raise ValueError(f"{champ} invalide")
    return nombre


def lire_lot(dossier):
    fichiers = []
    for source, (nom, champs, _) in SOURCES.items():
        fichier = dossier / nom
        if not fichier.is_file():
            continue
        contenu = fichier.read_bytes()
        lecteur = csv.reader(StringIO(contenu.decode("utf-8-sig"), newline=""), delimiter=";", strict=True)
        if next(lecteur, None) != list(champs):
            raise ValueError(f"En-tête invalide dans {nom}")
        lignes = [(lecteur.line_num, valeurs) for valeurs in lecteur if valeurs]
        fichiers.append((source, nom, contenu, sha256(contenu).hexdigest(), lignes))
    if not fichiers:
        raise ValueError("Le lot doit contenir commandes_erp.csv ou expeditions.csv.")
    return fichiers


def valider(connexion, source, champs, valeurs):
    if len(valeurs) != len(champs):
        raise ValueError("Nombre de champs invalide")
    row = dict(zip(champs, (v.strip() for v in valeurs)))
    if not all(row.values()):
        raise ValueError("Champ obligatoire manquant")
    for champ, libelle in (("quantite", "Quantité"), ("ligne", "Numéro de ligne"), ("version", "Version")):
        row[champ] = entier_positif(row[champ], libelle)
    if source == "expeditions":
        date_iso(row["date_livraison"])
        if not connexion.execute("SELECT 1 FROM commandes WHERE commande = ? AND ligne = ?",
                                 (row["commande"], row["ligne"])).fetchone():
            raise ValueError("Ligne de commande inconnue")
    else:
        date_iso(row["echeance"])
        if connexion.execute("SELECT 1 FROM commandes WHERE commande = ? AND ligne <> ? AND site <> ?",
                             (row["commande"], row["ligne"], row["site"])).fetchone():
            raise ValueError("Sites incohérents pour une même commande")
    return row


def enregistrer_ligne(connexion, source, row, lot_id):
    _, champs, cle = SOURCES[source]
    conditions = " AND ".join(f"{champ} = ?" for champ in cle)
    identite = tuple(row[champ] for champ in cle)
    ancienne = connexion.execute(f"SELECT * FROM {source} WHERE {conditions}", identite).fetchone()
    if ancienne is not None:
        if row["version"] < ancienne["version"]:
            return "ignorees"
        if row["version"] == ancienne["version"]:
            if row != dict(ancienne):
                raise ValueError("Conflit de version")
            return "ignorees"
        modifies = [champ for champ in champs if champ not in cle]
        affectations = ", ".join(f"{champ} = ?" for champ in modifies)
        connexion.execute(f"UPDATE {source} SET {affectations} WHERE {conditions}",
                          (*[row[champ] for champ in modifies], *identite))
        connexion.execute("INSERT INTO corrections(lot_id, source, reference, avant, apres) VALUES (?, ?, ?, ?, ?)",
                          (lot_id, source, "/".join(map(str, identite)), json.dumps(dict(ancienne), ensure_ascii=False),
                           json.dumps(row, ensure_ascii=False)))
        return "maj"
    placeholders = ", ".join("?" for _ in champs)
    connexion.execute(f"INSERT INTO {source} ({', '.join(champs)}) VALUES ({placeholders})",
                      [row[champ] for champ in champs])
    return "nouvelles"


def charger(chemin_base, dossier, libelle):
    fichiers = lire_lot(dossier)
    compteurs = dict.fromkeys(COMPTEURS, 0)
    with closing(ouvrir_base(chemin_base)) as connexion, connexion:
        connexion.execute("BEGIN IMMEDIATE")
        lot_id = connexion.execute("INSERT INTO lots(libelle, horodatage) VALUES (?, ?)",
                                   (libelle, datetime.now(UTC).isoformat(timespec="seconds"))).lastrowid
        for source, nom, contenu, empreinte, lignes in fichiers:
            compteurs["recus"] += len(lignes)
            archive = connexion.execute("""
                INSERT OR IGNORE INTO fichiers (source, sha256, lot_id, nom, contenu)
                VALUES (?, ?, ?, ?, ?)
            """, (source, empreinte, lot_id, nom, contenu))
            if archive.rowcount == 0:
                compteurs["fichiers_rejoues"] += 1
                compteurs["ignorees"] += len(lignes)
                continue
            champs = SOURCES[source][1]
            for numero, valeurs in lignes:
                try:
                    row = valider(connexion, source, champs, valeurs)
                    resultat = enregistrer_ligne(connexion, source, row, lot_id)
                except ValueError as erreur:
                    resultat = "rejets"
                    connexion.execute("""
                        INSERT INTO rejets(lot_id, fichier, ligne, reference, motif, contenu)
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, (lot_id, nom, numero, valeurs[0].strip(), str(erreur), json.dumps(valeurs, ensure_ascii=False)))
                compteurs[resultat] += 1
        statut = "Rejeu ignoré" if compteurs["fichiers_rejoues"] == len(fichiers) else "Chargé"
        if compteurs["rejets"]:
            statut = "Chargé avec rejets"
        champs_sql = ", ".join(f"{nom} = ?" for nom in COMPTEURS)
        connexion.execute(f"UPDATE lots SET {champs_sql}, statut = ? WHERE id = ?",
                          (*compteurs.values(), statut, lot_id))
    return {"id": lot_id, "libelle": libelle, "statut": statut, **compteurs}


def ecrire_json(fichier, etat):
    fichier.parent.mkdir(parents=True, exist_ok=True)
    temporaire = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=fichier.parent, delete=False) as flux:
            temporaire = Path(flux.name)
            json.dump(etat, flux, ensure_ascii=False, indent=2)
            flux.write("\n")
        temporaire.replace(fichier)
    finally:
        if temporaire and temporaire.exists():
            temporaire.unlink()


def exporter(chemin_base, dossier, arrete):
    date_iso(arrete)
    with closing(ouvrir_base(chemin_base)) as connexion, connexion:
        connexion.execute("BEGIN IMMEDIATE")

        def lignes(requete, parametres=None):
            return [dict(row) for row in connexion.execute(requete, parametres or {})]

        commandes = lignes((RACINE / "sql" / "indicateurs.sql").read_text(encoding="utf-8"), {"arrete": arrete})
        lots = lignes("""SELECT id, libelle, statut, recus, nouvelles, maj, rejets, ignorees, fichiers_rejoues
                        FROM lots ORDER BY id""")
        refus = lignes("SELECT lot_id, fichier, ligne, reference, motif FROM rejets ORDER BY id")
        changes = []
        for mise_a_jour in lignes("SELECT lot_id, source, reference, avant, apres FROM corrections ORDER BY id"):
            avant = json.loads(mise_a_jour.pop("avant"))
            apres = json.loads(mise_a_jour.pop("apres"))
            date_champ = "date_livraison" if mise_a_jour["source"] == "expeditions" else "echeance"
            changes.append({**mise_a_jour, "commande": apres["commande"], "avant": avant[date_champ],
                            "apres": apres[date_champ], "version": apres["version"]})
        expeds = lignes("SELECT * FROM expeditions ORDER BY expedition")
        derniere = lots[-1]["libelle"] if lots else "Aucun lot"
        sites = [{"site": site} for site in sorted({row["site"] for row in commandes})]
        etat = {"Commandes": commandes, "Sites": sites, "Lots": lots, "Rejets": refus, "Corrections": changes,
                "Arrêté": [{"libelle": f"{arrete[8:]}/{arrete[5:7]}/{arrete[:4]}", "dernier_lot": derniere}],
                "Expeditions": expeds}
        ecrire_json(dossier / "etat-bi.json", etat)
    return etat


def analyse(etat):
    commandes = etat["Commandes"]
    return {
        "echues": sum(row["statut"] != "À venir" for row in commandes),
        "a_temps": sum(row["statut"] == "À temps" for row in commandes),
        "a_relancer": sum(row["statut"] == "À relancer" for row in commandes),
        "livrees_en_retard": sum(row["statut"] == "Livrée en retard" for row in commandes),
        "expeditions": len(etat["Expeditions"]),
    }


def demo(dossier_sorties):
    dossier_sorties.mkdir(parents=True, exist_ok=True)
    travail = Path(tempfile.mkdtemp(prefix="rector-demo-", dir=dossier_sorties)).resolve()
    base = travail / "entrepot.sqlite"
    etats = []
    for nom, lot, label in (
        ("01-initial", "01-initial", "Chargement initial"),
        ("02-rejeu", "01-initial", "Rejeu du lot initial"),
        ("03-corrige", "02-correction", "Correction EXP-002"),
    ):
        compteurs = charger(base, RACINE / "donnees" / lot, label)
        etat = exporter(base, travail / nom, ARRETE)
        etats.append(etat)
        chiffres = analyse(etat)
        print(f"{label} | {compteurs['nouvelles']} insertions, {compteurs['maj']} mises à jour, "
              f"{compteurs['rejets']} rejets, {compteurs['ignorees']} ignorées | "
              f"{chiffres['expeditions']} expéditions, {chiffres['a_temps']}/{chiffres['echues']} à temps")
    initial, rejeu, corrige = etats
    if (initial["Commandes"] != rejeu["Commandes"] or initial["Expeditions"] != rejeu["Expeditions"]
            or initial["Rejets"] != rejeu["Rejets"] or analyse(initial)["a_temps"] != 8
            or analyse(corrige)["a_temps"] != 9 or len(corrige["Expeditions"]) != 15):
        raise RuntimeError("Les résultats attendus de la démonstration ne concordent pas.")
    print(f"Démo vérifiée. Les trois états Power BI sont dans {travail}")
    return travail


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="commande", required=True)
    replay = sub.add_parser("demo", help="Exécuter et vérifier les trois étapes dans un dossier neuf.")
    replay.add_argument("--sortie", type=Path, default=RACINE / "sorties")
    load = sub.add_parser("charger", help="Charger un lot et exporter l’état Power BI.")
    load.add_argument("--lot", type=Path, required=True)
    load.add_argument("--base", type=Path, default=RACINE / "sorties" / "entrepot.sqlite")
    load.add_argument("--sortie", type=Path, default=RACINE / "sorties")
    load.add_argument("--arrete", default=ARRETE)
    load.add_argument("--libelle")
    args = parser.parse_args()
    try:
        if args.commande == "demo":
            demo(args.sortie)
        else:
            date_iso(args.arrete)
            print(json.dumps(charger(args.base, args.lot, args.libelle or args.lot.resolve().name), ensure_ascii=False))
            exporter(args.base, args.sortie, args.arrete)
            print((args.sortie / "etat-bi.json").resolve())
    except (OSError, ValueError, csv.Error, sqlite3.Error, RuntimeError) as erreur:
        parser.exit(1, f"Erreur ETL : {erreur}\n")


if __name__ == "__main__":
    main()
