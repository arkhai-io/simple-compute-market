"""The relay playbook variables owned by the compute family.

Each domain's codec includes the secret subset in the fields the executor
redacts from logged output. The reserved set also covers role inputs and
control results that provider options must never override.
"""

from __future__ import annotations

#: The relay's admission token, which a relayed job's variables carry.
RELAY_TOKEN_VARIABLE = "frp_auth_token"
#: The grant a proxy carries in its metadata, which a create's variables carry.
RELAY_GRANT_VARIABLE = "relay_grant"
#: The name under which a task holds the buyer-facing client's admin password.
RELAY_ADMIN_PASSWORD_VARIABLE = "relay_admin_password"

#: Every variable a relayed job's tasks carry a relay secret in.
RELAY_SECRET_VARIABLES = frozenset(
    {RELAY_TOKEN_VARIABLE, RELAY_GRANT_VARIABLE, RELAY_ADMIN_PASSWORD_VARIABLE}
)

# Global extra-vars outrank include_role vars and registered task results.
# Provider options therefore cannot select another proxy or runtime client,
# even when a direct job emits none of the relay inputs itself. Operators may
# still configure host preparation and inventory outside provider extra-vars.
RELAY_JOB_RESERVED_VARIABLES = RELAY_SECRET_VARIABLES | frozenset({
    "relay_proxy_action", "relay_proxy_name", "relay_proxy_local_ip",
    "relay_proxy_local_port", "relay_proxy_remote_port", "relay_client_config",
    "relay_proxy_library_path", "relay_proxy_teardown_library",
    "relay_admin_credentials", "relay_proxy_status", "relay_proxy_removal",
    "relay_client_baseline", "relay_privileged_port_start",
    "frp_server_addr", "frp_server_port", "frp_admin_port",
    "frp_binary_name", "frp_binary_path", "frp_install_root", "frp_version",
    "frp_platform", "frp_archives", "frp_installed", "frp_workspace",
    # frp-binary's pins, selection, digests and verdicts.
    "frp_pinned_version", "frp_pinned_archives", "frp_selected_platform",
    "frp_target_uname", "frp_archives_entry", "frp_binary_digest",
    "frp_binary_entered", "frp_binary_verdict", "frp_extracted_binary",
    # The bounded stability read of a client or frps unit.
    "frp_unit_name", "frp_unit_log", "frp_unit_outcome", "frp_unit_state",
    "relay_client_stable_seconds", "relay_client_stable_bound",
    # The buyer-facing client's check and preparation.
    "relay_client_baseline_check", "relay_client_unit_file",
    "relay_client_unit_check", "relay_client_restart_causes",
    "relay_client_installed", "relay_client_status", "relay_client_check_verdict",
    # The maintenance window a restart of an installed client or frps needs, and
    # the read that checks it, which the controller runs: its command, the service
    # and credential it uses, what it asks, its verdict, and the check made
    # immediately before a binary is placed.
    "relay_maintenance_window", "relay_maintenance_verdict",
    "relay_maintenance_read_command", "relay_client_dialled",
    "relay_maintenance_service_url", "relay_maintenance_service_principals",
    "relay_maintenance_credential_file", "relay_maintenance_credential_scheme",
    "relay_maintenance_request", "relay_maintenance_asked",
    "relay_maintenance_opening", "relay_maintenance_outcome",
    "relay_maintenance_marks_effect", "relay_maintenance_effect",
    "relay_maintenance_needed", "relay_maintenance_read",
    "relay_maintenance_differences", "relay_maintenance_installed_relay",
    "frp_binary_gate_role", "frp_binary_gate_tasks",
    # The host's recorded id, the relays a client may dial and the pending
    # restarts, and the check that an installed frps keeps its bind port.
    "relay_host_id", "relay_maintenance_endpoint", "relay_maintenance_after",
    "relay_client_pending_restart", "frp_server_pending_restart",
    "frp_server_pending_record",
    "frp_server_bind_config", "frp_server_bind_unit", "frp_server_bind_port",
    # Relay preparation: frps's restart gate and its admission plugin.
    "frp_server_config_file", "frp_server_unit_file", "frp_server_config_check",
    "frp_server_unit_check", "frp_server_restart_causes", "frp_server_installed",
    "frp_grant_admission_address", "frp_grant_admission_artifact_stats",
    "frp_grant_admission_candidate_check", "frp_grant_admission_candidate_config",
    "frp_grant_admission_checked_config", "frp_grant_admission_config_result",
    "frp_grant_admission_existing_config", "frp_grant_admission_installed",
    "frp_grant_admission_previous_check", "frp_grant_admission_program_result",
    "frp_grant_admission_python_version", "frp_grant_admission_release",
    "frp_grant_admission_restart_required", "frp_grant_admission_running",
    "frp_grant_admission_unit_result", "frp_grant_admission_workspace",
})

__all__ = [
    "RELAY_JOB_RESERVED_VARIABLES",
    "RELAY_ADMIN_PASSWORD_VARIABLE",
    "RELAY_GRANT_VARIABLE",
    "RELAY_SECRET_VARIABLES",
    "RELAY_TOKEN_VARIABLE",
]
