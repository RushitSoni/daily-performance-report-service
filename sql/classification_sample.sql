-- 500 different activities for the Work / Non-work test (MariaDB 10.6+ or MySQL 8+). Read-only.
-- About 70% browser and 30% app titles per department, spread over employees and dates.
-- The order comes from a hash, so every run picks the same rows. Change 'seed-1' for another set.
WITH quota AS (
  SELECT 'PHP' AS department, 150 AS total UNION ALL
  SELECT 'Interns Department', 130 UNION ALL
  SELECT 'Designer', 110 UNION ALL
  SELECT '.net', 97 UNION ALL
  SELECT 'iOS', 13
),
steps AS (  -- every non-idle row, with the title before and after it that day
  SELECT a.id, a.appuserId AS user_id, a.date, a.ActivityDetails AS title, a.task_id,
         COALESCE(TIMESTAMPDIFF(SECOND, a.time, a.endTime), a.seconds, 0) AS seconds,
         LAG(a.ActivityDetails)  OVER w AS prev_title,
         LEAD(a.ActivityDetails) OVER w AS next_title
  FROM store_activity_level a
  WHERE a.time IS NOT NULL AND COALESCE(a.ActivityDetails,'') NOT LIKE 'Idle (app)%'
  WINDOW w AS (PARTITION BY a.appuserId, a.date ORDER BY a.time, a.id)
),
titled AS (  -- titles that say something; counters and digits are ignored to drop near-copies
  SELECT s.*, d.name AS department,
         IF(s.title LIKE '%(web)%', 'web', 'app') AS kind,
         SHA2(TRIM(REGEXP_REPLACE(LOWER(s.title), '[0-9*]+|\\(\\)| +', ' ')), 256) AS same_as
  FROM steps s
  JOIN members m ON m.id = s.user_id
  JOIN departments d ON d.id = m.department_id
  JOIN quota q ON q.department = d.name
  -- iOS has only older plain titles, so it takes those (very short and one-letter junk left out).
  WHERE (s.title REGEXP '\\((web|app)\\) *:'
         OR (d.name = 'iOS' AND CHAR_LENGTH(s.title) >= 6 AND s.title NOT REGEXP '^(.)\\1*$'))
    AND LOWER(s.title) NOT REGEXP ': *(\\([0-9]+\\) *)?new tab( *- *[a-z ]+)?$'
),
different AS (  -- one row for each different title in a department
  SELECT t.*,
         SUM(seconds) OVER (PARTITION BY department, same_as) AS total_seconds,
         ROW_NUMBER() OVER (PARTITION BY department, same_as ORDER BY SHA2(CONCAT(id, 'seed-1'), 256)) AS copy_no
  FROM titled t
),
by_day AS (
  SELECT x.*, SHA2(CONCAT(id, 'seed-1'), 256) AS mix,
         ROW_NUMBER() OVER (PARTITION BY department, kind, user_id, date ORDER BY SHA2(CONCAT(id, 'seed-1'), 256)) AS day_no
  FROM different x WHERE copy_no = 1
),
by_user AS (  -- take turns between employees, and between each employee's dates
  SELECT y.*, ROW_NUMBER() OVER (PARTITION BY department, kind, user_id ORDER BY day_no, mix) AS user_no
  FROM by_day y
),
by_kind AS (
  SELECT z.*, ROW_NUMBER() OVER (PARTITION BY department, kind ORDER BY user_no, mix) AS kind_no
  FROM by_user z
),
picked AS (  -- web up to 70%, app up to 30%; if one runs out, the other fills the quota
  SELECT k.*, q.total,
         ROW_NUMBER() OVER (PARTITION BY k.department
           ORDER BY k.kind_no > ROUND(q.total * IF(k.kind = 'web', 0.7, 0.3)), k.kind_no, k.mix) AS pick_no
  FROM by_kind k JOIN quota q ON q.department = k.department
)
SELECT p.department, p.user_id, p.date, p.kind, p.title,
       tm.task_title AS task, tm.description, pr.project_name AS project, ro.name AS role,
       IF(p.prev_title = p.title, '', LEFT(COALESCE(p.prev_title, ''), 80)) AS before_title,
       IF(p.next_title = p.title, '', LEFT(COALESCE(p.next_title, ''), 80)) AS after_title,
       p.seconds AS seconds
FROM picked p LEFT JOIN task_manages tm ON tm.id = p.task_id
  LEFT JOIN projects pr ON pr.id = tm.project_id
  JOIN members me ON me.id = p.user_id LEFT JOIN roles ro ON ro.id = me.role_id
WHERE p.pick_no <= p.total
ORDER BY p.department, p.mix;
