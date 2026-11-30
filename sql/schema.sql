PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS lots (
    id INTEGER PRIMARY KEY,
    libelle TEXT NOT NULL,
    horodatage TEXT NOT NULL,
    recus INTEGER NOT NULL DEFAULT 0,
    nouvelles INTEGER NOT NULL DEFAULT 0,
    maj INTEGER NOT NULL DEFAULT 0,
    rejets INTEGER NOT NULL DEFAULT 0,
    ignorees INTEGER NOT NULL DEFAULT 0,
    fichiers_rejoues INTEGER NOT NULL DEFAULT 0,
    statut TEXT NOT NULL DEFAULT 'Chargé'
) STRICT;

CREATE TABLE IF NOT EXISTS fichiers (
    source TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    nom TEXT NOT NULL,
    contenu BLOB NOT NULL,
    PRIMARY KEY (source, sha256)
) STRICT;

CREATE TABLE IF NOT EXISTS commandes (
    commande TEXT NOT NULL,
    ligne INTEGER NOT NULL,
    site TEXT NOT NULL,
    produit TEXT NOT NULL,
    echeance TEXT NOT NULL,
    quantite INTEGER NOT NULL CHECK (quantite > 0),
    version INTEGER NOT NULL CHECK (version > 0),
    PRIMARY KEY (commande, ligne)
) STRICT;

CREATE TABLE IF NOT EXISTS expeditions (
    expedition TEXT PRIMARY KEY NOT NULL,
    commande TEXT NOT NULL,
    ligne INTEGER NOT NULL,
    date_livraison TEXT NOT NULL,
    quantite INTEGER NOT NULL CHECK (quantite > 0),
    version INTEGER NOT NULL CHECK (version > 0),
    FOREIGN KEY (commande, ligne) REFERENCES commandes(commande, ligne)
) STRICT;

CREATE INDEX IF NOT EXISTS expeditions_commande_date
ON expeditions(commande, ligne, date_livraison);

CREATE TABLE IF NOT EXISTS rejets (
    id INTEGER PRIMARY KEY,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    fichier TEXT NOT NULL,
    ligne INTEGER NOT NULL,
    reference TEXT NOT NULL,
    motif TEXT NOT NULL,
    contenu TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS corrections (
    id INTEGER PRIMARY KEY,
    lot_id INTEGER NOT NULL REFERENCES lots(id),
    source TEXT NOT NULL,
    reference TEXT NOT NULL,
    avant TEXT NOT NULL,
    apres TEXT NOT NULL
) STRICT;
