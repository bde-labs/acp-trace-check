"""Check one saved recording."""
import json
from typing import Any, Dict, List, NamedTuple, Tuple
from . import tables
from .reader import integer, read_line

class Finding(NamedTuple):
    line: int
    code: str
    severity: str
    message: str

def lines(data: bytes) -> List[bytes]:
    parts = data.split(b'\n')
    if parts[-1] == b'': parts.pop()
    return parts

def count_lines(data: bytes) -> int:
    return len(lines(data))

def check_trace(data: bytes) -> List[Finding]:
    findings = []  # type: List[Finding]
    pending = {}  # type: Dict[Tuple[str, Any], Dict[str, Any]]
    answered = {}  # type: Dict[Tuple[str, Any], int]
    sessions = set()  # type: set
    turns = {}  # type: Dict[str, Dict[str, Any]]
    late = {}  # type: Dict[str, int]
    initialized = False
    def emit(line: int, code: str, severity: str, message: str) -> None:
        findings.append(Finding(line, code, severity, message))
    def q(value: Any) -> str:
        return json.dumps(value)
    for n, raw in enumerate(lines(data), 1):
        envelope, problem = read_line(raw)
        if problem is not None:
            emit(n, 'framing', 'error', problem)
            continue
        assert envelope is not None
        side = envelope['from']
        msg = envelope['message']
        if 'method' not in msg:
            error = msg.get('error')
            if error is not None and error['code'] not in tables.KNOWN_ERROR_CODES and tables.is_reserved_code(error['code']):
                emit(n, 'reserved-code', 'warning', 'error code %s is in a reserved range but is not an ACP error code' % error['code'])
            other = 'agent' if side == 'client' else 'client'
            key = (other, msg['id'])
            if key not in pending:
                if key in answered:
                    emit(n, 'duplicate-response', 'error', 'request id %s was already answered on line %s' % (q(msg['id']), answered[key]))
                else:
                    emit(n, 'orphan-response', 'error', 'response id %s matches no earlier request from the %s' % (q(msg['id']), other))
                continue
            req = pending.pop(key)
            answered[key] = n
            method, params = req['method'], req['params']
            early_rejected = False
            if req['early']:
                if error is not None and error['code'] == -32600:
                    early_rejected = True
                    emit(req['line'], 'before-initialize-rejected', 'info', '%s request before initialize completed was rejected with -32600' % q(method))
                else:
                    emit(req['line'], 'before-initialize', 'error', '%s request before initialize completed was not rejected with -32600' % q(method))
            if not req['valid']: continue
            result = msg.get('result')
            if method == 'initialize' and error is None:
                initialized = True
            if method == 'session/new' and error is None:
                if isinstance(result, dict) and isinstance(result.get('sessionId'), str): sessions.add(result['sessionId'])
                else: emit(n, 'bad-result', 'error', 'session/new result needs sessionId (string)')
            if method in ('session/load', 'session/resume') and error is None:
                sessions.add(params['sessionId'])
            if req.get('unknown') and not early_rejected:
                sid = params['sessionId']
                if error is None:
                    emit(n, 'unknown-session-accepted', 'error', '%s for unknown session %s was accepted; error -32002 expected' % (q(method), q(sid)))
                elif error['code'] != -32002 or not isinstance(error.get('data'), dict) or error['data'].get('sessionId') != sid:
                    emit(n, 'unknown-session-code', 'warning', '%s for unknown session %s was not rejected with -32002 and data.sessionId' % (q(method), q(sid)))
            if method == 'session/prompt':
                sid = params['sessionId']
                turn = turns.get(sid)
                if turn is not None and turn['request'] is req:
                    cancel = turn['cancel']
                    if error is None:
                        has_reason = isinstance(result, dict) and 'stopReason' in result
                        reason = result['stopReason'] if has_reason else None
                        if not has_reason: emit(n, 'bad-stop-reason', 'error', 'session/prompt result has no stopReason')
                        elif reason not in tables.STOP_REASONS: emit(n, 'bad-stop-reason', 'error', 'stopReason %s is not one of %s' % (q(reason), ', '.join(tables.STOP_REASONS)))
                        if cancel is not None and reason != 'cancelled':
                            ending = 'stopReason ' + q(reason) if has_reason else 'no stopReason'
                            emit(n, 'cancel-not-cancelled', 'error', 'prompt cancelled on line %s ended with %s; "cancelled" expected' % (cancel, ending))
                    elif cancel is not None:
                        emit(n, 'cancel-not-cancelled', 'error', 'prompt cancelled on line %s ended with error %s; stopReason "cancelled" expected' % (cancel, error['code']))
                    if cancel is not None: late[sid] = n
                    del turns[sid]
            if method == 'session/request_permission':
                outcome = result.get('outcome') if isinstance(result, dict) else None
                kind = outcome.get('outcome') if isinstance(outcome, dict) else None
                cancel = req.get('cancel')
                if cancel is not None:
                    if error is not None or kind != 'cancelled':
                        emit(n, 'cancel-permission', 'error', 'permission request id %s pending at session/cancel on line %s was not answered with outcome "cancelled"' % (q(msg['id']), cancel))
                elif error is None and kind != 'cancelled':
                    option = outcome.get('optionId') if isinstance(outcome, dict) else None
                    if kind == 'selected' and isinstance(option, str):
                        if option not in [x['optionId'] for x in params['options']]: emit(n, 'bad-option-id', 'error', 'optionId %s is not an option of permission request id %s' % (q(option), q(msg['id'])))
                    else: emit(n, 'bad-result', 'error', 'session/request_permission result needs outcome "cancelled", or "selected" with a string optionId')
            continue
        method = msg['method']
        params = msg.get('params', {})
        is_request = 'id' in msg
        req = {'line': n, 'method': method, 'params': params, 'early': is_request and side == 'client' and method != 'initialize' and not initialized, 'valid': False}  # type: Dict[str, Any]
        if is_request:
            key = (side, msg['id'])
            if key in pending:
                emit(n, 'duplicate-id', 'error', 'request id %s is already pending from line %s' % (q(msg['id']), pending[key]['line']))
                continue
            pending[key] = req
            answered.pop(key, None)
        if method.startswith('_'):
            emit(n, 'custom-method', 'info', '%s is a custom extension method' % q(method)); continue
        if method in tables.PROTOCOL_METHODS: pass
        elif method in tables.AGENT_METHODS or method in tables.CLIENT_METHODS:
            expected = 'client' if method in tables.AGENT_METHODS else 'agent'
            if side != expected:
                emit(n, 'wrong-direction', 'error', '%s is sent by the %s, not the %s' % (q(method), expected, side)); continue
        elif method in tables.UNSTABLE_METHODS:
            emit(n, 'unstable-method', 'warning', '%s is an unstable ACP method' % q(method)); continue
        else:
            emit(n, 'unknown-method', 'error', '%s is not an ACP v1 method' % q(method)); continue
        if method == 'initialize' and is_request and not integer(params.get('protocolVersion')):
            emit(n, 'bad-protocol-version', 'error', 'initialize protocolVersion is not an integer')
        problem = None
        sid = params.get('sessionId')
        if method == 'session/new' and (not isinstance(params.get('cwd'), str) or not isinstance(params.get('mcpServers'), list)):
            problem = 'session/new params need cwd (string) and mcpServers (array)'
        elif method == 'session/prompt' and (not isinstance(sid, str) or not isinstance(params.get('prompt'), list)):
            problem = 'session/prompt params need sessionId (string) and prompt (array)'
        elif method == 'session/request_permission' and (not isinstance(sid, str) or not isinstance(params.get('options'), list) or any(not isinstance(x, dict) or not isinstance(x.get('optionId'), str) for x in params['options'])):
            problem = 'session/request_permission params need sessionId (string) and options (array of objects with a string optionId)'
        elif method in ('session/load', 'session/resume', 'session/set_mode', 'session/set_config_option', 'session/cancel', 'session/update') and not isinstance(sid, str):
            problem = method + ' params need sessionId (string)'
        if problem:
            emit(n, 'bad-params', 'error', problem); continue
        req['valid'] = True
        if is_request and method in ('session/prompt', 'session/set_mode', 'session/set_config_option'):
            req['unknown'] = sid not in sessions
        if is_request and method == 'session/prompt':
            turns[sid] = {'request': req, 'cancel': None}
            late.pop(sid, None)
        elif method == 'session/cancel' and sid in turns and turns[sid]['cancel'] is None:
            turns[sid]['cancel'] = n
            for item in pending.values():
                if item['valid'] and item['method'] == 'session/request_permission' and item['params']['sessionId'] == sid and 'cancel' not in item:
                    item['cancel'] = n
        elif method == 'session/update' and side == 'agent' and sid not in turns and sid in late:
            emit(n, 'late-update', 'warning', 'session/update for %s after the cancelled prompt ended on line %s' % (q(sid), late[sid]))
    for (side, ident), req in pending.items():
        if req['early']:
            emit(req['line'], 'before-initialize', 'error', '%s request before initialize completed was never answered' % q(req['method']))
        if 'cancel' in req:
            emit(req['line'], 'cancel-permission', 'error', 'permission request id %s pending at session/cancel on line %s was never answered' % (q(ident), req['cancel']))
    return sorted(findings, key=lambda finding: finding.line)
