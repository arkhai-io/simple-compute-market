---
tags: [engineering, helm]
---

# Helm

How a chart delivers a service's configuration: switching an umbrella's components,
labelling its pods, what its defaults may hold, deriving what it mounts, toggling a profile, and the ways
Helm's merge and encoding change a value on its way through.
The Kubernetes rules a chart renders, among them how a workload names its image, are
[Kubernetes](kubernetes.md); testing a
chart's output is [Helm chart render tests](helm-render-tests.md).

## Every component of an umbrella chart can be switched off

Every component of an umbrella chart can be switched off on its own, so a deployment
of fewer components is a values file that switches the others off, never a separate
chart.

## Every chart takes pod labels, its own and a global one

Every chart takes `podLabels`, a map of strings defaulting to empty, and reads
`global.podLabels`, for which no chart sets a default, so a deployer labels every
workload pod with what it deploys — the source revision, say — whether it installs a
chart alone or under any parent. A workload pod carries, after its selector labels,
`global.podLabels` merged with the chart's own `podLabels`, the chart's own winning on a
key both set. Each subchart reads the global with an empty default, and its values
schema admits it, so a parent other than the chart's own umbrella reaches its pods the
same way. A key naming one of the pod's selector labels fails the render, naming the
key, since it would change which pods the selector matches. Helm test pods take none:
an `orders` chart's worker pods carry an install's `global.podLabels`, and its test pod
only its test labels.

## A chart's defaults carry no secret value

A chart's `values.yaml` holds its development defaults, which a release gets for
anything it doesn't state. They hold no secret value, not even a public development
one: no password, private key, token or seed. Where a local release needs secret
values, they are committed in a separate local values file, which a local install
names explicitly. A release that names no source for a secret fails to start, naming
the missing setting. Failing to start is preferable to accidentally deploying public
test values.

## A chart's values schema types the chart's own values

A chart's values schema types the values the chart itself reads: the images it runs,
the Secrets, ConfigMaps and volumes it mounts, its ports and probes, the names of the
files it renders. Those are Kubernetes concerns, which no service sees. Configuration
the chart passes through to a service is the service's to validate, and the chart's
schema leaves it untyped: the service refuses at startup what it does not accept — an
unknown key, a secret in a public file, a setting stated in two spellings — so a
change to its configuration deploys through values alone, with no new chart release.

A schema generated from a service's configuration models into its chart puts that
validation in the wrong place: every change to the configuration then needs a
regenerated schema, a drift test to catch a stale one, and a chart release. Where a
service does not yet refuse something a chart could catch, the fix is in the service's
loader, not in the chart. A value the chart reads itself, to derive a mount or a
setting from it, is the chart's own and is typed like any other.

## A chart derives a mounted file's path from the mount

Where a chart mounts a file a setting names, such as a CA bundle, and renders that
setting, it derives the path from the mount rather than taking it as a value beside
the mount, so the two cannot disagree
([Configuration, "A private CA is mounted once, and each client names it"](configuration.md#a-private-ca-is-mounted-once-and-each-client-names-it)).

## A chart value toggles a mock profile

A boolean chart value, such as `exampleMode`, can conditionally append a profile name
to the active profiles in the Deployment template, causing the service's own
composition root to select a mock implementation of an external dependency instead of
the real one. The corresponding profile file supplies safe no-op values for that
mode. Helm test pods layer in test-only configuration the same way: the shared
non-secret values merge through one profile, and a pod needing secret material mounts
an additional Secret-backed profile on top.

## A hex value stays a string

A YAML loader reads an unquoted `0x`-prefixed value as an integer, and Helm's YAML
encoder leaves a long hex value, such as a 160-bit address, unquoted. So a profile
holding hex values either quotes every one or is written in JSON syntax, which YAML
reads with every string kept a string.

## Key a value that overlays change per entry; do not list it

Helm merges maps key by key and replaces lists whole. A chart value that overlays
change per entry is therefore a map from each entry's name to the entry, not a list,
so an overlay states only what it changes in one entry: an `orders` chart's
`workers` value maps each worker's name to its settings, and an overlay changing one
worker's replica count states that worker alone.

## An integer above 2^53 is a string

Every number in a values file passes through a float on its way into Helm, so an
integer above 2^53 is written as a string.
