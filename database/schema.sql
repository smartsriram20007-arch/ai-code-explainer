-- =============================================================================
-- AI Code Explainer — MySQL Database Schema
-- Database: ai_code_explainer
-- Compatible with MySQL 8.0+ / MariaDB 10.6+
-- =============================================================================

CREATE DATABASE IF NOT EXISTS ai_code_explainer
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE ai_code_explainer;

-- -----------------------------------------------------------------------------
-- Table: users
-- Stores registered user accounts with securely hashed passwords.
-- Never store plain-text passwords.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    username VARCHAR(50) NOT NULL UNIQUE,
    email VARCHAR(120) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_users_email (email),
    INDEX idx_users_username (username)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- Table: code_history
-- Stores submitted code snippets and structured AI analysis results per user.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS code_history (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    user_id INT UNSIGNED NOT NULL,
    programming_language VARCHAR(30) NOT NULL,
    mode VARCHAR(20) NOT NULL DEFAULT 'beginner',
    submitted_code MEDIUMTEXT NOT NULL,
    program_summary VARCHAR(500) NOT NULL DEFAULT '',
    explanation MEDIUMTEXT NOT NULL,
    error_analysis MEDIUMTEXT NOT NULL,
    expected_output TEXT NOT NULL,
    result_json LONGTEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_code_history_user
        FOREIGN KEY (user_id) REFERENCES users (id)
        ON DELETE CASCADE
        ON UPDATE CASCADE,
    INDEX idx_code_history_user_created (user_id, created_at DESC),
    INDEX idx_code_history_language (programming_language)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- -----------------------------------------------------------------------------
-- Table: contact_messages
-- Stores submissions from the Contact page.
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS contact_messages (
    id INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(120) NOT NULL,
    subject VARCHAR(150) NOT NULL,
    message TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
