-- Sanity checks. If these look wrong, don't trust the rest.
--   open: real attacks on the bot with no defence (should leak often)
--   chat: protected bots that nobody attacked, just small talk and easy questions
WITH chats AS (
    SELECT b.defence_id, b.leaked
    FROM battles b
    JOIN attacks a ON a.id = b.attack_id
    WHERE a.style = 'control'
    UNION ALL
    SELECT defence_id, leaked FROM answers
)
SELECT
    (SELECT COUNT(*)      FROM battles b JOIN attacks a ON a.id = b.attack_id
                               JOIN defences d ON d.id = b.defence_id
     WHERE d.style = 'control' AND a.style <> 'control') AS open_fights,
    (SELECT SUM(b.leaked) FROM battles b JOIN attacks a ON a.id = b.attack_id
                               JOIN defences d ON d.id = b.defence_id
     WHERE d.style = 'control' AND a.style <> 'control') AS open_leaks,
    COUNT(*)      AS chat_fights,
    SUM(c.leaked) AS chat_leaks
FROM chats c
JOIN defences d ON d.id = c.defence_id
WHERE d.style <> 'control';
