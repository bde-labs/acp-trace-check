"""Method and error tables for ACP v1."""
from typing import FrozenSet

# agentclientprotocol/agent-client-protocol schema/v1/meta.json,
# schema/v1/meta.unstable.json and schema/v1/schema.json, schema 1.35.0 (Nov 23, 2026).
AGENT_METHODS: FrozenSet[str] = frozenset(('initialize', 'authenticate', 'session/new', 'session/load', 'session/set_mode', 'session/set_config_option', 'session/prompt', 'session/cancel', 'session/list', 'session/delete', 'session/resume', 'session/close', 'logout'))
CLIENT_METHODS: FrozenSet[str] = frozenset(('session/request_permission', 'session/update', 'fs/write_text_file', 'fs/read_text_file', 'terminal/create', 'terminal/output', 'terminal/release', 'terminal/wait_for_exit', 'terminal/kill', 'elicitation/create', 'elicitation/complete'))
PROTOCOL_METHODS: FrozenSet[str] = frozenset(('$/cancel_request',))
UNSTABLE_METHODS: FrozenSet[str] = frozenset(('session/fork', 'session/archive', 'session/unarchive', 'session/status', 'session/options', 'session/set_title', 'providers/list', 'providers/set', 'providers/disable', 'auth/status', 'auth/status_update', 'mcp/message'))
STOP_REASONS = ('end_turn', 'max_tokens', 'max_turn_requests', 'refusal', 'cancelled')
KNOWN_ERROR_CODES: FrozenSet[int] = frozenset((-32700, -32600, -32601, -32602, -32603, -32800, -32000, -32002))

def is_reserved_code(code: int) -> bool:
    return -32768 <= code <= -32000 or -32899 <= code <= -32800
