# The discovery answers of marketplace-v0.5.0

What the registry of release `marketplace-v0.5.0`, commit
`9f5eb034f55d53782dc4fa7c9458027690ca85fc`, serves for the four discovery reads: the
descriptor, the filter specification, listing search and listing detail. It was
captured on 2026-12-27. A released answer never changes, so these files are never
edited.

- `operations.json`: each read's method, path and signed operation, and the
  `operationId` of the OpenAPI document the release serves. `operation_id` is null
  where that document omits the route.
- `exchanges.json`: the raw request and answer of each case. `configuration` says
  whether the registry asked for a read key and whether it offered RFQs. `headers` in a
  request are those of the marketplace request profile; a body is its exact UTF-8 text.
  `verified` is the outcome of verifying the answer's signature against the registry's
  principal. A signature is compared by that outcome, never by its bytes.

Every principal is one of the release's test signers, and every address and URL is a
placeholder: deterministic development values, never to be used on a public network.
The registry holds seventeen open listings and two closed ones, published
through its own signed route, and its time is held at 2026-01-01T00:00:00Z.

## Capturing it again

From the repository root, with `TREE` naming an empty path outside the checkout:

```bash
CHECKOUT=$PWD
git worktree add --detach "$TREE" marketplace-v0.5.0
make -C "$TREE" dist-ci
make -C "$TREE/core/registry" reinit
cd "$TREE/core/registry"
uv run --no-sync python "$CHECKOUT/scripts/capture_discovery_baseline.py" \
  --tree "$TREE" --release marketplace-v0.5.0 \
  --output "$CHECKOUT/sdk/contracts/discovery/baseline/marketplace-v0.5.0"
```

The command refuses to write over a capture. With `--check` it captures again and
compares, writing nothing: `operations.json` must match byte for byte, and
`exchanges.json` in everything but two headers, wherever a request or an answer carries
them:

- `Market-Request-ID`, which is random;
- `Signature`, which covers the request ID.

The timestamps do not vary, because time is held.
