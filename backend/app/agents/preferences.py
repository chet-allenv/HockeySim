"""Deterministic initial private preferences; persisted once and never public."""
from hashlib import sha256
from random import Random


def initial_preferences(identity_key: str, philosophy: str) -> dict:
    seed = int.from_bytes(sha256((identity_key + "|preferences-1").encode("utf8")).digest()[:8], "big")
    rng = Random(seed)
    loyal = "loyal" in philosophy.casefold()
    aggressive = "aggress" in philosophy.casefold() or "opportun" in philosophy.casefold()
    return {"profile_version": 2, "universe_loyalty": round(rng.uniform(1, 5) + (2 if loyal else 0), 3), "minimum_trade_ratio": round(rng.uniform(.97, 1.06) - (.02 if aggressive else 0), 4), "position_bias": {position: round(rng.uniform(-3, 3), 3) for position in ("C", "LW", "RW", "LD", "RD", "G")}, "risk_aversion": round(rng.uniform(.1, .4) if aggressive else rng.uniform(.4, .9), 3), "prospect_preference": round(rng.uniform(-.6, .6), 3)}
