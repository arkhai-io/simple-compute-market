---
tags: [repository, configuration]
---

# API-credit service configuration

What the API-credit service's shared admin key is and how it is stated, as this
repository's instance of
[`configuration.md`](../../../docs/guidance/engineering/configuration.md). The service's
other settings, their defaults and their environment variables are documented in its
packaged
[`settings.toml`](../../../domains/apicredits/service/src/apicredits_service/settings.toml);
the profiles its stacks load are
[`DEPLOYMENT_AND_CONFIG.md`, "Profile-based configuration"](../../../docs/development/DEPLOYMENT_AND_CONFIG.md#profile-based-configuration).

## The shared admin key

The service authenticates its callers' signed requests when it has a site signing
credential and at least one trusted principal. Without either it falls back to a gate on
one shared secret, the admin key, which a caller sends as `X-Admin-Key`. The key has two
settings, both empty by default:

| Setting | Value |
|---|---|
| `storefront_admin_key_file` | The path of a file holding the key, which a deployment uses. White space around the key is dropped |
| `storefront_admin_key` | The key itself, for a local process |

The key is read from these two settings and no other source. Startup refuses:

- both settings stated, in one layer or in two;
- a `storefront_admin_key_file` that names something other than a regular file, a
  symbolic link included;
- a file that cannot be read, or that holds nothing but white space.

In this mode the service installs no admission core: it verifies no signature, and its
answers are unsigned. Its routes are the ones its API specification declares in either
mode. The specification's declarations describe the signed mode, and its introduction
describes this one, whose callers are middlewares that send the key; every generated
client signs, so none can call a service in this mode. The storefront always signs its own
calls, and refuses to start without `credits.expected_authorities`.

What the gate does follows from the key:

- With a key, every route answers `401` to a request without it, the versioned health
  and version routes among them. `/health` and the OpenAPI pages, `/docs`, `/redoc` and
  `/openapi.json`, are open.
- With neither setting stated, the gate is open and every route answers any caller.

With signed authentication in force the key is not consulted, though a stated file is
still read at startup and refused as above.
