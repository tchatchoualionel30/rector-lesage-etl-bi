WITH lignes AS (
    SELECT c.commande, c.ligne, c.site, c.echeance, c.quantite AS prevu,
        COALESCE(SUM(e.quantite), 0) AS livre,
        COALESCE(SUM(CASE WHEN e.date_livraison <= c.echeance THEN e.quantite END), 0) AS livre_dans_delai
    FROM commandes AS c
    LEFT JOIN expeditions AS e ON e.commande = c.commande
        AND e.ligne = c.ligne AND e.date_livraison <= :arrete
    GROUP BY c.commande, c.ligne, c.site, c.echeance, c.quantite
), commandes_agregees AS (
    SELECT commande, site, MAX(echeance) AS echeance,
        SUM(prevu) AS prevu, SUM(livre) AS livre, SUM(livre_dans_delai) AS livre_dans_delai,
        MIN(livre >= prevu) AS complete,
        MIN(livre_dans_delai >= prevu) AS complete_dans_delai
    FROM lignes
    GROUP BY commande, site
)
SELECT commande, site, echeance, prevu, livre, livre_dans_delai,
    CASE WHEN echeance > :arrete THEN 'À venir'
         WHEN complete_dans_delai = 1 THEN 'À temps'
         WHEN complete = 1 THEN 'Livrée en retard'
         ELSE 'À relancer' END AS statut
FROM commandes_agregees
ORDER BY commande;
