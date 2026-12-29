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
