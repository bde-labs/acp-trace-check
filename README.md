# acp-trace-check

Check saved Agent Client Protocol v1 recordings offline.

[![Checks](https://github.com/bde-labs/acp-trace-check/actions/workflows/checks.yml/badge.svg)](https://github.com/bde-labs/acp-trace-check/actions/workflows/checks.yml) ![Python 3.9+](https://img.shields.io/badge/python-3.9%2B-blue) ![Zero Dependencies](https://img.shields.io/badge/dependencies-none-brightgreen) ![MIT License](https://img.shields.io/badge/license-MIT-green)

## Quickstart

Run directly with `uvx` or install with `pipx` (Python 3.9+, zero dependencies):

```sh
# Run without installing on your own recording
uvx --from git+https://github.com/bde-labs/acp-trace-check acp-trace-check path/to/trace.ndjson

# Or install as a CLI command
pipx install git+https://github.com/bde-labs/acp-trace-check
acp-trace-check path/to/trace.ndjson

# Or clone the repository and run on a bundled sample
git clone https://github.com/bde-labs/acp-trace-check.git && cd acp-trace-check
python3 -B -m acp_trace_check samples/clean.ndjson
```

The bundled sample exits 0:

```
summary: files=1 lines=7 errors=0 warnings=0 info=0
```

Pass one or more recording paths. The command is `python3 -B -m acp_trace_check TRACE...`. `bash check` runs the unit tests and the committed samples.

Each file contains one JSON object per line, with exactly `from` (`client` or `agent`) and `message` (a JSON-RPC message). This envelope belongs to this tool. Real stdio has no direction field, so a recorder must add it. Python 3.9 or later is required.

Pass one or more recording paths. Exit 0 means no errors, 1 means at least one error, and 2 means invalid arguments or an unreadable file. Warnings and info do not cause exit 1. Findings are followed by counts and a summary.

Stdio frames must be single UTF-8 lines. Anything else on the agent's stdout breaks the transport rules. This tool only sees lines saved in the file. It rejects a null JSON-RPC `id`.

The tables use schema 1.35.0 (Nov 23, 2026). The protocol is changing about weekly. A newer agent may use methods this tool calls unknown.

| Code | Severity | Rule |
| --- | --- | --- |
| framing | error | MUST: stdio and JSON-RPC framing |
| reserved-code | warning | SHOULD: reserved error codes |
| orphan-response | error | MUST: responses match requests |
| duplicate-response | error | MUST: one response per request |
| duplicate-id | error | MUST: request matching |
| custom-method | info | Extension method |
| wrong-direction | error | MUST: method direction |
| unstable-method | warning | Unstable method |
| unknown-method | error | MUST: known or custom method |
| before-initialize | error | SHOULD: reject requests before initialization |
| before-initialize-rejected | info | SHOULD: reject requests before initialization |
| bad-protocol-version | error | MUST: initialize version |
| bad-params | error | MUST: checked method parameters |
| bad-result | error | MUST: checked method results |
| unknown-session-accepted | error | SHOULD: reject unknown sessions |
| unknown-session-code | warning | SHOULD: reject unknown sessions with code and data |
| bad-stop-reason | error | MUST: prompt stop reason |
| cancel-not-cancelled | error | MUST: cancelled prompt stop reason |
| cancel-permission | error | MUST: resolve pending permissions on cancellation |
| late-update | warning | MUST: no updates after cancellation |
| bad-option-id | error | MUST: selected permission option was offered |

Severities reflect what the recording can show. `late-update` is a warning although the rule is MUST, because ordering alone does not show intent. `unknown-session-accepted` is an error although the -32002 rule is SHOULD, because accepting a prompt for a session never created is a bug. `before-initialize` covers every client request because the docs say agents SHOULD reject any request before initialization. The -32002 rule for loading or resuming a missing session is not checked.

`session/cancel` follows the prompt-turn rule: the prompt must end with `cancelled`. The separate `$/cancel_request` mechanism also allows error -32800.

This tool does not check capability gating, content blocks, tool calls, plans, terminals, file-system payloads, MCP configuration, authentication, request versus notification kind, concurrent prompts, or the v2 beta. A clean result does not mean an agent conforms.

Protocol sources: https://github.com/agentclientprotocol/agent-client-protocol (Apache-2.0) and https://agentclientprotocol.com/protocol/v1/.

## Contributing

Bug reports and sanitized recordings are welcome. Open an [issue](https://github.com/bde-labs/acp-trace-check/issues) or start a [discussion](https://github.com/bde-labs/acp-trace-check/discussions). Run `bash check` from the repository root to verify all tests offline.
