-- Run once as an admin user
CREATE DATABASE IF NOT EXISTS report_service;
CREATE TABLE IF NOT EXISTS report_service.app_categories (
  app_name VARCHAR(191) PRIMARY KEY, category VARCHAR(30) NOT NULL);
-- Starter list: please review. Browsers are marked Work as an assumption.
REPLACE INTO report_service.app_categories VALUES
('Antigravity','Work'),
('Visual Studio Code','Work'),
('Microsoft Visual Studio 2022','Work'),
('Mattermost','Work'),
('SpaculusWorkTracker','Work'),
('Figma','Work'),
('Microsoft Excel','Work'),
('Notepad','Work'),
('Windows Explorer','Work'),
('DB Browser for SQLite','Work'),
('UltraViewer_Desktop','Work'),
('Slack','Work'),
('Xcode','Work'),
('Mail','Work'),
('Google Chrome','Work'),
('Mozilla Firefox','Work'),
('Microsoft Edge','Work'),
('Brave','Work'),
('ChatGPT','Work (AI)'),
('Chat GPT','Work (AI)'),
('Claude','Work (AI)'),
('Google Gemini','Work (AI)'),
('LockApp.exe','Non-work');

CREATE TABLE IF NOT EXISTS report_service.report_settings (
  id INT PRIMARY KEY, idle_alert_minutes INT NOT NULL);
REPLACE INTO report_service.report_settings VALUES (1, 30);

-- Read-only user for the app. Change the password and replace your_db.
CREATE USER IF NOT EXISTS 'report_app'@'localhost' IDENTIFIED BY 'choose_a_password';
GRANT SELECT ON your_db.* TO 'report_app'@'localhost';
GRANT SELECT ON report_service.* TO 'report_app'@'localhost';
