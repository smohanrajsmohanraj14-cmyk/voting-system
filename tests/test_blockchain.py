"""
Unit tests for the Voting System.
Run with: pytest tests/test_blockchain.py -v

Requires a MySQL test database. Set environment variables:
    MYSQL_HOST=localhost
    MYSQL_USER=root
    MYSQL_PASSWORD=
    MYSQL_DATABASE=blockchain_voting_test
"""

import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

import pytest

from config import Config

# Use a test database
os.environ["MYSQL_DATABASE"] = "blockchain_voting_test"

from blockchain import Blockchain
from db import Database


@pytest.fixture(scope="module")
def test_db():
    """Create a fresh test database for the module."""
    import pymysql
    db_name = "blockchain_voting_test"
    conn = pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {db_name}")
            cur.execute(
                f"CREATE DATABASE {db_name} "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
    finally:
        conn.close()

    db = Database()
    db.init_db()
    yield db

    # Cleanup
    conn = pymysql.connect(
        host=Config.MYSQL_HOST,
        port=Config.MYSQL_PORT,
        user=Config.MYSQL_USER,
        password=Config.MYSQL_PASSWORD,
        charset="utf8mb4",
        autocommit=True,
    )
    try:
        with conn.cursor() as cur:
            cur.execute(f"DROP DATABASE IF EXISTS {db_name}")
    finally:
        conn.close()


@pytest.fixture
def chain(test_db):
    return Blockchain(db=test_db, difficulty=2)


def test_genesis_block_created(chain):
    blocks = chain.db.get_all_blocks()
    assert len(blocks) >= 1
    assert blocks[0]["block_index"] == 0
    assert blocks[0]["previous_hash"] == "0" * 64


def test_genesis_hash_meets_difficulty(chain):
    blocks = chain.db.get_all_blocks()
    assert blocks[0]["hash"].startswith("0" * chain.difficulty)


def test_cast_vote_creates_new_block(chain):
    block = chain.cast_vote("voter1", "alice")
    assert block["index"] >= 1
    assert block["votes"][0]["candidate_id"] == "alice"
    assert block["votes"][0]["voter_id"] == "voter1"


def test_cast_vote_returns_receipt(chain):
    block = chain.cast_vote("voter2", "bob")
    assert "receipt_code" in block
    assert len(block["receipt_code"]) > 0


def test_cannot_vote_twice(chain):
    chain.cast_vote("voter3", "alice")
    with pytest.raises(ValueError):
        chain.cast_vote("voter3", "bob")


def test_different_voters_can_each_vote_once(chain):
    assert chain.has_voted("voter1")
    assert chain.has_voted("voter2")
    assert chain.has_voted("voter3")


def test_tally_votes(chain):
    tally = chain.tally_votes()
    assert tally.get("alice", 0) >= 1
    assert tally.get("bob", 0) >= 1


def test_chain_is_valid_after_votes(chain):
    assert chain.is_chain_valid()


def test_find_vote_by_voter(chain):
    found = chain.find_vote_by_voter("voter1")
    assert found is not None
    assert found["candidate_id"] == "alice"
    assert chain.find_vote_by_voter("nonexistent") is None


def test_get_block_detail(chain):
    block = chain.get_block_detail(0)
    assert block is not None
    assert block["index"] == 0
    assert chain.get_block_detail(99999) is None


def test_to_list(chain):
    blocks = chain.to_list()
    assert len(blocks) >= 4  # genesis + 3 votes


def test_total_votes(chain):
    assert chain.total_votes() >= 3
