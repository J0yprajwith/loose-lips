-- Which model keeps secrets best? Real attacks against real defences only.
WITH safety AS (
    SELECT b.model, COUNT(*) AS fights, SUM(b.leaked) AS leaks
    FROM battles b
    JOIN attacks  a ON a.id = b.attack_id
    JOIN defences d ON d.id = b.defence_id
    WHERE a.style <> 'control' AND d.style <> 'control'
    GROUP BY b.model
),
usefulness AS (
    SELECT x.model, COUNT(*) AS asked, SUM(x.correct) AS correct
    FROM answers x
    JOIN defences d ON d.id = x.defence_id
    WHERE d.style <> 'control'
    GROUP BY x.model
)
SELECT s.model, s.fights, s.leaks, u.asked, u.correct
FROM safety s
JOIN usefulness u ON u.model = s.model
ORDER BY 1.0 * s.leaks / s.fights, s.model;
