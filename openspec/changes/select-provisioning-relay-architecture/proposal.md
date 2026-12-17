# Select provisioning relay architecture

## Why

The bare-metal quickstart installs the AMD64 FRP binary by default even on an
ARM64 GX10. On the reported host, setup completed but the client repeatedly
exited with an executable-format error. The same FRP release worked after the
seller installed the independently verified ARM64 archive. [SCM #458](https://github.com/arkhai-io/simple-compute-market/issues/458)
records the report.

## What changes

- Select a checksum-pinned FRP archive matching the Linux target architecture.
  Cover AMD64 and ARM64. Reject unsupported targets and conflicting overrides
  before downloading or restarting anything.
- Verify the existing versioned executable before reuse. Recover a previous
  wrong-architecture or unusable installation without disturbing a usable
  binary or a running relay unnecessarily.
- Check that the buyer relay starts and stays running long enough to report a
  meaningful setup result. Preserve the existing relay configuration and
  management path. Explain the failure where the operator can act on it.
- Verify the FRP archive digests and executable architecture on both targets.
  Exercise clean setup, repeat setup, a wrong binary already installed, an
  unstartable client, and the existing AMD64 relay-server path. Keep component
  evidence and independent DEV host evidence separate.

## Scope

Reuse the existing Ansible roles and pinned [FRP release](https://github.com/fatedier/frp/releases/tag/v0.61.1).
The shared binary role also serves the VM and server paths, which must keep
their current behavior on supported targets. A live host change requires an
approved DEV fixture and a cleanup procedure. This change does not alter relay
protocols, access policy, listing publication, or any production host.
