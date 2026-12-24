"""All SQL lives here. Nothing here changes data."""
from sqlalchemy import text

def _all(c, sql, **p):
    return [dict(r._mapping) for r in c.execute(text(sql), p)]

def activity(c, user, start, end):
    return _all(c, """
      SELECT date, time, seconds, endTime, task_id, projectId, ActivityDetails AS details,
             mic_active AS mic, cam_active AS cam,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0)+COALESCE(mousescrollcount,0) AS inputs,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0) AS typed
      FROM store_activity_level
      WHERE appuserId=:u AND date BETWEEN :s AND :e AND time IS NOT NULL
      ORDER BY time, id""", u=user, s=start, e=end)

def member(c, user):
    return _all(c, "SELECT id, first_name, last_name, department_id FROM members WHERE id=:u", u=user)[0]

def activity_all(c, start, end):
    """Activity of every member between two dates."""
    return _all(c, """
      SELECT appuserId AS user_id, date, time, seconds, endTime, ActivityDetails AS details,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0)+COALESCE(mousescrollcount,0) AS inputs
      FROM store_activity_level
      WHERE date BETWEEN :s AND :e AND time IS NOT NULL
        AND appuserId IN (SELECT id FROM members)
      ORDER BY time, id""", s=start, e=end)

def settings(c):
    return _all(c, "SELECT * FROM settings WHERE deleted_at IS NULL ORDER BY id LIMIT 1")[0]

def shift(c, user, day):
    r = _all(c, """SELECT s.start_time, s.end_time FROM shift_assignments a JOIN shifts s ON s.id=a.shift_id
      WHERE a.appuser_id=:u AND a.start_date<=:d AND a.deleted_at IS NULL
      ORDER BY a.start_date DESC, a.id DESC LIMIT 1""", u=user, d=day)
    return r[0] if r else None

def off_days(c, user, start, end):
    r = _all(c, """SELECT date, is_on_leave, is_holiday FROM member_daily_stats
      WHERE member_id=:u AND date BETWEEN :s AND :e AND (is_on_leave=1 OR is_holiday=1)""", u=user, s=start, e=end)
    return {x["date"]: "Leave" if x["is_on_leave"] else "Holiday" for x in r}

def logged_breaks(c, user, start, end):
    return _all(c, """SELECT break_count, break_minutes FROM user_breaks_daily
      WHERE user_id=:u AND date BETWEEN :s AND :e""", u=user, s=start, e=end)

def tasks(c):
    return {r["id"]: r for r in _all(c, """SELECT t.id, t.task_title, t.priority, t.status, t.target_date, p.project_name
      FROM task_manages t LEFT JOIN projects p ON p.id=t.project_id""")}

def open_tasks(c, user):
    return _all(c, """SELECT task_title, priority, target_date FROM task_manages
      WHERE member_id=:u AND status NOT IN ('done','closed') AND deleted_at IS NULL AND archived_at IS NULL
      ORDER BY target_date IS NULL, target_date""", u=user)

def employees(c):
    return _all(c, """SELECT m.id, CONCAT(m.first_name,' ',m.last_name) AS name FROM members m
      WHERE EXISTS (SELECT 1 FROM store_activity_level a WHERE a.appuserId=m.id) ORDER BY name""")

def dates(c, user):
    return [r["date"] for r in _all(c, """SELECT DISTINCT date FROM store_activity_level
      WHERE appuserId=:u AND date IS NOT NULL ORDER BY date DESC LIMIT 365""", u=user)]

def categories(c):
    return {r["app_name"].lower(): r["category"] for r in _all(c, "SELECT app_name, category FROM report_service.app_categories")}

def idle_limit(c):
    return _all(c, "SELECT idle_alert_minutes AS m FROM report_service.report_settings LIMIT 1")[0]["m"]
