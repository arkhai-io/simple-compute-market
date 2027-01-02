#!/usr/bin/env bash
# Parse both domains with their own configuration, then as the service's jobs run
# them: under the environment its startup exports.
# These absolute paths are the provisioning image's packaged IaC locations.
set -euo pipefail
export ANSIBLE_LOG_PATH=/dev/null
cd /opt/domains/bare_metal/provisioning/iac
ANSIBLE_CONFIG=ansible/ansible.cfg ansible-playbook -i localhost, ansible/playbooks/node-access.yaml --syntax-check
ANSIBLE_CONFIG=ansible/ansible.cfg ansible-playbook -i localhost, ansible/playbooks/host-kit/host-setup.yaml --syntax-check
exports="$(python -c '
import shlex
from compute_provisioning_service.app_runtime import apply_ansible_config
environ = {}
apply_ansible_config(environ=environ)
print("\n".join(f"export {name}={shlex.quote(value)}" for name, value in environ.items()))
')"
eval "$exports"
test -f "$ANSIBLE_CONFIG"
test -d "$ANSIBLE_ROLES_PATH"
cd /opt/domains/vms/provisioning/iac
IAC_SYNTAX_USE_ENV=1 bash scripts/validate_playbooks.sh
ansible-playbook -i localhost, /opt/domains/bare_metal/provisioning/iac/ansible/playbooks/node-access.yaml --syntax-check
ansible-playbook -i localhost, /opt/domains/bare_metal/provisioning/iac/ansible/playbooks/host-kit/host-setup.yaml --syntax-check
