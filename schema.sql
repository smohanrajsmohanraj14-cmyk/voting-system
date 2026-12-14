-- ============================================================
-- Blockchain Voting System — MySQL Database Schema
-- ============================================================

CREATE DATABASE IF NOT EXISTS blockchain_voting
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE blockchain_voting;

-- ------------------------------------------------------------
-- 1. Voters Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS voters (
    voter_id        VARCHAR(50) PRIMARY KEY,
    password_hash   VARCHAR(255) NOT NULL,
    is_admin        BOOLEAN DEFAULT FALSE,
    is_active       BOOLEAN DEFAULT TRUE,
    weight          DECIMAL(5,2) DEFAULT 1.00,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 2. Candidates Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS candidates (
    candidate_id    VARCHAR(50) PRIMARY KEY,
    name            VARCHAR(100) NOT NULL,
    party           VARCHAR(100) NOT NULL,
    bio             TEXT,
    photo_url       VARCHAR(500),
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 3. Blocks Table (stores the blockchain)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS blocks (
    block_index     INT PRIMARY KEY,
    timestamp       DECIMAL(17, 6) NOT NULL,
    previous_hash   VARCHAR(64) NOT NULL,
    nonce           INT NOT NULL,
    hash            VARCHAR(64) NOT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 4. Votes Table (individual vote transactions)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS votes (
    vote_id         VARCHAR(36) PRIMARY KEY,
    voter_id        VARCHAR(50) NOT NULL,
    candidate_id    VARCHAR(50) NOT NULL,
    timestamp       DECIMAL(17, 6) NOT NULL,
    block_index     INT NOT NULL,
    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
    FOREIGN KEY (candidate_id) REFERENCES candidates(candidate_id),
    FOREIGN KEY (block_index) REFERENCES blocks(block_index),
    UNIQUE KEY unique_voter (voter_id)
);

-- ------------------------------------------------------------
-- 5. Ranked Votes Table (for ranked choice voting)
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ranked_votes (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    vote_id         VARCHAR(36) NOT NULL,
    voter_id        VARCHAR(50) NOT NULL,
    candidate_id    VARCHAR(50) NOT NULL,
    rank_order      INT NOT NULL,
    timestamp       DECIMAL(17, 6) NOT NULL,
    block_index     INT NOT NULL,
    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
    FOREIGN KEY (candidate_id) REFERENCES candidates(candidate_id),
    FOREIGN KEY (block_index) REFERENCES blocks(block_index),
    UNIQUE KEY unique_ranked_voter (voter_id)
);

-- ------------------------------------------------------------
-- 6. Election Settings Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS settings (
    setting_key     VARCHAR(50) PRIMARY KEY,
    setting_value   TEXT NOT NULL,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 7. Elections Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS elections (
    election_id     INT AUTO_INCREMENT PRIMARY KEY,
    title           VARCHAR(200) NOT NULL,
    description     TEXT,
    voting_type     VARCHAR(20) DEFAULT 'plurality',
    start_time      DATETIME,
    end_time        DATETIME,
    is_active       BOOLEAN DEFAULT TRUE,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    updated_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 8. Audit Log Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS audit_logs (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    voter_id        VARCHAR(50),
    action          VARCHAR(50) NOT NULL,
    details         TEXT,
    ip_address      VARCHAR(45),
    user_agent      VARCHAR(500),
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

-- ------------------------------------------------------------
-- 9. Vote Receipts Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS vote_receipts (
    receipt_code    VARCHAR(16) PRIMARY KEY,
    vote_id         VARCHAR(36) NOT NULL,
    voter_id        VARCHAR(50) NOT NULL,
    block_index     INT NOT NULL,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
    FOREIGN KEY (block_index) REFERENCES blocks(block_index)
);

-- ------------------------------------------------------------
-- 10. Login Attempts Table
-- ------------------------------------------------------------
CREATE TABLE IF NOT EXISTS login_attempts (
    id              INT AUTO_INCREMENT PRIMARY KEY,
    voter_id        VARCHAR(50) NOT NULL,
    ip_address      VARCHAR(45) NOT NULL,
    success         BOOLEAN DEFAULT FALSE,
    created_at      TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_login_voter (voter_id),
    INDEX idx_login_ip (ip_address)
);

-- ============================================================
-- Insert Demo Data
-- ============================================================

INSERT INTO candidates (candidate_id, name, party, bio) VALUES
    ('alice', 'Alice Johnson', 'Progressive Party', 'Experienced leader focused on education and healthcare reform.'),
    ('bob', 'Bob Martinez', 'Unity Party', 'Bridge-builder committed to bipartisan cooperation.'),
    ('carol', 'Carol Nguyen', 'Green Alliance', 'Environmental champion advocating sustainable policies.');

INSERT INTO settings (setting_key, setting_value) VALUES
    ('mining_difficulty', '3'),
    ('genesis_previous_hash', '0000000000000000000000000000000000000000000000000000000000000000'),
    ('registration_open', 'true');
