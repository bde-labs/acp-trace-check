"""Strict framing and JSON-RPC envelope validation."""
import json
import re
from typing import Any, Dict, List, Optional, Tuple

MAX_JSON_DEPTH = 128
_JSON_STRUCT_RE = re.compile(r'["\[\]{}]')


def _exceeds_json_depth(text: str, limit: int = MAX_JSON_DEPTH) -> bool:
    depth = 0
    pos = 0
    n = len(text)
    while pos < n:
        match = _JSON_STRUCT_RE.search(text, pos)
        if match is None:
            return False
        ch = match.group()
        pos = match.end()
        if ch == '"':
            while pos < n:
                end = text.find('"', pos)
                if end == -1:
                    return False
                bs = end - 1
                while bs >= pos and text[bs] == '\\':
                    bs -= 1
                pos = end + 1
                if (end - 1 - bs) % 2 == 0:
                    break
        elif ch in '[{':
            depth += 1
            if depth > limit:
                return True
        elif depth > 0:
            depth -= 1
    return False

class Invalid(ValueError):
    pass

def integer(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)

def pairs(items: List[Tuple[str, Any]]) -> Dict[str, Any]:
    result = {}  # type: Dict[str, Any]
    for key, value in items:
        if key in result:
            raise Invalid('duplicate key ' + json.dumps(key))
        result[key] = value
    return result

def constant(value: str) -> Any:
    raise Invalid('number ' + value + ' is not allowed')

def parse_int(value: str) -> int:
    if len(value.lstrip('-')) > 1000:
        raise Invalid('number with more than 1000 digits is not allowed')
    return int(value)

def read_line(raw: bytes) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    try:
        text = raw.decode('utf-8')
    except UnicodeDecodeError:
        return None, 'line is not valid UTF-8'
    if _exceeds_json_depth(text):
        return None, 'JSON is nested too deeply'
    try:
        obj = json.loads(text, object_pairs_hook=pairs, parse_constant=constant, parse_int=parse_int)
    except Invalid as exc:
        return None, str(exc)
    except json.JSONDecodeError:
        return None, 'line is not valid JSON'
    except RecursionError:
        return None, 'JSON is nested too deeply'
    def fail(message: str) -> Tuple[None, str]:
        return None, message
    if not isinstance(obj, dict): return fail('line is not a JSON object')
    if set(obj) != {'from', 'message'}: return fail('envelope keys must be exactly from and message')
    if not isinstance(obj['from'], str) or obj['from'] not in ('client', 'agent'): return fail('from must be "client" or "agent"')
    msg = obj['message']
    if not isinstance(msg, dict): return fail('message is not a JSON object')
    for key in msg:
        if key not in ('jsonrpc', 'id', 'method', 'params', 'result', 'error'): return fail('message has unknown key ' + json.dumps(key))
    if msg.get('jsonrpc') != '2.0': return fail('jsonrpc is not "2.0"')
    method, ident, result, error = (key in msg for key in ('method', 'id', 'result', 'error'))
    if not ((method and not result and not error) or (not method and 'params' not in msg and ident and result != error)):
        return fail('not a request, notification or response')
    if ident and not (integer(msg['id']) or isinstance(msg['id'], str)): return fail('id is not an integer or string')
    if method:
        if not isinstance(msg['method'], str): return fail('method is not a string')
        if 'params' in msg and not isinstance(msg['params'], dict): return fail('params is not an object')
    elif error:
        err = msg['error']
        if not isinstance(err, dict): return fail('error is not an object')
        for key in err:
            if key not in ('code', 'message', 'data'): return fail('error has unknown key ' + json.dumps(key))
        if not integer(err.get('code')): return fail('error code is not an integer')
        if not isinstance(err.get('message'), str): return fail('error message is not a string')
    return obj, None
