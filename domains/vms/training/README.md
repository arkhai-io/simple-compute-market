# Arkhai negotiation training scripts

This directory holds the scripts and configurations that trained the RL negotiation
checkpoints the VM negotiation policy loads. It is not a project: it has no
`pyproject.toml`, `Makefile`, or lock, and no project in the repository installs
`pufferlib` with its `ArkhaiPufferEnv` C environment, or `gymnasium`, which the
scripts import beside `torch`. No Makefile, CI job, or image runs them.

## Contents

| Path | What it is |
|------|------------|
| `train_arkhai.py` | Trains through pufferlib's `pufferl` API, then copies the newest checkpoint from `experiments/` to `arkhai_negotiator_seller.pt` and `arkhai_negotiator_buyer.pt` under `--checkpoint-dir` |
| `eval_arkhai.py` | Runs a checkpoint for a number of episodes and prints score, profit, expense, and episode length |
| `config/single_agent_seller.ini` | One AI seller against scripted buyers |
| `config/single_agent_buyer.ini` | One AI buyer against scripted sellers |
| `config/bilateral.ini` | An AI seller and an AI buyer together |

Each script's `--help` lists its options. `--config` layers one of these `.ini` files'
`[env]` and `[vec]` sections over pufferlib's own defaults, so the file chooses which
agents train; without it, `train_arkhai.py` trains pufferlib's default for the
environment.

## Inference

Inference does not use pufferlib. The VM negotiation policy loads the committed
checkpoints in `domains/vms/negotiation/src/arkhai_vms_negotiation/rl/models/`
(`arkhai_negotiator_seller.pt` and `arkhai_negotiator_buyer.pt`) into the inline
`ArkhaiInferencePolicy` in
`domains/vms/negotiation/src/arkhai_vms_negotiation/rl/arkhai_common.py`, through
`torch_arkhai_strategy.py` beside it. The VM storefront's and VM buyer's `rl` extras
install `torch` for it.

A checkpoint's observation size depends on how many GPU node types it was trained
with, so inference must be given the same count, or the checkpoint does not load. Each
caller gives the policy its settings: the storefront from `[negotiation.rl]` in
`storefront.toml`, and the buyer from its environment.

| Setting | Storefront key | Buyer variable | Default |
|---------|----------------|----------------|---------|
| Number of GPU node-type slots in the observation | `node_types` | `ARKHAI_NODE_TYPES` | `5` |
| Checkpoint path | `seller_model_path` | `ARKHAI_NEGOTIATOR_BUYER_MODEL_PATH` | The committed checkpoint |

The storefront refuses to start on a count that is not an integer of 1 or more, on a
path that is not absolute, and on any other key in the section. The buyer refuses
nothing: a count that is not an integer is 5 and one below 1 is 1, and a relative path
is under the negotiation package's `rl/` directory. On both sides, a path naming no file
is logged and the negotiation ends with `rl_model_unavailable`.

`.github/workflows/validate-model-release.yml` loads a GitHub release's `.pt` assets and
runs a forward pass over each, when a `model-v*` tag is pushed or the workflow is
dispatched with a release tag.
