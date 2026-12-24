"""All SQL lives here. Nothing here changes data."""
from sqlalchemy import text  #SQLAlchemy's text() tells SQLAlchemy that the supplied string is a SQL query.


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
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0) AS typed
      FROM store_activity_level
      WHERE appuserId=:u AND date BETWEEN :s AND :e AND time IS NOT NULL
      ORDER BY time, id""", u=user, s=start, e=end)

#: Get basic information about one employee.
#Why [0]? Remember, _all() always returns a list. Even if SQL returns just one employee
def member(c, user):
    return _all(c, "SELECT id, first_name, last_name, department_id FROM members WHERE id=:u", u=user)[0]

#renames appuserId to user_id
#Only include activity records whose appuserId exists in the list of member IDs.
#Rank among everyone
def activity_all(c, start, end):
    """Activity of every member between two dates."""
    return _all(c, """
      SELECT appuserId AS user_id, date, time, seconds, endTime, ActivityDetails AS details,
             COALESCE(keyboardinputcount,0)+COALESCE(mouseclickcount,0)+COALESCE(mousescrollcount,0) AS inputs
      FROM store_activity_level
      WHERE date BETWEEN :s AND :e AND time IS NOT NULL
        AND appuserId IN (SELECT id FROM members)
      ORDER BY time, id""", s=start, e=end)

#Instead of permanently deleting a record, the application marks it as deleted using a timestamp.
#fetches all columns from the settings table, excluding soft-deleted records
def settings(c):
    return _all(c, "SELECT * FROM settings WHERE deleted_at IS NULL ORDER BY id LIMIT 1")[0]

#Find which shift was assigned to an employee on a particular date.
#This is important when calculating working hours, late arrival, and shift coverage.
def shift(c, user, day):
    r = _all(c, """SELECT s.start_time, s.end_time FROM shift_assignments a JOIN shifts s ON s.id=a.shift_id
      WHERE a.appuser_id=:u AND a.start_date<=:d AND a.deleted_at IS NULL
      ORDER BY a.start_date DESC, a.id DESC LIMIT 1""", u=user, d=day)
    return r[0] if r else None

#Find dates when an employee was on leave or had a holiday.
def off_days(c, user, start, end):
    r = _all(c, """SELECT date, is_on_leave, is_holiday FROM member_daily_stats
      WHERE member_id=:u AND date BETWEEN :s AND :e AND (is_on_leave=1 OR is_holiday=1)""", u=user, s=start, e=end)
    return {x["date"]: "Leave" if x["is_on_leave"] else "Holiday" for x in r}

def logged_breaks(c, user, start, end):
    return _all(c, """SELECT break_count, break_minutes FROM user_breaks_daily
      WHERE user_id=:u AND date BETWEEN :s AND :e""", u=user, s=start, e=end)

#returns a dictionary of dictionaries, not a list
def tasks(c):
    return {r["id"]: r for r in _all(c, """SELECT t.id, t.task_title, t.priority, t.status, t.target_date, p.project_name
      FROM task_manages t LEFT JOIN projects p ON p.id=t.project_id""")}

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

#Fetch application categories
def categories(c):
    return {r["app_name"].lower(): r["category"] for r in _all(c, "SELECT app_name, category FROM report_service.app_categories")}

#Fetch the idle alert threshold
def idle_limit(c):
    return _all(c, "SELECT idle_alert_minutes AS m FROM report_service.report_settings LIMIT 1")[0]["m"]
