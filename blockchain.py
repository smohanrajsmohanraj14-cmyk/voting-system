"""
MySQL-backed blockchain for the Voting System.

Blocks and votes are persisted to MySQL while maintaining the same
SHA-256 hash chain and proof-of-work mechanism.
"""

import hashlib
import json
import time
import uuid
from typing import Dict, List, Optional

from db import Database


class Block:
    def __init__(
        self,
        index: int,
        timestamp: float,
        votes: List[dict],
        previous_hash: str,
        nonce: int = 0,
        hash_value: str = None,
    ):
        self.index = index
        self.timestamp = timestamp
        self.votes = votes
        self.previous_hash = previous_hash
        self.nonce = nonce
        self.hash = hash_value or self.compute_hash()

    def compute_hash(self) -> str:
        block_string = json.dumps(
            {
                "index": self.index,
                "timestamp": self.timestamp,
                "votes": self.votes,
                "previous_hash": self.previous_hash,
                "nonce": self.nonce,
            },
            sort_keys=True,
        ).encode()
        return hashlib.sha256(block_string).hexdigest()

    def to_dict(self) -> dict:
        return {
            "index": self.index,
            "timestamp": self.timestamp,
            "votes": self.votes,
            "previous_hash": self.previous_hash,
            "nonce": self.nonce,
            "hash": self.hash,
        }


class Blockchain:
    def __init__(self, db: Database, difficulty: int = 3,
                 genesis_previous_hash: str = "0" * 64):
        self.db = db
        self.difficulty = difficulty
        self.genesis_previous_hash = genesis_previous_hash
        self.pending_votes: List[dict] = []
        self._load_chain()

    def _load_chain(self):
        blocks = self.db.get_all_blocks()
        if not blocks:
            self._create_genesis_block()

    def _create_genesis_block(self):
        genesis = Block(
            index=0,
            timestamp=time.time(),
            votes=[],
            previous_hash=self.genesis_previous_hash,
        )
        genesis.hash = self._proof_of_work(genesis)
        self._save_block(genesis)

    def _save_block(self, block: Block):
        self.db.insert_block(
            block_index=block.index,
            timestamp=block.timestamp,
            previous_hash=block.previous_hash,
            nonce=block.nonce,
            hash_value=block.hash,
        )
        for vote in block.votes:
            self.db.insert_vote(
                vote_id=vote["vote_id"],
                voter_id=vote["voter_id"],
                candidate_id=vote["candidate_id"],
                timestamp=vote["timestamp"],
                block_index=block.index,
            )

    @property
    def last_block(self) -> Block:
        row = self.db.get_last_block()
        if row:
            votes = self.db.get_votes_by_block(row["block_index"])
            return Block(
                index=row["block_index"],
                timestamp=float(row["timestamp"]),
                votes=[
                    {
                        "vote_id": v["vote_id"],
                        "voter_id": v["voter_id"],
                        "candidate_id": v["candidate_id"],
                        "timestamp": float(v["timestamp"]),
                    }
                    for v in votes
                ],
                previous_hash=row["previous_hash"],
                nonce=row["nonce"],
                hash_value=row["hash"],
            )
        return Block(0, time.time(), [], self.genesis_previous_hash)

    def _proof_of_work(self, block: Block) -> str:
        target = "0" * self.difficulty
        block.nonce = 0
        computed_hash = block.compute_hash()
        while not computed_hash.startswith(target):
            block.nonce += 1
            computed_hash = block.compute_hash()
        return computed_hash

    def cast_vote(self, voter_id: str, candidate_id: str) -> dict:
        if self.db.has_voted(voter_id):
            raise ValueError("Voter has already cast a vote.")

        vote = {
            "vote_id": str(uuid.uuid4()),
            "voter_id": voter_id,
            "candidate_id": candidate_id,
            "timestamp": time.time(),
        }
        self.pending_votes.append(vote)
        block = self.mine_pending_votes()

        receipt_code = self.db.create_receipt(
            vote["vote_id"], voter_id, block["index"]
        )
        block["receipt_code"] = receipt_code
        return block

    def cast_ranked_vote(self, voter_id: str, ranked_candidates: List[str]) -> dict:
        if self.db.has_voted(voter_id) or self.db.has_ranked_voted(voter_id):
            raise ValueError("Voter has already cast a vote.")

        vote = {
            "vote_id": str(uuid.uuid4()),
            "voter_id": voter_id,
            "candidate_id": ranked_candidates[0],
            "timestamp": time.time(),
        }
        self.pending_votes.append(vote)
        block = self.mine_pending_votes()

        self.db.insert_ranked_votes(
            voter_id, ranked_candidates, vote["timestamp"], block["index"]
        )
        receipt_code = self.db.create_receipt(
            vote["vote_id"], voter_id, block["index"]
        )
        block["receipt_code"] = receipt_code
        return block

    def mine_pending_votes(self) -> dict:
        if not self.pending_votes:
            raise ValueError("No pending votes to mine.")

        last = self.last_block
        new_block = Block(
            index=last.index + 1,
            timestamp=time.time(),
            votes=self.pending_votes,
            previous_hash=last.hash,
        )
        new_block.hash = self._proof_of_work(new_block)
        self._save_block(new_block)
        self.pending_votes = []
        return new_block.to_dict()

    def has_voted(self, voter_id: str) -> bool:
        return self.db.has_voted(voter_id) or self.db.has_ranked_voted(voter_id)

    def is_chain_valid(self) -> bool:
        blocks = self.db.get_all_blocks()
        if not blocks:
            return True

        for i in range(1, len(blocks)):
            current = blocks[i]
            previous = blocks[i - 1]

            votes = self.db.get_votes_by_block(current["block_index"])
            block_obj = Block(
                index=current["block_index"],
                timestamp=float(current["timestamp"]),
                votes=[
                    {
                        "vote_id": v["vote_id"],
                        "voter_id": v["voter_id"],
                        "candidate_id": v["candidate_id"],
                        "timestamp": float(v["timestamp"]),
                    }
                    for v in votes
                ],
                previous_hash=current["previous_hash"],
                nonce=current["nonce"],
                hash_value=current["hash"],
            )

            if block_obj.hash != block_obj.compute_hash():
                return False
            if current["previous_hash"] != previous["hash"]:
                return False
            if not current["hash"].startswith("0" * self.difficulty):
                return False
        return True

    def tally_votes(self) -> Dict[str, int]:
        return self.db.tally_votes()

    def tally_weighted_votes(self) -> Dict[str, float]:
        return self.db.tally_weighted_votes()

    def total_votes(self) -> int:
        return self.db.total_votes()

    def to_list(self) -> List[dict]:
        result = []
        blocks = self.db.get_all_blocks()
        for block_row in blocks:
            votes = self.db.get_votes_by_block(block_row["block_index"])
            result.append({
                "index": block_row["block_index"],
                "timestamp": float(block_row["timestamp"]),
                "votes": [
                    {
                        "vote_id": v["vote_id"],
                        "voter_id": v["voter_id"],
                        "candidate_id": v["candidate_id"],
                        "timestamp": float(v["timestamp"]),
                    }
                    for v in votes
                ],
                "previous_hash": block_row["previous_hash"],
                "nonce": block_row["nonce"],
                "hash": block_row["hash"],
            })
        return result

    def find_vote_by_voter(self, voter_id: str) -> Optional[dict]:
        vote = self.db.find_vote_by_voter(voter_id)
        if vote:
            return {
                "vote_id": vote["vote_id"],
                "voter_id": vote["voter_id"],
                "candidate_id": vote["candidate_id"],
                "timestamp": float(vote["timestamp"]),
            }
        return None

    def get_block_detail(self, block_index: int) -> Optional[dict]:
        block_row = self.db.get_block(block_index)
        if not block_row:
            return None
        votes = self.db.get_votes_by_block(block_index)
        return {
            "index": block_row["block_index"],
            "timestamp": float(block_row["timestamp"]),
            "votes": [
                {
                    "vote_id": v["vote_id"],
                    "voter_id": v["voter_id"],
                    "candidate_id": v["candidate_id"],
                    "timestamp": float(v["timestamp"]),
                }
                for v in votes
            ],
            "previous_hash": block_row["previous_hash"],
            "nonce": block_row["nonce"],
            "hash": block_row["hash"],
        }

    def ranked_elimination(self) -> Dict[str, int]:
        """Instant-runoff ranked choice tabulation."""
        all_ranked = self.db.get_ranked_votes()
        if not all_ranked:
            return {}

        voters_rankings = {}
        for rv in all_ranked:
            vid = rv["voter_id"]
            if vid not in voters_rankings:
                voters_rankings[vid] = []
            voters_rankings[vid].append(rv["candidate_id"])

        eliminated = set()
        active_candidates = set(
            rv["candidate_id"] for rv in all_ranked
        )

        rounds = []
        for _ in range(len(active_candidates)):
            tallies = {}
            for vid, rankings in voters_rankings.items():
                for cid in rankings:
                    if cid not in eliminated:
                        tallies[cid] = tallies.get(cid, 0) + 1
                        break

            total = sum(tallies.values())
            if total == 0:
                break

            rounds.append(dict(tallies))

            winner = max(tallies, key=tallies.get)
            if tallies[winner] > total / 2:
                break

            min_votes = min(tallies.values())
            losers = [c for c, v in tallies.items() if v == min_votes]
            for loser in losers:
                eliminated.add(loser)

        if rounds:
            return rounds[-1]
        return {}
