## MODIFIED Requirements

### Requirement: The plugin is proven against pinned frp

The plugin's tests MUST run real `frps` and `frpc` at the version its pins file names, from archives verified against SHA-256 values pinned in the tool, through a gate that fails when those tests skip; its default suite MUST pass without network access. The gate MUST run on each platform the pins file names for which a runner exists, AMD64 and ARM64 among them.

#### Scenario: The gate runs without frp

- **WHEN** the real-frp gate runs and the frp tests skip or none run
- **THEN** the gate fails

#### Scenario: An archive does not match its pin

- **WHEN** a fetched frp archive's SHA-256 differs from the value the pins file records
- **THEN** the fetch fails and no binary is extracted

#### Scenario: The gate runs on ARM64

- **WHEN** the real-frp gate runs on an ARM64 runner
- **THEN** it fetches and verifies the `linux_arm64` archive and runs the real-frp tests against its binaries
