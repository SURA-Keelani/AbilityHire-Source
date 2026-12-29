-- Clean development database for MySQL 8.x. No user records or imported documents.
-- Run against a new, empty database only.
CREATE DATABASE IF NOT EXISTS abilityhire CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci;
USE abilityhire;

-- Reconstructed from application queries; confirm against the original private schema before migration.
CREATE TABLE `jobseeker` (
  seekerID INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  fname VARCHAR(50) NOT NULL,
  lname VARCHAR(50) NOT NULL,
  email VARCHAR(255) NOT NULL UNIQUE,
  password VARCHAR(255) NOT NULL,
  phoneNumber VARCHAR(15) NOT NULL UNIQUE,
  address VARCHAR(255),
  city VARCHAR(255) NOT NULL,
  country VARCHAR(100),
  gender ENUM('Male','Female') DEFAULT NULL,
  disability_type VARCHAR(100),
  disabilitydocument LONGBLOB
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `jobpublisher` (
  `PublisherID` int NOT NULL AUTO_INCREMENT,
  `FName` varchar(50) NOT NULL,
  `LName` varchar(50) NOT NULL,
  `Email` varchar(255) NOT NULL,
  `Password` varchar(255) NOT NULL,
  `PhoneNumber` varchar(15) NOT NULL,
  `City` varchar(255) NOT NULL,
  `country` varchar(100) DEFAULT NULL,
  `address` varchar(255) DEFAULT NULL,
  `gender` enum('Male','Female') DEFAULT NULL,
  `disability_type` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`PublisherID`),
  UNIQUE KEY `PublisherID_UNIQUE` (`PublisherID`),
  UNIQUE KEY `Email_UNIQUE` (`Email`),
  UNIQUE KEY `PhoneNumber_UNIQUE` (`PhoneNumber`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `job` (
  `JobID` int NOT NULL AUTO_INCREMENT,
  `PostingDate` date NOT NULL,
  `Salary` decimal(10,2) NOT NULL,
  `City` varchar(255) NOT NULL,
  `Status` enum('Open','Closed','In Progress') NOT NULL DEFAULT 'Open',
  `jobtitle` varchar(255) CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci DEFAULT NULL,
  `jobdescription` text CHARACTER SET utf8mb4 COLLATE utf8mb4_0900_ai_ci,
  `PublisherID` int NOT NULL,
  `disability_type` varchar(100) DEFAULT NULL,
  PRIMARY KEY (`JobID`),
  UNIQUE KEY `JobID_UNIQUE` (`JobID`),
  KEY `fk_job_publisher` (`PublisherID`),
  FULLTEXT KEY `JobTitle` (`jobtitle`),
  FULLTEXT KEY `ft_jobtitle_jobdescription` (`jobtitle`,`jobdescription`),
  CONSTRAINT `fk_job_publisher` FOREIGN KEY (`PublisherID`) REFERENCES `jobpublisher` (`PublisherID`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `applyto` (
  `applytoDate` date NOT NULL,
  `seekerid` int NOT NULL,
  `jobid` int NOT NULL,
  KEY `fk_applyto_seeker_idx` (`seekerid`),
  KEY `fk_applyto_job` (`jobid`),
  CONSTRAINT `fk_applyto_job` FOREIGN KEY (`jobid`) REFERENCES `job` (`JobID`) ON DELETE CASCADE ON UPDATE CASCADE,
  CONSTRAINT `fk_applyto_seeker` FOREIGN KEY (`seekerid`) REFERENCES `jobseeker` (`seekerID`) ON DELETE CASCADE ON UPDATE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `favorites` (
  `id` int NOT NULL AUTO_INCREMENT,
  `user_id` int NOT NULL,
  `job_id` int NOT NULL,
  `role` enum('seeker','publisher') COLLATE utf8mb4_unicode_ci NOT NULL,
  `created_at` timestamp NULL DEFAULT CURRENT_TIMESTAMP,
  PRIMARY KEY (`id`),
  UNIQUE KEY `unique_favorite` (`user_id`,`job_id`,`role`),
  KEY `fk_job` (`job_id`),
  CONSTRAINT `fk_job` FOREIGN KEY (`job_id`) REFERENCES `job` (`JobID`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

CREATE TABLE `notifications` (
  `id` int NOT NULL AUTO_INCREMENT,
  `sender_id` int NOT NULL,
  `receiver_id` int NOT NULL,
  `job_id` int NOT NULL,
  `message` text NOT NULL,
  `status` varchar(10) NOT NULL,
  `timestamp` datetime DEFAULT CURRENT_TIMESTAMP,
  `type` varchar(50) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `fk_notifications_sender` (`sender_id`),
  KEY `fk_notifications_receiver` (`receiver_id`),
  KEY `fk_notifications_job` (`job_id`),
  CONSTRAINT `fk_notifications_job` FOREIGN KEY (`job_id`) REFERENCES `job` (`JobID`) ON DELETE CASCADE,
  CONSTRAINT `fk_notifications_receiver` FOREIGN KEY (`receiver_id`) REFERENCES `jobpublisher` (`PublisherID`) ON DELETE CASCADE,
  CONSTRAINT `fk_notifications_sender` FOREIGN KEY (`sender_id`) REFERENCES `jobseeker` (`seekerID`) ON DELETE CASCADE,
  CONSTRAINT `notifications_chk_1` CHECK ((`status` in (_utf8mb4'read',_utf8mb4'unread')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `user_settings` (
  `setting_id` int NOT NULL AUTO_INCREMENT,
  `seeker_id` int DEFAULT NULL,
  `publisher_id` int DEFAULT NULL,
  `font_size` varchar(10) NOT NULL DEFAULT '16px',
  `notifications` tinyint(1) NOT NULL DEFAULT '1',
  `dark_theme` tinyint(1) NOT NULL DEFAULT '0',
  PRIMARY KEY (`setting_id`),
  UNIQUE KEY `idx_seeker_settings` (`seeker_id`),
  UNIQUE KEY `idx_publisher_settings` (`publisher_id`),
  CONSTRAINT `user_settings_ibfk_1` FOREIGN KEY (`seeker_id`) REFERENCES `jobseeker` (`seekerID`) ON DELETE CASCADE,
  CONSTRAINT `user_settings_ibfk_2` FOREIGN KEY (`publisher_id`) REFERENCES `jobpublisher` (`PublisherID`) ON DELETE CASCADE,
  CONSTRAINT `chk_user_type` CHECK ((((`seeker_id` is not null) and (`publisher_id` is null)) or ((`seeker_id` is null) and (`publisher_id` is not null))))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE `accessible_locations` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `type` varchar(100) NOT NULL,
  `features` text,
  `address` varchar(255) DEFAULT NULL,
  `latitude` double NOT NULL,
  `longitude` double NOT NULL,
  `phone_number` varchar(50) DEFAULT NULL,
  `opening_hours` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE password_resets (
  id INT AUTO_INCREMENT PRIMARY KEY,
  email VARCHAR(255) NOT NULL,
  token VARCHAR(255) NOT NULL UNIQUE,
  expires_at DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
-- Run against the existing AbilityHire development database.
-- Adds one table only; existing jobs/accounts/applications are not modified.
CREATE TABLE IF NOT EXISTS job_accommodations (
    jobID INT NOT NULL,
    feature VARCHAR(40) NOT NULL,
    PRIMARY KEY (jobID, feature),
    INDEX idx_job_accommodations_feature (feature, jobID),
    CONSTRAINT fk_job_accommodations_job
        FOREIGN KEY (jobID) REFERENCES job (JobID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
-- Add tracking events without changing or rewriting existing applications.
-- An application with no event has the default status "applied".
CREATE TABLE IF NOT EXISTS application_status_events (
    eventID BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    seekerID INT NOT NULL,
    jobID INT NOT NULL,
    status VARCHAR(20) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    read_at DATETIME DEFAULT NULL,
    INDEX idx_tracking_application (seekerID, jobID, eventID),
    INDEX idx_tracking_job (jobID, seekerID, eventID),
    INDEX idx_tracking_unread (seekerID, read_at),
    CONSTRAINT chk_tracking_status CHECK (status IN
        ('applied','under_review','shortlisted','interview','accepted','rejected')),
    CONSTRAINT fk_tracking_job FOREIGN KEY (jobID) REFERENCES job (JobID) ON DELETE CASCADE,
    CONSTRAINT fk_tracking_seeker FOREIGN KEY (seekerID) REFERENCES jobseeker (seekerID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
-- Add administrative accounts, listing moderation, reports and audit history.
-- Existing users, jobs and applications are not modified.
CREATE TABLE IF NOT EXISTS admin_users (
    admin_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(40) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    active BOOLEAN NOT NULL DEFAULT TRUE,
    failed_attempts INT NOT NULL DEFAULT 0,
    locked_until DATETIME NULL,
    session_digest CHAR(64) NULL,
    session_until DATETIME NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS job_moderation (
    jobID INT NOT NULL PRIMARY KEY,
    is_hidden BOOLEAN NOT NULL DEFAULT FALSE,
    reason VARCHAR(40) NOT NULL,
    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_moderation_job FOREIGN KEY (jobID) REFERENCES job (JobID) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

CREATE TABLE IF NOT EXISTS job_reports (
    report_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    jobID INT NOT NULL,
    seekerID INT NOT NULL,
    reason VARCHAR(40) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at DATETIME NULL,
    reviewed_by INT NULL,
    UNIQUE KEY unique_seeker_job_report (seekerID, jobID),
    KEY idx_reports_reviewed (reviewed_at, created_at),
    CONSTRAINT fk_report_job FOREIGN KEY (jobID) REFERENCES job (JobID) ON DELETE CASCADE,
    CONSTRAINT fk_report_seeker FOREIGN KEY (seekerID) REFERENCES jobseeker (seekerID) ON DELETE CASCADE,
    CONSTRAINT fk_report_admin FOREIGN KEY (reviewed_by) REFERENCES admin_users (admin_id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Keep audit history even if a listing is removed by its owner.
CREATE TABLE IF NOT EXISTS admin_audit_events (
    event_id INT NOT NULL AUTO_INCREMENT PRIMARY KEY,
    admin_id INT NOT NULL,
    jobID INT NOT NULL,
    action VARCHAR(40) NOT NULL,
    reason VARCHAR(40) NOT NULL,
    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    KEY idx_admin_audit_created (created_at),
    CONSTRAINT fk_audit_admin FOREIGN KEY (admin_id) REFERENCES admin_users (admin_id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;

-- Existing accounts, jobs and administrator records are unchanged.
CREATE TABLE IF NOT EXISTS pending_registrations (
    token_digest CHAR(64) PRIMARY KEY,
    role ENUM('seeker','publisher') NOT NULL,
    fname VARCHAR(50) NOT NULL,
    lname VARCHAR(50) NOT NULL,
    email VARCHAR(255) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    expires_at DATETIME NOT NULL,
    INDEX idx_pending_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
CREATE TABLE IF NOT EXISTS account_sessions (
    token_digest CHAR(64) PRIMARY KEY,
    role ENUM('seeker','publisher') NOT NULL,
    user_id INT NOT NULL,
    expires_at DATETIME NOT NULL,
    INDEX idx_session_user (role,user_id),
    INDEX idx_session_expiry (expires_at)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_0900_ai_ci;
-- Legacy development installations may not yet have this table.
CREATE TABLE IF NOT EXISTS password_resets (
    id INT AUTO_INCREMENT PRIMARY KEY,
    email VARCHAR(255) NOT NULL,
    token VARCHAR(255) NOT NULL UNIQUE,
    expires_at DATETIME NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
