"""Shared infrastructure for Arkhai policy adapters (seller and buyer).

Observation layout, model creation, checkpoint loading, and action extraction
are identical for both sides. Role-specific logic (accept/counter/reject
thresholds, which checkpoint) lives in ``torch_arkhai_strategy``.

Inference here does **not** depend on pufferlib. The trained checkpoints
were produced by ``pufferlib.models.Default(env_stub, hidden_size=128)``
in the non-Dict, MultiDiscrete branch — that architecture is a few
``nn.Linear`` layers with a GELU, reproducible inline (see
``ArkhaiInferencePolicy`` below). Outputs are bit-identical to the
pufferlib version on the existing ``.pt`` files.

Training still uses pufferlib's C env + trainer (``domains/vms/training/``);
runtime callers (storefront, buyer) only need torch.
"""
from __future__ import annotations

import importlib
import logging
from pathlib import Path
from typing import Any, Optional

try:  # Torch is optional at runtime; fail gracefully if unavailable.
    torch: Any = importlib.import_module("torch")
except Exception:  # pragma: no cover - environment-dependent
    torch = None


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Inline inference-only port of pufferlib.models.Default
# ---------------------------------------------------------------------------
#
# State-dict compatible with checkpoints trained against
# ``pufferlib.models.Default(env_stub, hidden_size=128)`` for the
# (Box obs, MultiDiscrete([9, 2]) action) shape used by arkhai_negotiator_*.pt.
# Three nn.Linear layers + GELU; sum of action_nvec = 11 output logits split
# into two heads (price_idx ∈ {0..8}, sell_flag ∈ {0, 1}) plus a value head.

def _build_inference_policy(obs_dim_val: int) -> Optional[Any]:
    """Construct the inference model class lazily so this module imports
    cleanly when torch is absent (``policy_mode = bisection`` deployments).
    """
    if torch is None:
        return None

    import torch.nn as nn

    action_nvec = (9, 2)
    hidden_size = 128

    class ArkhaiInferencePolicy(nn.Module):
        action_nvec = (9, 2)

        def __init__(self) -> None:
            super().__init__()
            self.encoder = nn.Sequential(
                nn.Linear(obs_dim_val, hidden_size),
                nn.GELU(),
            )
            self.decoder = nn.Linear(hidden_size, sum(action_nvec))
            self.value = nn.Linear(hidden_size, 1)

        def forward(self, observations: Any) -> tuple[Any, Any]:
            batch = observations.shape[0]
            hidden = self.encoder(observations.float().view(batch, -1))
            logits = self.decoder(hidden).split(action_nvec, dim=1)
            values = self.value(hidden)
            return logits, values

    return ArkhaiInferencePolicy()


# ---------------------------------------------------------------------------
# Observation layout
# ---------------------------------------------------------------------------

def obs_dim(node_types: int) -> int:
    # Upstream Arkhai layout:
    # 1 (time) + 2*N (cluster nodes) + 5 (tb/energy) + N (request nodes) + 5 (request meta + prev_reward)
    return 12 + 3 * node_types


# ---------------------------------------------------------------------------
# Model creation and checkpoint loading
# ---------------------------------------------------------------------------

def create_model(obs_dim: int) -> Optional[Any]:
    """Build a fresh inference policy with random weights.

    The caller (``load_state_dict`` below) overwrites those weights from
    a checkpoint. Returns ``None`` if torch isn't installed — callers
    must handle that path (storefront falls back to bisection middleware).
    """
    return _build_inference_policy(obs_dim)


def load_state_dict(model_file: Path, obs_dim_val: int) -> Optional[Any]:
    if torch is None:
        return None

    model = create_model(obs_dim_val)
    if model is None:
        return None

    try:
        raw_state = torch.load(str(model_file), map_location="cpu")
    except Exception as exc:
        logger.error("[ARKHAI COMMON] Failed reading model file %s: %s", model_file, exc)
        return None

    if not isinstance(raw_state, dict):
        logger.error("[ARKHAI COMMON] Unsupported checkpoint format at %s", model_file)
        return None

    state_dict = raw_state.get("policy_state_dict", raw_state)
    if not isinstance(state_dict, dict):
        logger.error("[ARKHAI COMMON] Invalid state_dict in %s", model_file)
        return None

    # If checkpoint came from wrapped recurrent policy, extract base policy weights.
    if any(k.startswith("policy.") for k in state_dict):
        state_dict = {
            k.removeprefix("policy."): v
            for k, v in state_dict.items()
            if k.startswith("policy.")
        }

    try:
        model.load_state_dict(state_dict, strict=False)
    except Exception as exc:
        logger.error("[ARKHAI COMMON] Failed loading checkpoint into policy: %s", exc)
        return None

    model.eval()
    logger.info("[ARKHAI COMMON] Loaded checkpoint model from %s", model_file)
    return model


def get_model(model_file: Path, obs_dim_val: int) -> Optional[Any]:
    """Load the checkpoint at ``model_file``, once per file and observation size.

    Only a loaded model is cached, so a checkpoint put in place after a failed
    load is found by the next one.
    """
    if torch is None:
        logger.warning("[ARKHAI COMMON] PyTorch not available; skipping model load")
        return None

    cache_key = (model_file, obs_dim_val)
    if cache_key in _MODEL_CACHE:
        return _MODEL_CACHE[cache_key]

    if not model_file.exists():
        logger.warning("[ARKHAI COMMON] Model checkpoint not found at %s", model_file)
        return None

    loaded = load_state_dict(model_file, obs_dim_val)
    if loaded is None:
        return None

    _MODEL_CACHE[cache_key] = loaded
    return loaded


_MODEL_CACHE: dict[tuple[Path, int], Any] = {}


MAX_GPU = 10.0


# ---------------------------------------------------------------------------
# Action extraction from model output
# ---------------------------------------------------------------------------

def extract_actions_from_logits(output: Any) -> tuple[int, int]:
    """Extract (price_idx, sell_flag) from puffer policy outputs."""
    if torch is None:
        return 4, 0

    try:
        if not isinstance(output, tuple) or len(output) != 2:
            logger.warning("[ARKHAI COMMON] Unexpected model output type: %s", type(output))
            return 4, 0

        logits = output[0]

        # Native puffer MultiDiscrete output: tuple/list of tensors [(B,9), (B,2)]
        if isinstance(logits, (tuple, list)) and len(logits) >= 2:
            price_logits = logits[0][0] if len(logits[0].shape) > 1 else logits[0]
            sell_logits = logits[1][0] if len(logits[1].shape) > 1 else logits[1]
            return int(torch.argmax(price_logits).item()), int(torch.argmax(sell_logits).item())

        # Optional concatenated fallback: tensor (B,11)
        if isinstance(logits, torch.Tensor):
            flat = logits[0] if len(logits.shape) > 1 else logits
            if flat.shape[-1] >= 11:
                return (
                    int(torch.argmax(flat[:9]).item()),
                    int(torch.argmax(flat[9:11]).item()),
                )

        logger.warning("[ARKHAI COMMON] Could not parse action logits; using defaults")
        return 4, 0
    except Exception as exc:
        logger.error("[ARKHAI COMMON] Failed parsing actions: %s", exc)
        return 4, 0

