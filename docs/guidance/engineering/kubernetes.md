---
tags: [engineering, kubernetes]
---

# Kubernetes

The Kubernetes form of [Configuration](configuration.md) and
[Deployment](deployment.md): how configuration reaches a pod, what a pod's
environment holds, how probes and storage are set, and how a test pod is labelled.
A chart's forms are [Helm](helm.md).

## Configuration travels through mounted files

All application configuration travels through mounted files, never individual pod
`env` entries; this holds equally for the application's Deployment and for the test
pods run beside it.

- Non-secret configuration renders into a ConfigMap, mounted at the configuration
  directory as a profile file. Adding a non-secret key changes only the values the
  ConfigMap renders from, never the Deployment template.
- Secret material that cannot go in a ConfigMap — key material, credentials —
  renders into a Secret whose data holds its own profile file, mounted at the same
  configuration directory. The loader sees no difference between a file mounted from
  a ConfigMap and one mounted from a Secret: the Secret's profile name is added to
  the active profiles beside the non-secret ones.
- A pod sets only the resolver variables — the list of profiles to layer and the
  directory the mounted files live in — as environment variables.
- A local cluster's Secrets are written from the stack's secret files by the
  Helm-layer target
  [Configuration, "A stack's configuration lives in committed files"](configuration.md#a-stacks-configuration-lives-in-committed-files)
  describes.

## An image pinned by digest names its tag beside the digest

A workload that pins its image by digest names it as `<name>:<tag>@<digest>` where
the image has a tag, and as `<name>@<digest>` where it has none. The runtime pulls by
the digest whenever one is present, so the tag loosens nothing. What it adds is a
readable name and revision: the pod spec, its events and an image inventory show it
instead of an opaque digest, which matters most where several images share one name.

The tag is part of the pod template. Changing the tag alone rolls the pods even though
the image they run is the same. A tag that disagrees with its digest is shown while the
digest's image runs. So whatever sets the pin sets the tag and the digest together,
from the record of the push that produced them. This rule does not require an image to
be pinned by digest, nor an untagged image to be given a tag.

## Service links are off where a loader reads a prefixed override layer

Kubernetes injects variables for every Service in the namespace into each pod unless
the pod sets `enableServiceLinks: false`. A Service whose name begins with a
configuration loader's environment prefix lands its variables in that loader's
override layer: a Service named `orders-db` gives every pod `ORDERS_DB_SERVICE_HOST`,
which a loader reading `ORDERS_` overrides takes as a setting. A pod whose loader
reads a prefixed override layer sets `enableServiceLinks: false`.

## A startup probe on a process check

A container is given a `startupProbe` on a process check that calls no dependency,
so a slow start holds the liveness and readiness probes off rather than being judged
by them.

## A single-writer store deploys with `Recreate`

A service whose store tolerates one writer, such as SQLite, deploys with the
`Recreate` strategy over a `ReadWriteOnce` volume: the overlapping window of old and
new pods a `RollingUpdate` would produce against the shared volume is one the
single-writer model does not tolerate. The same strategy keeps two versions of a
service from sharing its database ([Migrations](migrations.md)).

## Test pods carry no workload selector label

A test pod run beside a release carries none of the labels a workload's selector
requires, such as the `app.kubernetes.io/name` every Deployment selector matches. So
a log query over a Deployment's selector finds only the service's pods, and no
Service routes traffic to a test pod. Adding a distinguishing label to the Deployment
selectors instead is not available: a selector is immutable, and changing one forces
each release to recreate its Deployments, so the test pod is the one that differs.
