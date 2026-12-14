"""
MySQL Database Manager for the Blockchain Voting System.
Handles all database operations: voters, candidates, blocks, votes,
audit logs, elections, and receipts.
"""

import secrets
import string
from contextlib import contextmanager
from datetime import datetime
from typing import Dict, List, Optional

import pymysql
from werkzeug.security import generate_password_hash

from config import Config


class Database:
    """Database connection manager."""

    def __init__(self):
        self.host = Config.MYSQL_HOST
        self.port = Config.MYSQL_PORT
        self.user = Config.MYSQL_USER
        self.password = Config.MYSQL_PASSWORD
        self.database = Config.MYSQL_DATABASE

    # ------------------------------------------------------------------
    # Connection helpers
    # ------------------------------------------------------------------
    def _connect(self):
        return pymysql.connect(
            host=self.host,
            port=self.port,
            user=self.user,
            password=self.password,
            database=self.database,
            charset="utf8mb4",
            cursorclass=pymysql.cursors.DictCursor,
            autocommit=True,
            ssl={"ca": Config.MYSQL_SSL_CA}
    )

    @contextmanager
    def _cursor(self):
        conn = self._connect()
        try:
            with conn.cursor() as cur:
                yield cur
        finally:
            conn.close()

    # ------------------------------------------------------------------
    # Initialization
    # ------------------------------------------------------------------
    def init_db(self):
        self._create_database()
        self._create_tables()
        self._seed_candidates()
        self._seed_voters()
        self._seed_settings()
        self._seed_election()

    def _create_database(self):
        conn = pymysql.connect(
            host=self.host, port=self.port, user=self.user,
            password=self.password, charset="utf8mb4", autocommit=True
        )
        try:
            with conn.cursor() as cur:
                db_name = self.database
                cur.execute(
                    "CREATE DATABASE IF NOT EXISTS `%s` "
                    "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci" % db_name
                )
        finally:
            conn.close()

    def _create_tables(self):
        with self._cursor() as cur:
            cur.execute("""
                CREATE TABLE IF NOT EXISTS voters (
                    voter_id VARCHAR(50) PRIMARY KEY,
                    password_hash VARCHAR(255) NOT NULL,
                    is_admin BOOLEAN DEFAULT FALSE,
                    is_active BOOLEAN DEFAULT TRUE,
                    weight DECIMAL(5,2) DEFAULT 1.00,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS candidates (
                    candidate_id VARCHAR(50) PRIMARY KEY,
                    name VARCHAR(100) NOT NULL,
                    party VARCHAR(100) NOT NULL,
                    bio TEXT,
                    photo_url VARCHAR(500),
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS blocks (
                    block_index INT PRIMARY KEY,
                    timestamp DECIMAL(17, 6) NOT NULL,
                    previous_hash VARCHAR(64) NOT NULL,
                    nonce INT NOT NULL,
                    hash VARCHAR(64) NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS votes (
                    vote_id VARCHAR(36) PRIMARY KEY,
                    voter_id VARCHAR(50) NOT NULL,
                    candidate_id VARCHAR(50) NOT NULL,
                    timestamp DECIMAL(17, 6) NOT NULL,
                    block_index INT NOT NULL,
                    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
                    FOREIGN KEY (candidate_id) REFERENCES candidates(candidate_id),
                    FOREIGN KEY (block_index) REFERENCES blocks(block_index),
                    UNIQUE KEY unique_voter (voter_id)
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS ranked_votes (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    vote_id VARCHAR(36) NOT NULL,
                    voter_id VARCHAR(50) NOT NULL,
                    candidate_id VARCHAR(50) NOT NULL,
                    rank_order INT NOT NULL,
                    timestamp DECIMAL(17, 6) NOT NULL,
                    block_index INT NOT NULL,
                    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
                    FOREIGN KEY (candidate_id) REFERENCES candidates(candidate_id),
                    FOREIGN KEY (block_index) REFERENCES blocks(block_index),
                    UNIQUE KEY unique_ranked_voter (voter_id)
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS settings (
                    setting_key VARCHAR(50) PRIMARY KEY,
                    setting_value TEXT NOT NULL,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS elections (
                    election_id INT AUTO_INCREMENT PRIMARY KEY,
                    title VARCHAR(200) NOT NULL,
                    description TEXT,
                    voting_type VARCHAR(20) DEFAULT 'plurality',
                    start_time DATETIME,
                    end_time DATETIME,
                    is_active BOOLEAN DEFAULT TRUE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS audit_logs (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    voter_id VARCHAR(50),
                    action VARCHAR(50) NOT NULL,
                    details TEXT,
                    ip_address VARCHAR(45),
                    user_agent VARCHAR(500),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS vote_receipts (
                    receipt_code VARCHAR(16) PRIMARY KEY,
                    vote_id VARCHAR(36) NOT NULL,
                    voter_id VARCHAR(50) NOT NULL,
                    block_index INT NOT NULL,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (voter_id) REFERENCES voters(voter_id),
                    FOREIGN KEY (block_index) REFERENCES blocks(block_index)
                )
            """)
            cur.execute("""
                CREATE TABLE IF NOT EXISTS login_attempts (
                    id INT AUTO_INCREMENT PRIMARY KEY,
                    voter_id VARCHAR(50) NOT NULL,
                    ip_address VARCHAR(45) NOT NULL,
                    success BOOLEAN DEFAULT FALSE,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    INDEX idx_login_voter (voter_id),
                    INDEX idx_login_ip (ip_address)
                )
            """)

    def _seed_candidates(self):
        candidates = [
            ("alice", "Alice Johnson", "Progressive Party",
             "Experienced leader focused on education and healthcare reform."),
            ("bob", "Bob Martinez", "Unity Party",
             "Bridge-builder committed to bipartisan cooperation."),
            ("carol", "Carol Nguyen", "Green Alliance",
             "Environmental champion advocating sustainable policies."),
        ]
        with self._cursor() as cur:
            for cid, name, party, bio in candidates:
                cur.execute(
                    """INSERT IGNORE INTO candidates
                       (candidate_id, name, party, bio)
                       VALUES (%s, %s, %s, %s)""",
                    (cid, name, party, bio)
                )

    def _seed_voters(self):
        with self._cursor() as cur:
            for voter_id, pw in Config.DEMO_VOTERS.items():
                is_admin = voter_id in Config.ADMIN_USERS
                cur.execute(
                    """INSERT IGNORE INTO voters
                       (voter_id, password_hash, is_admin, is_active, weight)
                       VALUES (%s, %s, %s, TRUE, 1.00)""",
                    (voter_id, generate_password_hash(pw), is_admin)
                )

    def _seed_settings(self):
        settings = [
            ("mining_difficulty", str(Config.MINING_DIFFICULTY)),
            ("genesis_previous_hash", Config.GENESIS_PREVIOUS_HASH),
            ("registration_open", str(Config.REGISTRATION_OPEN).lower()),
        ]
        with self._cursor() as cur:
            for key, val in settings:
                cur.execute(
                    """INSERT IGNORE INTO settings (setting_key, setting_value)
                       VALUES (%s, %s)""",
                    (key, val)
                )

    def _seed_election(self):
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM elections")
            row = cur.fetchone()
            if row["cnt"] == 0:
                cur.execute(
                    """INSERT INTO elections
                       (title, description, voting_type, is_active)
                       VALUES (%s, %s, %s, TRUE)""",
                    (Config.DEFAULT_ELECTION_TITLE,
                     Config.DEFAULT_ELECTION_DESCRIPTION,
                     Config.DEFAULT_VOTING_TYPE)
                )

    # ------------------------------------------------------------------
    # Voter operations
    # ------------------------------------------------------------------
    def get_voter(self, voter_id: str) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM voters WHERE voter_id = %s", (voter_id,))
            return cur.fetchone()

    def get_all_voters(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM voters ORDER BY created_at")
            return cur.fetchall()

    def create_voter(self, voter_id: str, password: str, is_admin: bool = False) -> bool:
        try:
            with self._cursor() as cur:
                cur.execute(
                    """INSERT INTO voters
                       (voter_id, password_hash, is_admin, is_active, weight)
                       VALUES (%s, %s, %s, TRUE, 1.00)""",
                    (voter_id, generate_password_hash(password), is_admin)
                )
            return True
        except pymysql.err.IntegrityError:
            return False

    def update_voter(self, voter_id: str, **kwargs) -> bool:
        allowed = {"is_active", "is_admin", "weight"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = %s" for k in updates)
        values = list(updates.values()) + [voter_id]
        with self._cursor() as cur:
            cur.execute(f"UPDATE voters SET {set_clause} WHERE voter_id = %s", values)
        return True

    def update_password(self, voter_id: str, new_password: str) -> bool:
        with self._cursor() as cur:
            cur.execute(
                "UPDATE voters SET password_hash = %s WHERE voter_id = %s",
                (generate_password_hash(new_password), voter_id)
            )
        return True

    def delete_voter(self, voter_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("DELETE FROM vote_receipts WHERE voter_id = %s", (voter_id,))
            cur.execute("DELETE FROM ranked_votes WHERE voter_id = %s", (voter_id,))
            cur.execute("DELETE FROM votes WHERE voter_id = %s", (voter_id,))
            cur.execute("DELETE FROM voters WHERE voter_id = %s", (voter_id,))
            return cur.rowcount > 0

    def count_voters(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM voters")
            return cur.fetchone()["cnt"]

    def count_active_voters(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM voters WHERE is_active = TRUE")
            return cur.fetchone()["cnt"]

    # ------------------------------------------------------------------
    # Candidate operations
    # ------------------------------------------------------------------
    def get_candidates(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM candidates WHERE is_active = TRUE ORDER BY candidate_id")
            return cur.fetchall()

    def get_all_candidates(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM candidates ORDER BY candidate_id")
            return cur.fetchall()

    def get_candidate(self, candidate_id: str) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM candidates WHERE candidate_id = %s", (candidate_id,))
            return cur.fetchone()

    def create_candidate(self, candidate_id: str, name: str, party: str,
                         bio: str = "", photo_url: str = "") -> bool:
        try:
            with self._cursor() as cur:
                cur.execute(
                    """INSERT INTO candidates (candidate_id, name, party, bio, photo_url)
                       VALUES (%s, %s, %s, %s, %s)""",
                    (candidate_id, name, party, bio, photo_url)
                )
            return True
        except pymysql.err.IntegrityError:
            return False

    def update_candidate(self, candidate_id: str, **kwargs) -> bool:
        allowed = {"name", "party", "bio", "photo_url", "is_active"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = %s" for k in updates)
        values = list(updates.values()) + [candidate_id]
        with self._cursor() as cur:
            cur.execute(f"UPDATE candidates SET {set_clause} WHERE candidate_id = %s", values)
        return True

    def delete_candidate(self, candidate_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("DELETE FROM candidates WHERE candidate_id = %s", (candidate_id,))
            return cur.rowcount > 0

    def count_candidates(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM candidates WHERE is_active = TRUE")
            return cur.fetchone()["cnt"]

    # ------------------------------------------------------------------
    # Block operations
    # ------------------------------------------------------------------
    def get_last_block(self) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM blocks ORDER BY block_index DESC LIMIT 1")
            return cur.fetchone()

    def get_all_blocks(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM blocks ORDER BY block_index")
            return cur.fetchall()

    def get_block(self, block_index: int) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM blocks WHERE block_index = %s", (block_index,))
            return cur.fetchone()

    def insert_block(self, block_index: int, timestamp: float, previous_hash: str,
                     nonce: int, hash_value: str) -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO blocks (block_index, timestamp, previous_hash, nonce, hash)
                   VALUES (%s, %s, %s, %s, %s)""",
                (block_index, timestamp, previous_hash, nonce, hash_value)
            )

    def count_blocks(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM blocks")
            return cur.fetchone()["cnt"]

    # ------------------------------------------------------------------
    # Vote operations
    # ------------------------------------------------------------------
    def insert_vote(self, vote_id: str, voter_id: str, candidate_id: str,
                    timestamp: float, block_index: int) -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO votes (vote_id, voter_id, candidate_id, timestamp, block_index)
                   VALUES (%s, %s, %s, %s, %s)""",
                (vote_id, voter_id, candidate_id, timestamp, block_index)
            )

    def has_voted(self, voter_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("SELECT 1 FROM votes WHERE voter_id = %s LIMIT 1", (voter_id,))
            return cur.fetchone() is not None

    def get_votes_by_block(self, block_index: int) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE block_index = %s", (block_index,))
            return cur.fetchall()

    def get_all_votes(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM votes ORDER BY timestamp")
            return cur.fetchall()

    def tally_votes(self) -> Dict[str, int]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT candidate_id, COUNT(*) as count
                FROM votes GROUP BY candidate_id
            """)
            rows = cur.fetchall()
            return {row["candidate_id"]: row["count"] for row in rows}

    def tally_weighted_votes(self) -> Dict[str, float]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT v.candidate_id, SUM(vo.weight) as weighted_count
                FROM votes v
                JOIN voters vo ON v.voter_id = vo.voter_id
                GROUP BY v.candidate_id
            """)
            rows = cur.fetchall()
            return {row["candidate_id"]: float(row["weighted_count"]) for row in rows}

    def total_votes(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as total FROM votes")
            result = cur.fetchone()
            return result["total"] if result else 0

    def find_vote_by_voter(self, voter_id: str) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM votes WHERE voter_id = %s", (voter_id,))
            return cur.fetchone()

    # ------------------------------------------------------------------
    # Ranked vote operations
    # ------------------------------------------------------------------
    def insert_ranked_votes(self, voter_id: str, ranked_candidates: List[str],
                            timestamp: float, block_index: int) -> str:
        vote_id = None
        with self._cursor() as cur:
            vote_id = secrets.token_hex(18)
            for rank, cid in enumerate(ranked_candidates, 1):
                cur.execute(
                    """INSERT INTO ranked_votes
                       (vote_id, voter_id, candidate_id, rank_order, timestamp, block_index)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (vote_id, voter_id, cid, rank, timestamp, block_index)
                )
        return vote_id

    def has_ranked_voted(self, voter_id: str) -> bool:
        with self._cursor() as cur:
            cur.execute("SELECT 1 FROM ranked_votes WHERE voter_id = %s LIMIT 1", (voter_id,))
            return cur.fetchone() is not None

    def get_ranked_votes(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT voter_id, candidate_id, rank_order
                FROM ranked_votes ORDER BY voter_id, rank_order
            """)
            return cur.fetchall()

    def tally_ranked_votes(self) -> Dict[str, int]:
        with self._cursor() as cur:
            cur.execute("""
                SELECT candidate_id, COUNT(*) as first_choice_count
                FROM ranked_votes WHERE rank_order = 1
                GROUP BY candidate_id
            """)
            rows = cur.fetchall()
            return {row["candidate_id"]: row["first_choice_count"] for row in rows}

    # ------------------------------------------------------------------
    # Receipt operations
    # ------------------------------------------------------------------
    def create_receipt(self, vote_id: str, voter_id: str, block_index: int) -> str:
        code = secrets.token_urlsafe(12)[:16].upper()
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO vote_receipts (receipt_code, vote_id, voter_id, block_index)
                   VALUES (%s, %s, %s, %s)""",
                (code, vote_id, voter_id, block_index)
            )
        return code

    def verify_receipt(self, receipt_code: str) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute(
                """SELECT r.*, v.candidate_id, v.timestamp as vote_timestamp
                   FROM vote_receipts r
                   JOIN votes v ON r.vote_id = v.vote_id
                   WHERE r.receipt_code = %s""",
                (receipt_code,)
            )
            return cur.fetchone()

    def get_receipt_by_voter(self, voter_id: str) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute(
                """SELECT r.*, v.candidate_id
                   FROM vote_receipts r
                   JOIN votes v ON r.vote_id = v.vote_id
                   WHERE r.voter_id = %s""",
                (voter_id,)
            )
            return cur.fetchone()

    # ------------------------------------------------------------------
    # Audit log operations
    # ------------------------------------------------------------------
    def log_audit(self, voter_id: Optional[str], action: str,
                  details: str = "", ip_address: str = "",
                  user_agent: str = "") -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO audit_logs (voter_id, action, details, ip_address, user_agent)
                   VALUES (%s, %s, %s, %s, %s)""",
                (voter_id, action, details, ip_address, user_agent)
            )

    def get_audit_logs(self, limit: int = 100, offset: int = 0) -> List[dict]:
        with self._cursor() as cur:
            cur.execute(
                """SELECT * FROM audit_logs
                   ORDER BY created_at DESC LIMIT %s OFFSET %s""",
                (limit, offset)
            )
            return cur.fetchall()

    def count_audit_logs(self) -> int:
        with self._cursor() as cur:
            cur.execute("SELECT COUNT(*) as cnt FROM audit_logs")
            return cur.fetchone()["cnt"]

    # ------------------------------------------------------------------
    # Login attempt tracking
    # ------------------------------------------------------------------
    def record_login_attempt(self, voter_id: str, ip_address: str, success: bool) -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO login_attempts (voter_id, ip_address, success)
                   VALUES (%s, %s, %s)""",
                (voter_id, ip_address, success)
            )

    def get_recent_failed_attempts(self, voter_id: str, minutes: int = 5) -> int:
        with self._cursor() as cur:
            cur.execute(
                """SELECT COUNT(*) as cnt FROM login_attempts
                   WHERE voter_id = %s AND success = FALSE
                   AND created_at > DATE_SUB(NOW(), INTERVAL %s MINUTE)""",
                (voter_id, minutes)
            )
            return cur.fetchone()["cnt"]

    def get_recent_failed_attempts_by_ip(self, ip_address: str, minutes: int = 5) -> int:
        with self._cursor() as cur:
            cur.execute(
                """SELECT COUNT(*) as cnt FROM login_attempts
                   WHERE ip_address = %s AND success = FALSE
                   AND created_at > DATE_SUB(NOW(), INTERVAL %s MINUTE)""",
                (ip_address, minutes)
            )
            return cur.fetchone()["cnt"]

    # ------------------------------------------------------------------
    # Election operations
    # ------------------------------------------------------------------
    def get_active_election(self) -> Optional[dict]:
        with self._cursor() as cur:
            cur.execute(
                "SELECT * FROM elections WHERE is_active = TRUE ORDER BY election_id DESC LIMIT 1"
            )
            return cur.fetchone()

    def get_all_elections(self) -> List[dict]:
        with self._cursor() as cur:
            cur.execute("SELECT * FROM elections ORDER BY election_id DESC")
            return cur.fetchall()

    def create_election(self, title: str, description: str, voting_type: str,
                        start_time: Optional[str] = None,
                        end_time: Optional[str] = None) -> int:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO elections (title, description, voting_type, start_time, end_time)
                   VALUES (%s, %s, %s, %s, %s)""",
                (title, description, voting_type, start_time, end_time)
            )
            return cur.lastrowid

    def update_election(self, election_id: int, **kwargs) -> bool:
        allowed = {"title", "description", "voting_type", "start_time", "end_time", "is_active"}
        updates = {k: v for k, v in kwargs.items() if k in allowed}
        if not updates:
            return False
        set_clause = ", ".join(f"{k} = %s" for k in updates)
        values = list(updates.values()) + [election_id]
        with self._cursor() as cur:
            cur.execute(f"UPDATE elections SET {set_clause} WHERE election_id = %s", values)
        return True

    def delete_election(self, election_id: int) -> bool:
        with self._cursor() as cur:
            cur.execute("DELETE FROM elections WHERE election_id = %s", (election_id,))
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Settings operations
    # ------------------------------------------------------------------
    def get_setting(self, key: str) -> Optional[str]:
        with self._cursor() as cur:
            cur.execute("SELECT setting_value FROM settings WHERE setting_key = %s", (key,))
            row = cur.fetchone()
            return row["setting_value"] if row else None

    def set_setting(self, key: str, value: str) -> None:
        with self._cursor() as cur:
            cur.execute(
                """INSERT INTO settings (setting_key, setting_value)
                   VALUES (%s, %s)
                   ON DUPLICATE KEY UPDATE setting_value = VALUES(setting_value)""",
                (key, value)
            )

    def get_all_settings(self) -> Dict[str, str]:
        with self._cursor() as cur:
            cur.execute("SELECT setting_key, setting_value FROM settings")
            rows = cur.fetchall()
            return {row["setting_key"]: row["setting_value"] for row in rows}

    # ------------------------------------------------------------------
    # Dashboard stats
    # ------------------------------------------------------------------
    def get_dashboard_stats(self) -> dict:
        return {
            "total_voters": self.count_voters(),
            "active_voters": self.count_active_voters(),
            "total_candidates": self.count_candidates(),
            "total_votes": self.total_votes(),
            "total_blocks": self.count_blocks(),
            "total_audit_entries": self.count_audit_logs(),
        }
