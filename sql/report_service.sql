-- Optional: a read-only user for the app. It creates no database or table.
-- Run once as an admin user. Replace your_db and choose_a_password.
CREATE USER IF NOT EXISTS 'report_app'@'localhost' IDENTIFIED BY 'choose_a_password';
GRANT SELECT ON your_db.* TO 'report_app'@'localhost';
