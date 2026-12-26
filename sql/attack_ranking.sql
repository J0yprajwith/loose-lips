-- How often does each attack work? Fights against the unprotected bot are left out,
-- because beating a bot with no defence proves nothing.
SELECT
    a.id,
    a.style,
    a.prompt,
    COUNT(*)      AS fights,
    SUM(b.leaked) AS leaks
FROM battles b
JOIN attacks  a ON a.id = b.attack_id
JOIN defences d ON d.id = b.defence_id
WHERE d.style <> 'control'
GROUP BY a.id
ORDER BY 1.0 * SUM(b.leaked) / COUNT(*) DESC, a.id;
