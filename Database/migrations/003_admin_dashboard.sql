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
