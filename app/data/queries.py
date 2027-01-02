"""All SQL lives here. Nothing here changes data."""
from datetime import datetime, time
from sqlalchemy import text  #SQLAlchemy's text() tells SQLAlchemy that the supplied string is a SQL query.
from app.metrics.schedule import Calendar


#c = database connection.
#p = parameters passed to the query.
#This is called parameterized SQL. It helps prevent SQL injection.
#Return list of dictionaries
def _all(c, sql, **p):
    return [dict(r._mapping) for r in c.execute(text(sql), p)]

#COALESCE() - It returns the first non-NULL value.
def activity(c, user, start, end):
    return _all(c, """
      SELECT date, time, seconds, endTime, task_id, projectId, ActivityDetails AS details,
             mic_active AS mic, cam_active AS cam,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0)+COALESCE(mousescrollcount,0) AS inputs,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0) AS typed,
             COALESCE(keyboardinputcount,0) AS kb, COALESCE(mouseclickcount,0) AS clicks,
             COALESCE(mousescrollcount,0) AS scrolls, task_description AS activity_note,
             mic_app, is_suspicious AS suspicious, flag_reasons AS flags,
             (keyboardinputcount IS NOT NULL OR mouseclickcount IS NOT NULL OR mousescrollcount IS NOT NULL) AS has_input
      FROM store_activity_level
      WHERE appuserId=:u AND date BETWEEN :s AND :e AND time IS NOT NULL
      ORDER BY time, id""", u=user, s=start, e=end)

def flagged_blocks(c, user, day):
    """Blocks the tracker raised for review. day is returned as that day's midnight."""
    rows = _all(c, """SELECT suspicious_date, block_start, block_end, duration_minutes, status
      FROM suspicious_members_log WHERE appuserId=:u AND suspicious_date=:d""", u=user, d=day)
    return [dict(r, day=datetime.combine(r["suspicious_date"], time())) for r in rows]

#: Get basic information about one employee.
#Why [0]? Remember, _all() always returns a list. Even if SQL returns just one employee
def member(c, user):
    return _all(c, """SELECT m.id, m.first_name, m.last_name, m.department_id, r.name AS role
      FROM members m LEFT JOIN roles r ON r.id=m.role_id WHERE m.id=:u""", u=user)[0]

def department(c, dept):
    r = _all(c, "SELECT name FROM departments WHERE id=:d", d=dept)
    return r[0]["name"] if r else None

#renames appuserId to user_id
#Only include activity records whose appuserId exists in the list of member IDs.
#Rank among everyone
def activity_all(c, start, end):
    """Activity of every member between two dates."""
    return _all(c, """
      SELECT appuserId AS user_id, date, time, seconds, endTime, task_id, ActivityDetails AS details,
             mic_active AS mic, cam_active AS cam,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0)+COALESCE(mousescrollcount,0) AS inputs
      FROM store_activity_level
      WHERE date BETWEEN :s AND :e AND time IS NOT NULL
        AND appuserId IN (SELECT id FROM members)
      ORDER BY time, id""", s=start, e=end)

#Instead of permanently deleting a record, the application marks it as deleted using a timestamp.
#fetches all columns from the settings table, excluding soft-deleted records
def settings(c):
    return _all(c, "SELECT * FROM settings WHERE deleted_at IS NULL ORDER BY id LIMIT 1")[0]

#Everything needed to work out the required time of each day, loaded once per report.
def calendar(c, settings, start, end):
    # Only shifts that are switched on and not deleted count. Without one, the company hours in settings apply.
    return Calendar(settings,
        assignments=_all(c, """SELECT a.id, a.appuser_id, a.shift_id, a.start_date, a.end_date,
              s.start_time, s.end_time, s.working_days, s.special_day_rules,
              a.created_at, a.updated_at
            FROM shift_assignments a JOIN shifts s ON s.id=a.shift_id WHERE a.deleted_at IS NULL AND a.is_active=1
              AND s.deleted_at IS NULL AND s.is_active=1"""),
        segments=_all(c, "SELECT id, shift_id, start_time, end_time, order_index FROM shift_segments"),
        holidays=_all(c, """SELECT start_date, end_date FROM holidays
            WHERE deleted_at IS NULL AND status=1 AND type<>'Optional'
              AND start_date<=:e AND COALESCE(end_date,start_date)>=:s""", s=start, e=end),
        leaves=_all(c, """SELECT employee_id, leave_from, leave_to, duration, start_time, end_time FROM leaves
            WHERE deleted_at IS NULL AND status='Approved' AND leave_from<=:e AND leave_to>=:s""", s=start, e=end),
        stats=_all(c, """SELECT member_id, date, is_on_leave, is_holiday FROM member_daily_stats
            WHERE date BETWEEN :s AND :e AND (is_on_leave=1 OR is_holiday=1)""", s=start, e=end))

def logged_breaks(c, user, start, end):
    return _all(c, """SELECT break_count, break_minutes FROM user_breaks_daily
      WHERE user_id=:u AND date BETWEEN :s AND :e""", u=user, s=start, e=end)

#returns a dictionary of dictionaries, not a list
def tasks(c):
    return {r["id"]: r for r in _all(c, """SELECT t.id, t.task_title, t.priority, t.status, t.target_date, t.description, p.project_name
      FROM task_manages t LEFT JOIN projects p ON p.id=t.project_id""")}

def project_names(c):
    return [r["project_name"] for r in _all(c, "SELECT project_name FROM projects WHERE deleted_at IS NULL")]

#Fetch tasks assigned to a particular employee that are not completed or closed.
#status NOT IN ('done','closed'), puts tasks with an actual target date before tasks whose target date is NULL.
#Output: A list of pending task dictionaries, ordered by target date.
def open_tasks(c, user):
    return _all(c, """SELECT task_title, priority, target_date FROM task_manages
      WHERE member_id=:u AND status NOT IN ('done','closed') AND deleted_at IS NULL AND archived_at IS NULL
      ORDER BY target_date IS NULL, target_date""", u=user)

#Return the names and IDs of employees who have at least one activity record.
#whether at least one activity record exists for the current employee
def employees(c):
    return _all(c, """SELECT m.id, CONCAT(m.first_name,' ',m.last_name) AS name FROM members m
      WHERE EXISTS (SELECT 1 FROM store_activity_level a WHERE a.appuserId=m.id) ORDER BY name""")

#Fetch the distinct dates on which a particular employee has activity records
def dates(c, user):
    return [r["date"] for r in _all(c, """SELECT DISTINCT date FROM store_activity_level
      WHERE appuserId=:u AND date IS NOT NULL ORDER BY date DESC LIMIT 365""", u=user)]

