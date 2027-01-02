# Compute Domain Policy Notes

## Compute-specific modules

| File | Role |
|------|------|
| `domains/vms/negotiation/src/arkhai_vms_negotiation/policies.py` | All active compute callables (`ri.*`, `mo.*`, `negotiation.*`, fulfillment/arbitration transitions) |
| `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/arkhai_common.py` | Shared RL utils: obs builder, model loader, action extraction |
| `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/torch_arkhai_strategy.py` | Active negotiation callable — puffer bilateral model inference |
| `domains/vms/negotiation/src/arkhai_vms_negotiation/storefront_round.py` | Compute default policy seeding by trigger type |
| `domains/vms/listings/src/arkhai_vms_listings/models.py` | Compute event/resource enums and models |

## Active policy chains

### Negotiation (`EventType.NEGOTIATION`)
Seeded by `ensure_negotiation_policy()`. Mode toggled via `NEGOTIATION_POLICY_MODE` env var.

**bisection** (default):
```
negotiation.guard.always_negotiate_on_price_diff
negotiation.guard.bounded_rounds_and_timeout
negotiation.action.price_interval_concession
negotiation.action.safe_default_reject
```

**rl** (`NEGOTIATION_POLICY_MODE=rl`):
```
negotiation.guard.always_negotiate_on_price_diff
negotiation.guard.bounded_rounds_and_timeout
negotiation.rl.torch_arkhai_strategy   ← puffer bilateral model
negotiation.action.safe_default_reject
```

The caller registering the policy gives it an `RlPolicySettings`
(`domains/vms/negotiation/src/arkhai_vms_negotiation/rl/settings.py`): the node-type
count and each direction's checkpoint. The default checkpoints are
`arkhai_negotiator_seller.pt` and `arkhai_negotiator_buyer.pt`, under
`domains/vms/negotiation/src/arkhai_vms_negotiation/rl/models/`.
- The VM storefront reads `[negotiation.rl]` `node_types` and `seller_model_path`.
- The VM buyer reads `ARKHAI_NODE_TYPES` and `ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH`.

Train new models: `market policy train --total-timesteps 10000000 --wandb`
Eval models: `market policy eval --episodes 20`

### Other active chains
- `resource_imbalance.default.v1` → `ri.guard.*` + `ri.action.make_offer_from_resource`
- `order_create.default.v1` → `oc.action.make_offer_from_order_create`
- `order_close.default.v1` → `oc.action.close_order`
- `make_offer.default.v1` → `mo.guard.trigger_is_make_offer` + `negotiation.respond_to_make_offer`
- `ao.action.fulfill_after_accept` (accept offer)
- `rcf.action.trust_fulfillment` (receive fulfillment)
- `arb.action.collect_escrow_after_arbitration` (arbitration)
