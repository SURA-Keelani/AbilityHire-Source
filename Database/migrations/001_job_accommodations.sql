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
