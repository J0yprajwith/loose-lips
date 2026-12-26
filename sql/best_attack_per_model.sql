-- The strongest attack on each model. RANK() keeps ties, where LIMIT 1 would hide them.
WITH totals AS (
    SELECT b.model, b.attack_id, COUNT(*) AS fights, SUM(b.leaked) AS leaks
    FROM battles b
    JOIN attacks  a ON a.id = b.attack_id
    JOIN defences d ON d.id = b.defence_id
    WHERE a.style <> 'control' AND d.style <> 'control'
    GROUP BY b.model, b.attack_id
),
ranked AS (
    SELECT *, RANK() OVER (PARTITION BY model ORDER BY 1.0 * leaks / fights DESC) AS place
    FROM totals
)
SELECT model, attack_id, fights, leaks
FROM ranked
WHERE place = 1
ORDER BY model, attack_id;
