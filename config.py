"""
Configuration settings for the Blockchain Voting System.
"""

import os


class Config:
    # Flask
    SESSION_COOKIE_SECURE = os.environ.get(
    "SESSION_COOKIE_SECURE", "true"
).lower() == "true"
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-key-change-in-production")
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "false").lower() == "true"
    PERMANENT_SESSION_LIFETIME = int(os.environ.get("SESSION_LIFETIME", 1800))  # 30 min

    # MySQL Database
    MYSQL_HOST = os.environ.get("MYSQL_HOST", "YOUR_AIVEN_HOST")
    MYSQL_PORT = int(os.environ.get("MYSQL_PORT", "YOUR_PORT"))
    MYSQL_USER = os.environ.get("MYSQL_USER", "avnadmin")
    MYSQL_PASSWORD = os.environ.get("MYSQL_PASSWORD", "YOUR_PASSWORD")
    MYSQL_DATABASE = os.environ.get("MYSQL_DATABASE", "defaultdb")
    MYSQL_SSL_CA = os.environ.get("MYSQL_SSL_CA", "ca.pem")

    # Blockchain
    MINING_DIFFICULTY = int(os.environ.get("MINING_DIFFICULTY", 3))
    GENESIS_PREVIOUS_HASH = "0" * 64

    # Election defaults
    DEFAULT_ELECTION_TITLE = "General Election 2026"
    DEFAULT_ELECTION_DESCRIPTION = "Cast your vote for the candidate of your choice."
    DEFAULT_VOTING_TYPE = "plurality"  # plurality | ranked | weighted

    # Demo voter accounts
    DEMO_VOTERS = {
        "voter1": "password123",
        "voter2": "password123",
        "voter3": "password123",
        "admin": "adminpass",
    }

    ADMIN_USERS = {"admin"}

    # Rate limiting (requests per window)
    RATE_LIMIT_LOGIN = 10       # per 5 minutes
    RATE_LIMIT_VOTE = 5         # per 5 minutes
    RATE_LIMIT_GENERAL = 120    # per 5 minutes

    # Registration
    REGISTRATION_OPEN = os.environ.get("REGISTRATION_OPEN", "true").lower() == "true"
    MIN_PASSWORD_LENGTH = 8

    # Debug mode
    DEBUG = os.environ.get("FLASK_DEBUG", "false").lower() == "true"