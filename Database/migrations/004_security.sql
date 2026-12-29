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
