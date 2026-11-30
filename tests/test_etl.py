from contextlib import closing
from pathlib import Path
import tempfile
import unittest

from etl import ARRETE, RACINE, analyse, charger, exporter, ouvrir_base


INITIAL = RACINE / "donnees" / "01-initial"
CORRECTION = RACINE / "donnees" / "02-correction"


class EtlTest(unittest.TestCase):
    def setUp(self):
        espace = tempfile.TemporaryDirectory()
        self.addCleanup(espace.cleanup)
        self.racine = Path(espace.name)
        self.base = self.racine / "entrepot.sqlite"

    def etat(self, arrete=ARRETE):
        return exporter(self.base, self.racine / "sortie", arrete)

    def lot(self, nom, expeditions):
        dossier = self.racine / nom
        dossier.mkdir()
        (dossier / "expeditions.csv").write_text(
            "expedition;commande;ligne;date_livraison;quantite;version\n" + expeditions, encoding="utf-8"
        )
        return dossier

    def test_rejeu_sans_doublons_ni_rejets_repetes(self):
        premier = charger(self.base, INITIAL, "Initial")
        initial = self.etat()
        self.assertEqual((premier["recus"], premier["nouvelles"], premier["rejets"]), (34, 31, 3))
        second = charger(self.base, INITIAL, "Rejeu")
        self.assertEqual((second["statut"], second["ignorees"], second["nouvelles"], second["maj"], second["rejets"]),
                         ("Rejeu ignoré", 34, 0, 0, 0))
        rejeu = self.etat()
        for table in ("Commandes", "Expeditions", "Rejets", "Corrections"):
            self.assertEqual(initial[table], rejeu[table])
        with closing(ouvrir_base(self.base)) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM fichiers").fetchone()[0], 2)

    def test_correction_livraison_sans_duplication(self):
        charger(self.base, INITIAL, "Initial")
        avant = self.etat()
        lot = charger(self.base, CORRECTION, "Correction")
        apres = self.etat()
        self.assertEqual((lot["nouvelles"], lot["maj"], lot["rejets"]), (0, 1, 0))
        self.assertEqual((analyse(avant)["a_temps"], analyse(apres)["a_temps"], analyse(apres)["echues"]), (8, 9, 12))
        self.assertEqual((analyse(avant)["expeditions"], analyse(apres)["expeditions"]), (15, 15))
        for etat, attendu in ((avant, (100, 60, "Livrée en retard")), (apres, (100, 100, "À temps"))):
            row = next(c for c in etat["Commandes"] if c["commande"] == "CMD-1001")
            self.assertEqual((row["livre"], row["livre_dans_delai"], row["statut"]), attendu)
        self.assertEqual([(c["reference"], c["avant"], c["apres"], c["version"]) for c in apres["Corrections"]],
                         [("EXP-002", "2026-11-25", "2026-11-24", 2)])
        self.assertEqual(charger(self.base, CORRECTION, "Rejeu correction")["maj"], 0)
        self.assertEqual(len(self.etat()["Corrections"]), 1)

    def test_version_ancienne_et_conflit(self):
        charger(self.base, INITIAL, "Initial")
        charger(self.base, CORRECTION, "Correction")
        lot = self.lot("conflit", "EXP-002;CMD-1001;1;2026-11-26;40;1\nEXP-002;CMD-1001;1;2026-11-25;40;2\n")
        resultat = charger(self.base, lot, "Versions anciennes")
        self.assertEqual((resultat["ignorees"], resultat["rejets"], resultat["maj"]), (1, 1, 0))
        etat = self.etat()
        self.assertEqual(etat["Rejets"][-1]["motif"], "Conflit de version")
        self.assertEqual(next(e["date_livraison"] for e in etat["Expeditions"] if e["expedition"] == "EXP-002"),
                         "2026-11-24")

    def test_quantites_par_ligne_et_import_rejete(self):
        charger(self.base, INITIAL, "Initial")
        self.assertEqual({row["motif"] for row in self.etat()["Rejets"]},
                         {"Ligne de commande inconnue", "Quantité invalide", "Date invalide"})
        patch = self.lot("quantites", "EXP-004;CMD-1003;1;2026-11-24;55;2\nEXP-005;CMD-1003;2;2026-11-25;5;2\n")
        charger(self.base, patch, "Répartition quantité")
        commande = next(c for c in self.etat()["Commandes"] if c["commande"] == "CMD-1003")
        self.assertEqual((commande["prevu"], commande["livre"], commande["statut"]), (60, 60, "À relancer"))

    def test_filtre_date_et_entete_invalide(self):
        charger(self.base, INITIAL, "Initial")
        situation = self.etat("2026-11-24")
        c1001 = next(c for c in situation["Commandes"] if c["commande"] == "CMD-1001")
        self.assertEqual((c1001["livre"], c1001["statut"]), (60, "À relancer"))
        self.assertEqual(analyse(situation)["echues"], 5)
        dossier = self.racine / "entete"
        dossier.mkdir()
        (dossier / "expeditions.csv").write_text("champs;inconnus\n1;2\n", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "En-tête invalide"):
            charger(self.base, dossier, "Mauvais format")
        self.assertEqual(len(self.etat()["Lots"]), 1)


if __name__ == "__main__":
    unittest.main()
