"""Unit tests for the RL negotiation middleware.

Covers the end-to-end path that production runs:

  1. ``register_rl_middleware`` builds the strategy from the settings it is
     given and registers it under ``"rl"`` and its escrow-kind aliases
     (chain lookup by name).
  2. ``ArkhaiInferencePolicy`` — the inline replacement for
     ``pufferlib.models.Default`` — is state-dict self-consistent:
     a save/load round-trip preserves outputs bit-for-bit.
  3. ``rl_middleware`` → ``TorchArkhaiStrategy.decide()`` produces the
     right ``NegotiationDecision`` shape across the accept/counter/exit
     branches, with the peer's pinned proposal echoed (only
     ``fields["amount"]`` changes).

The whole file skips when torch isn't installed — the storefront's
default install is bisection-only (``[rl]`` extra opts into torch).
No pufferlib is required at any point; the inline policy runs on
plain torch.
"""
from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

torch = pytest.importorskip("torch")

from arkhai_vms_negotiation import storefront_round
from arkhai_vms_negotiation.rl import arkhai_common
from arkhai_vms_negotiation.rl.settings import (
    DEFAULT_BUYER_MODEL_PATH,
    DEFAULT_SELLER_MODEL_PATH,
    RlPolicySettings,
)
from arkhai_vms_negotiation.rl.torch_arkhai_strategy import register_rl_middleware
from market_policy import negotiation_middleware
from market_policy.negotiation_middleware import (
    NegotiationContext,
    NegotiationDecision,
    NegotiationRound,
    load_negotiation_chain,
    run_negotiation_chain,
)


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


_PEER_SKELETON = {
    "chain_name": "anvil",
    "escrow_address": "0x" + "aa" * 20,
    "fields": {"amount": 0, "token": "0x" + "bb" * 20},
    "expiration_unix": 1_900_000_000,
}


def _peer_proposal(amount: int) -> dict:
    """Build a peer proposal with the canonical pinned skeleton + amount."""
    return {**_PEER_SKELETON, "fields": {**_PEER_SKELETON["fields"], "amount": amount}}


def _round0(direction: str, our_amount: float, their_amount: int) -> tuple[list, NegotiationContext]:
    """Build (history, context) for a round-0 decision against a peer counter."""
    proposal = _peer_proposal(their_amount)
    history = [NegotiationRound(
        round_number=0, sender="them", action="initial", proposal=proposal,
    )]
    context = NegotiationContext(
        direction=direction,
        our_reference_amount=float(our_amount),
        our_escrow_proposal=proposal,
    )
    return history, context


def _checkpoint(directory: Path, price_idx: int, *, node_types: int = 5) -> Path:
    """Write a checkpoint that chooses ``price_idx`` whatever it observes.

    Its weights are zero, so the decoder's bias alone picks the action:

    _MULTIPLIERS = [-0.20, -0.15, -0.10, -0.05, 0.00, +0.05, +0.10, +0.15, +0.20]
                       0      1      2      3     4     5      6      7      8
    """
    model = arkhai_common.create_model(arkhai_common.obs_dim(node_types))
    state = {name: torch.zeros_like(value) for name, value in model.state_dict().items()}
    state["decoder.bias"][price_idx] = 1.0
    path = directory / f"price-{price_idx}-slots-{node_types}.pt"
    torch.save(state, path)
    return path


@pytest.fixture(autouse=True)
def _registry(monkeypatch):
    """Leave the process's registered middlewares as each test found them."""
    monkeypatch.setattr(
        negotiation_middleware, "_REGISTRY", dict(negotiation_middleware._REGISTRY)
    )


@pytest.fixture
def choose_price(tmp_path):
    """Register the policy running a checkpoint that always picks one index."""

    def choose(price_idx: int) -> None:
        path = _checkpoint(tmp_path, price_idx)
        register_rl_middleware(
            RlPolicySettings(seller_model_path=path, buyer_model_path=path)
        )

    return choose


# ---------------------------------------------------------------------------
# Middleware registration + chain wiring
# ---------------------------------------------------------------------------


def _decide(name: str = "rl", direction: str = "maximize") -> NegotiationDecision:
    history, context = _round0(direction, our_amount=10_000, their_amount=9500)
    return run_negotiation_chain(load_negotiation_chain([name]), history, context)


class TestMiddlewareRegistration:
    @pytest.mark.parametrize("name", ["rl", "erc20_rl", "native_token_rl", "erc1155_rl"])
    def test_the_policy_registers_under_its_name_and_escrow_kind_aliases(self, name):
        registered = register_rl_middleware(RlPolicySettings())
        assert load_negotiation_chain([name]) == [registered]

    @pytest.mark.parametrize(
        ("direction", "setting"),
        [("maximize", "seller_model_path"), ("minimize", "buyer_model_path")],
    )
    def test_each_direction_runs_the_checkpoint_its_setting_names(
        self, tmp_path, direction, setting
    ):
        """The other direction's checkpoint is missing, so a decision shows the
        named one was read."""
        paths = {
            "seller_model_path": tmp_path / "missing.pt",
            "buyer_model_path": tmp_path / "missing.pt",
            setting: _checkpoint(tmp_path, 4),
        }
        register_rl_middleware(RlPolicySettings(**paths))
        assert _decide(direction=direction).reason != "rl_model_unavailable"
        other = "minimize" if direction == "maximize" else "maximize"
        assert _decide(direction=other).reason == "rl_model_unavailable"

    def test_the_node_type_count_is_the_settings(self, tmp_path):
        """A checkpoint trained with three slots runs only when the count says so."""
        path = _checkpoint(tmp_path, 5, node_types=3)
        register_rl_middleware(RlPolicySettings(node_types=3, seller_model_path=path))
        assert _decide().proposal["fields"]["amount"] == "10500"
        register_rl_middleware(RlPolicySettings(seller_model_path=path))
        assert _decide().reason == "rl_model_unavailable"

    def test_a_checkpoint_is_read_once_and_a_missing_one_looked_for_again(self, tmp_path):
        """Every round registers the policy anew, so neither depends on the
        strategy that first asked for the checkpoint."""
        path = tmp_path / "price-5-slots-5.pt"
        settings = RlPolicySettings(seller_model_path=path)
        register_rl_middleware(settings)
        assert _decide().reason == "rl_model_unavailable"
        assert _checkpoint(tmp_path, 5) == path
        register_rl_middleware(settings)
        assert _decide().proposal["fields"]["amount"] == "10500"
        path.unlink()
        register_rl_middleware(settings)
        assert _decide().proposal["fields"]["amount"] == "10500"

    @pytest.mark.parametrize("path", [DEFAULT_SELLER_MODEL_PATH, DEFAULT_BUYER_MODEL_PATH])
    def test_the_packaged_checkpoints_load_at_the_default_count(self, path):
        observation = arkhai_common.obs_dim(RlPolicySettings().node_types)
        assert arkhai_common.load_state_dict(path, observation) is not None

    @pytest.mark.parametrize(
        "policies", [["rl"], {"erc20": "erc20_rl"}], ids=["ordered list", "by escrow kind"]
    )
    def test_the_storefront_chain_registers_the_policy_with_the_settings_it_is_given(
        self, tmp_path, policies
    ):
        """Both forms of `[negotiation] policies` reach the registration."""
        storefront_round._load_storefront_chain(
            negotiation_config=SimpleNamespace(policies=policies, policy_mode=""),
            extra_policy_paths=[],
            rl_settings=RlPolicySettings(seller_model_path=_checkpoint(tmp_path, 7)),
        )
        # Index 7 is +15%, which only the checkpoint the settings name chooses.
        assert _decide().proposal["fields"]["amount"] == "11500"


# ---------------------------------------------------------------------------
# ArkhaiInferencePolicy state-dict round-trip
# ---------------------------------------------------------------------------


class TestArkhaiInferencePolicyShape:
    """The inline replacement for ``pufferlib.models.Default``.

    Validates the arch is self-consistent: build → save state_dict →
    rebuild → load_state_dict strict=True → identical outputs. The
    state-dict layout (encoder.0.{weight,bias}, decoder.{weight,bias},
    value.{weight,bias}) is also what the trained ``.pt`` checkpoints
    carry, so an unintentional rename here would silently break
    inference at load time.
    """

    OBS_DIM = 27  # arkhai_common.obs_dim(node_types=5); matches shipped checkpoints

    def test_build_returns_a_model_when_torch_present(self):
        model = arkhai_common.create_model(self.OBS_DIM)
        assert model is not None
        assert hasattr(model, "encoder")
        assert hasattr(model, "decoder")
        assert hasattr(model, "value")
        assert model.action_nvec == (9, 2)

    def test_forward_pass_shape(self):
        """Outputs: ``(logits=(B,9)+(B,2), values=(B,1))``."""
        model = arkhai_common.create_model(self.OBS_DIM)
        obs = torch.randn(3, self.OBS_DIM)
        with torch.no_grad():
            logits, values = model(obs)
        assert isinstance(logits, tuple) and len(logits) == 2
        assert tuple(logits[0].shape) == (3, 9)
        assert tuple(logits[1].shape) == (3, 2)
        assert tuple(values.shape) == (3, 1)

    def test_state_dict_round_trip_is_bit_identical(self):
        """Save → load preserves outputs exactly. Catches accidental
        arch renames (a key drift would either fail strict load or
        load into a differently-shaped tensor with garbage outputs).

        Layers are Linear + GELU only — no dropout, no batchnorm — so
        ``train()`` and inference modes are equivalent. No ``.eval()``
        flip needed for deterministic outputs.
        """
        a = arkhai_common.create_model(self.OBS_DIM)
        b = arkhai_common.create_model(self.OBS_DIM)

        # Sanity: different random init → different outputs
        torch.manual_seed(0)
        obs = torch.randn(2, self.OBS_DIM)
        with torch.no_grad():
            la, _ = a(obs); lb, _ = b(obs)
        assert not torch.equal(la[0], lb[0]), "fresh-init models should differ"

        # Round-trip the state_dict
        b.load_state_dict(a.state_dict(), strict=True)
        with torch.no_grad():
            la, _ = a(obs); lb, _ = b(obs)
        assert torch.equal(la[0], lb[0])
        assert torch.equal(la[1], lb[1])

    def test_state_dict_keys_match_pufferlib_checkpoint_layout(self):
        """The trained ``.pt`` files use ``encoder.0.{weight,bias}``,
        ``decoder.{weight,bias}``, ``value.{weight,bias}``. Any rename
        in the inline arch breaks ``load_state_dict`` against the
        shipped checkpoints — pin the layout here."""
        model = arkhai_common.create_model(self.OBS_DIM)
        keys = set(model.state_dict().keys())
        assert keys == {
            "encoder.0.weight", "encoder.0.bias",
            "decoder.weight", "decoder.bias",
            "value.weight", "value.bias",
        }, f"state_dict layout drifted: {keys}"


# ---------------------------------------------------------------------------
# decide() decision branches (seller-side = maximize)
# ---------------------------------------------------------------------------


class TestSellerDecisions:
    """Seller (``direction='maximize'``): accept high peer offers,
    counter mid-range, exit on lowball."""

    def test_counters_with_proposed_amount_echoing_peer_skeleton(self, choose_price):
        """Peer below proposed but above reasonable → counter at
        ``our_reference * (1 + multiplier)``. The returned proposal
        copies every pinned field from the peer's skeleton and only
        overrides ``fields["amount"]``."""
        choose_price(5)  # +5% → proposed = 10500
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=9500)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "counter"
        assert decision.proposal is not None
        assert decision.proposal["fields"]["amount"] == "10500"
        # Peer skeleton echoed verbatim except amount
        assert decision.proposal["chain_name"] == _PEER_SKELETON["chain_name"]
        assert decision.proposal["escrow_address"] == _PEER_SKELETON["escrow_address"]
        assert decision.proposal["fields"]["token"] == _PEER_SKELETON["fields"]["token"]
        assert decision.proposal["expiration_unix"] == _PEER_SKELETON["expiration_unix"]

    def test_accepts_when_peer_within_convergence_of_proposed(self, choose_price):
        """``their >= proposed * (1 - conv)`` → accept at the peer's amount."""
        choose_price(5)  # +5% → proposed = 10500
        # 10395 = 10500 * (1 - 0.01) — the convergence threshold
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=10400)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "accept"
        assert decision.reason == "convergence"
        assert decision.proposal["fields"]["amount"] == "10400"

    def test_exits_when_peer_below_reasonable_threshold(self, choose_price):
        """``their < our / reasonable`` → exit price_unreasonable.
        reasonable=1.5 → floor = 10000 / 1.5 ≈ 6667."""
        choose_price(4)  # 0% multiplier
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=1_000)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "exit"
        assert decision.reason == "price_unreasonable"
        assert decision.proposal is None


# ---------------------------------------------------------------------------
# decide() decision branches (buyer-side = minimize)
# ---------------------------------------------------------------------------


class TestBuyerDecisions:
    """Buyer (``direction='minimize'``): accept low peer offers,
    counter clamped at our ceiling, exit on ask-too-high."""

    def test_accepts_when_peer_below_proposed_within_convergence(self, choose_price):
        """``their <= proposed * (1 + conv)`` → accept at the peer's amount."""
        choose_price(5)  # +5% → proposed = 10500
        history, ctx = _round0("minimize", our_amount=10_000, their_amount=9500)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "accept"
        assert decision.reason == "convergence"
        assert decision.proposal["fields"]["amount"] == "9500"

    def test_counter_clamped_at_our_reference_ceiling(self, choose_price):
        """When the model's proposed amount exceeds our ceiling, the
        counter is clamped to ``our_reference_amount`` — the buyer
        never bids above its own ceiling.

        Picks ``their=13000`` to land between the convergence threshold
        (proposed*1.01 = 12120) and the reasonable ceiling (our*1.5 =
        15000), so the flow reaches the clamp branch instead of
        accepting on convergence.
        """
        choose_price(8)  # +20% → proposed = 12000, above ceiling 10000
        history, ctx = _round0("minimize", our_amount=10_000, their_amount=13_000)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "counter"
        assert decision.proposal["fields"]["amount"] == "10000"

    def test_exits_when_peer_above_reasonable_threshold(self, choose_price):
        """``their > our * reasonable`` → exit price_unreasonable.
        reasonable=1.5 → ceiling = 10000 * 1.5 = 15000."""
        choose_price(4)  # 0%
        history, ctx = _round0("minimize", our_amount=10_000, their_amount=20_000)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "exit"
        assert decision.reason == "price_unreasonable"


# ---------------------------------------------------------------------------
# Edge cases: open counter, max rounds, stale, model unavailable
# ---------------------------------------------------------------------------


class TestEdgeCases:
    def test_open_counter_with_no_peer(self, choose_price):
        """First counter with no peer proposal yet — opens at
        ``our_reference_amount`` with a minimal proposal dict
        (no skeleton to echo)."""
        choose_price(5)
        chain = load_negotiation_chain(["rl"])
        ctx = NegotiationContext(direction="maximize", our_reference_amount=10_000.0)
        decision = run_negotiation_chain(chain, [], ctx)

        assert decision.action == "counter"
        assert decision.proposal == {"fields": {"amount": "10000"}}

    def test_max_rounds_exit(self, choose_price):
        """After ``max_rounds`` of our counters, the chain exits before
        consulting the model."""
        choose_price(5)
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=9500)
        # Inject prior "us" counter rounds
        us = _peer_proposal(10_500)
        for i in range(ctx.max_rounds):
            history.append(NegotiationRound(
                round_number=i + 1, sender="us", action="counter", proposal=us,
            ))
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "exit"
        assert decision.reason == "max_rounds"

    def test_stale_negotiation_exit(self, choose_price):
        """Our last two counters identical → exit ``stale_negotiation``."""
        choose_price(5)
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=9500)
        us = _peer_proposal(10_500)
        history.extend([
            NegotiationRound(round_number=1, sender="us", action="counter", proposal=us),
            NegotiationRound(round_number=2, sender="us", action="counter", proposal=us),
        ])
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "exit"
        assert decision.reason == "stale_negotiation"

    def test_exits_when_model_unavailable(self, tmp_path, caplog):
        """A path naming no file logs it and ends the negotiation."""
        missing = tmp_path / "missing.pt"
        register_rl_middleware(RlPolicySettings(seller_model_path=missing))
        history, ctx = _round0("maximize", our_amount=10_000, their_amount=9500)
        chain = load_negotiation_chain(["rl"])
        decision = run_negotiation_chain(chain, history, ctx)

        assert decision.action == "exit"
        assert decision.reason == "rl_model_unavailable"
        assert f"Model checkpoint not found at {missing}" in caplog.text
