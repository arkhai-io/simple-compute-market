"""The RL policy's settings, which its caller supplies when it registers the policy.

Nothing here reads configuration or imports torch, so a caller builds the
settings, and refuses what it cannot use, without loading a model.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

RL_DIRECTORY = Path(__file__).resolve().parent

#: How many GPU node-type slots the committed checkpoints were trained with.
DEFAULT_NODE_TYPES = 5
DEFAULT_SELLER_MODEL_PATH = RL_DIRECTORY / "models" / "arkhai_negotiator_seller.pt"
DEFAULT_BUYER_MODEL_PATH = RL_DIRECTORY / "models" / "arkhai_negotiator_buyer.pt"


@dataclass(frozen=True)
class RlPolicySettings:
    """What inference needs to match a checkpoint.

    ``node_types`` fixes the observation's size, so it must be the count the
    checkpoint was trained with; a checkpoint of any other count does not load.
    """

    node_types: int = DEFAULT_NODE_TYPES
    seller_model_path: Path = DEFAULT_SELLER_MODEL_PATH
    buyer_model_path: Path = DEFAULT_BUYER_MODEL_PATH


__all__ = [
    "DEFAULT_BUYER_MODEL_PATH",
    "DEFAULT_NODE_TYPES",
    "DEFAULT_SELLER_MODEL_PATH",
    "RL_DIRECTORY",
    "RlPolicySettings",
]
