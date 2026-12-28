# Ansible collections

The Ansible collections the provisioning image installs, each the archive
`ansible-galaxy` installs from, named `<namespace>-<name>-<version>.tar.gz`. They are
committed so that building the image asks Ansible Galaxy for nothing. They are the
union of what `domains/vms/provisioning/iac/ansible/requirements.yml` and
`domains/bare_metal/provisioning/iac/ansible/requirements.yml` name, which
`provisioning/compute/service/tests/unit/test_image_collections.py` holds.

They are other projects' work, unmodified, and are not under this repository's MIT
licence. Each archive holds its collection's own licence files, a GPL `COPYING` among
them, and its `MANIFEST.json` names its source repository. Each also holds that
project's own tests, whose sample private keys are public fixtures that nothing here
uses.

## Origin

The four archives of the versions below are packed from the collections installed in this
repository's published 0.5.0 provisioning image, which installed them from Galaxy. Every
file matches the checksums in its collection's own `FILES.json`; the archives' own bytes
are not Galaxy's, so their SHA-256s are not the ones Galaxy publishes.

- `ansible.posix` 1.5.4
- `community.crypto` 2.5.0
- `community.docker` 2.7.2
- `community.general` 4.8.7

An archive of any other version is Galaxy's own.

## Changing a collection

1. Change its version in each domain's `requirements.yml` that names it.
2. Download that version's archive from Galaxy, and check it against the SHA-256 Galaxy
   publishes for it.
3. Replace the archive here, take it out of the list under "Origin", and, on the
   repository owner's word, replace its entry in `scripts/reviewed-binaries.toml`, whose
   path and SHA-256 the public-content check requires of a binary file
   ([`market-change-workflow`'s "Public repository content checks"](../../../../openspec/specs/market-change-workflow/README.md#public-repository-content-checks)).
   Say in the entry's `reason` what it is.
4. Build the image and run `make test-provisioning-iac-native`.
