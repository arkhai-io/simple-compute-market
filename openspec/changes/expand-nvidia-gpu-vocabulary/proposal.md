# Expand the default NVIDIA GPU vocabulary

## Why

The packaged compute registry vocabulary omits B300, A30 and RTX PRO 6000 Blackwell.
A correctly signed listing naming one of these models is refused at publication,
so buyers cannot discover it. The existing curated vocabulary contains 39 model
strings; admitting these three brings the agreed set to 42 without removing or
renaming any accepted value.

## What changes

- Add exactly B300, A30 and RTX PRO 6000 Blackwell to the packaged compute
  filter specification's `gpu_model` enum.
- Preserve the schema identity, filter-spec version, existing model spellings,
  ownership/authentication, listing storage and discovery semantics. The content
  ETag changes through the existing mechanism.
- Prove signed publication, read-back and model filtering for the added values,
  alongside unchanged acceptance of an existing value and rejection of an unknown
  value.
- Bump the registry distribution from 0.7.0 to 0.7.1 and refresh required locks.

No capacity, provisioning support, hardware certification or deployment is claimed.
The API-credits schema and registry behavior are outside this correction.

## Permanent documentation impact

- [ ] `docs/development/ARCHITECTURE.md`
- [x] Existing subsystem specification
- [ ] New subsystem specification
- [ ] No permanent documentation change

### Knowledge to promote

- D1: `openspec/specs/registry-discovery/spec.md`, schema-driven listing validation:
  the packaged compute vocabulary accepts the three added canonical strings.
- D2: no permanent destination — the correction follows the existing schema identity,
  ETag and backward compatibility contracts without changing them.
- D3: no permanent destination — package versioning follows existing guidance;
  one implementation round and session is this change's cadence.
