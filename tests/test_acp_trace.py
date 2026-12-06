"""Closed list of tests for acp-trace-check. Every case is named below."""

import contextlib
import io
import json
import os
import unittest
from typing import Any, List

from acp_trace_check import tables
from acp_trace_check.checker import check_trace
from acp_trace_check.cli import main

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SAMPLES = os.path.join(ROOT, "samples")


def msg(side: str, **fields: Any) -> str:
    body = {"jsonrpc": "2.0"}
    body.update(fields)
    return json.dumps({"from": side, "message": body})


def req(side: str, ident: Any, method: str, params: Any = None) -> str:
    if params is None:
        return msg(side, id=ident, method=method)
    return msg(side, id=ident, method=method, params=params)


def note(side: str, method: str, params: Any) -> str:
    return msg(side, method=method, params=params)


def ok(side: str, ident: Any, result: Any) -> str:
    return msg(side, id=ident, result=result)


def err(side: str, ident: Any, code: int, data: Any = None) -> str:
    error = {"code": code, "message": "made-up error"}
    if data is not None:
        error["data"] = data
    return msg(side, id=ident, error=error)


SID = "sess_demo"
TEXT = [{"type": "text", "text": "Say hello"}]
OPTIONS = [{"optionId": "allow_once", "name": "Allow", "kind": "allow_once"},
           {"optionId": "reject_once", "name": "Reject", "kind": "reject_once"}]
CHUNK = {"sessionId": SID, "update": {"sessionUpdate": "agent_message_chunk",
                                      "content": {"type": "text", "text": "Hi"}}}
PERM = {"sessionId": SID, "toolCall": {"toolCallId": "call_1"}, "options": OPTIONS}

# Lines 1-4 of most cases: a completed initialize and session/new.
PRELUDE = [
    req("client", 0, "initialize", {"protocolVersion": 1}),
    ok("agent", 0, {"protocolVersion": 1}),
    req("client", 1, "session/new", {"cwd": "/tmp/demo", "mcpServers": []}),
    ok("agent", 1, {"sessionId": SID}),
]
PROMPT = req("client", 2, "session/prompt", {"sessionId": SID, "prompt": TEXT})
CANCEL = note("client", "session/cancel", {"sessionId": SID})


def run(lines: List[Any]) -> List[str]:
    parts = [x if isinstance(x, bytes) else x.encode("utf-8") for x in lines]
    data = b"".join(p + b"\n" for p in parts)
    return [str(f.line) + " " + f.code + " " + f.severity + ": " + f.message
            for f in check_trace(data)]


class TablesTest(unittest.TestCase):
    def test_table_sizes(self) -> None:
        self.assertEqual(len(tables.AGENT_METHODS), 13)
        self.assertEqual(len(tables.CLIENT_METHODS), 11)
        self.assertEqual(len(tables.UNSTABLE_METHODS), 12)
        self.assertEqual(len(tables.STOP_REASONS), 5)
        self.assertEqual(len(tables.KNOWN_ERROR_CODES), 8)


class FramingTest(unittest.TestCase):
    def test_not_json(self) -> None:
        self.assertEqual(run([b"not json"]), ["1 framing error: line is not valid JSON"])

    def test_blank_line(self) -> None:
        self.assertEqual(run([b""]), ["1 framing error: line is not valid JSON"])

    def test_not_utf8(self) -> None:
        self.assertEqual(run([b'{"from": "client", "message": "\xff"}']),
                         ["1 framing error: line is not valid UTF-8"])

    def test_duplicate_key(self) -> None:
        self.assertEqual(run([b'{"from": "client", "from": "agent", "message": {}}']),
                         ['1 framing error: duplicate key "from"'])

    def test_nan(self) -> None:
        self.assertEqual(run([b'{"from": "client", "message": {"id": NaN}}']),
                         ["1 framing error: number NaN is not allowed"])

    def test_huge_integer(self) -> None:
        line = b'{"from": "client", "message": {"id": ' + b"9" * 1001 + b"}}"
        self.assertEqual(run([line]), [
            "1 framing error: number with more than 1000 digits is not allowed"])

    def test_too_deep(self) -> None:
        self.assertEqual(run([b"[" * 100000 + b"]" * 100000]),
                         ["1 framing error: JSON is nested too deeply"])
        self.assertEqual(run([b"[" * 129 + b"]" * 129]),
                         ["1 framing error: JSON is nested too deeply"])
        self.assertEqual(run([b"[" * 128 + b"]" * 128]),
                         ["1 framing error: line is not a JSON object"])
        quoted = json.dumps({
            "from": "client",
            "message": {
                "jsonrpc": "2.0",
                "id": r'\"' + "[" * 200 + r'\\' + "{" * 200,
                "method": "initialize",
                "params": {"protocolVersion": 1},
            },
        })
        self.assertEqual(run([quoted]), [])

    def test_top_level_not_object(self) -> None:
        self.assertEqual(run([b"[1, 2]"]), ["1 framing error: line is not a JSON object"])

    def test_envelope_keys(self) -> None:
        line = json.dumps({"from": "client", "message": {}, "time": 1})
        self.assertEqual(run([line]), [
            "1 framing error: envelope keys must be exactly from and message"])

    def test_bad_from(self) -> None:
        line = json.dumps({"from": "editor", "message": {}})
        self.assertEqual(run([line]), ['1 framing error: from must be "client" or "agent"'])

    def test_message_not_object(self) -> None:
        line = json.dumps({"from": "client", "message": "hi"})
        self.assertEqual(run([line]), ["1 framing error: message is not a JSON object"])

    def test_unknown_message_key(self) -> None:
        line = json.dumps({"from": "client", "message": {
            "jsonrpc": "2.0", "id": 0, "method": "initialize", "extra": 1}})
        self.assertEqual(run([line]), ['1 framing error: message has unknown key "extra"'])

    def test_jsonrpc_1_0(self) -> None:
        line = json.dumps({"from": "client", "message": {
            "jsonrpc": "1.0", "id": 0, "method": "initialize"}})
        self.assertEqual(run([line]), ['1 framing error: jsonrpc is not "2.0"'])

    def test_bad_shapes(self) -> None:
        shape = "1 framing error: not a request, notification or response"
        for body in ({"method": "x", "result": {}}, {"id": 1},
                     {"id": 1, "result": {}, "error": {"code": 1, "message": "m"}},
                     {"id": 1, "result": {}, "params": {}}, {}):
            body["jsonrpc"] = "2.0"
            with self.subTest(body=body):
                self.assertEqual(run([json.dumps({"from": "agent", "message": body})]),
                                 [shape])

    def test_bad_id(self) -> None:
        for ident in (True, None, 1.5, [1]):
            with self.subTest(ident=ident):
                self.assertEqual(run([req("client", ident, "initialize")]),
                                 ["1 framing error: id is not an integer or string"])

    def test_method_not_string(self) -> None:
        self.assertEqual(run([msg("client", id=0, method=5)]),
                         ["1 framing error: method is not a string"])

    def test_params_not_object(self) -> None:
        self.assertEqual(run([msg("client", id=0, method="initialize", params=[1])]),
                         ["1 framing error: params is not an object"])

    def test_bad_error_objects(self) -> None:
        cases = [
            ("oops", "error is not an object"),
            ({"code": 1, "message": "m", "extra": 1}, 'error has unknown key "extra"'),
            ({"code": "1", "message": "m"}, "error code is not an integer"),
            ({"code": True, "message": "m"}, "error code is not an integer"),
            ({"code": 1}, "error message is not a string"),
        ]
        for error, text in cases:
            with self.subTest(error=error):
                self.assertEqual(run([msg("agent", id=0, error=error)]),
                                 ["1 framing error: " + text])

    def test_framing_line_is_skipped(self) -> None:
        # The bad line is not a request, so the result after it is an orphan.
        self.assertEqual(run([b"{", ok("agent", 0, {})]), [
            "1 framing error: line is not valid JSON",
            '2 orphan-response error: response id 0 matches no earlier request from the client',
        ])


class MatchingTest(unittest.TestCase):
    def test_orphan_response(self) -> None:
        self.assertEqual(run(PRELUDE + [ok("agent", 99, {})]), [
            '5 orphan-response error: response id 99 matches no earlier request from the client'])

    def test_id_types_differ(self) -> None:
        self.assertEqual(run(PRELUDE + [ok("agent", "1", {})]), [
            '5 orphan-response error: response id "1" matches no earlier request from the client'])

    def test_duplicate_response(self) -> None:
        self.assertEqual(run(PRELUDE + [ok("agent", 1, {"sessionId": SID})]), [
            "5 duplicate-response error: request id 1 was already answered on line 4"])

    def test_duplicate_pending_id(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, PROMPT]), [
            "6 duplicate-id error: request id 2 is already pending from line 5"])

    def test_id_reuse_after_answer_passes(self) -> None:
        lines = PRELUDE + [PROMPT, ok("agent", 2, {"stopReason": "end_turn"}),
                           PROMPT, ok("agent", 2, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [])

    def test_ids_are_per_side(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 2, "session/request_permission", PERM),
                           ok("client", 2, {"outcome": {"outcome": "cancelled"}}),
                           ok("agent", 2, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [])

    def test_reserved_error_code(self) -> None:
        lines = PRELUDE + [PROMPT, err("agent", 2, -32050)]
        self.assertEqual(run(lines), [
            "6 reserved-code warning: error code -32050 is in a reserved range"
            " but is not an ACP error code"])

    def test_other_error_codes_pass(self) -> None:
        for code in (-31000, -32800, -32603, -32900, 7):
            with self.subTest(code=code):
                self.assertEqual(run(PRELUDE + [PROMPT, err("agent", 2, code)]), [])

    def test_second_reserved_range(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, err("agent", 2, -32850)]), [
            "6 reserved-code warning: error code -32850 is in a reserved range"
            " but is not an ACP error code"])


class MethodsTest(unittest.TestCase):
    def test_unknown_method(self) -> None:
        self.assertEqual(run(PRELUDE + [req("client", 5, "session/frobnicate", {})]), [
            '5 unknown-method error: "session/frobnicate" is not an ACP v1 method'])

    def test_custom_method(self) -> None:
        self.assertEqual(run(PRELUDE + [req("client", 5, "_vendor/ping", {}),
                                        ok("agent", 5, {})]), [
            '5 custom-method info: "_vendor/ping" is a custom extension method'])

    def test_unstable_method(self) -> None:
        self.assertEqual(run(PRELUDE + [req("client", 5, "session/fork", {"sessionId": SID})]), [
            '5 unstable-method warning: "session/fork" is an unstable ACP method'])

    def test_wrong_direction_agent_sends_prompt(self) -> None:
        line = req("agent", 5, "session/prompt", {"sessionId": SID, "prompt": TEXT})
        self.assertEqual(run(PRELUDE + [line]), [
            '5 wrong-direction error: "session/prompt" is sent by the client, not the agent'])

    def test_wrong_direction_client_sends_update(self) -> None:
        self.assertEqual(run(PRELUDE + [note("client", "session/update", CHUNK)]), [
            '5 wrong-direction error: "session/update" is sent by the agent, not the client'])

    def test_cancel_request_from_either_side(self) -> None:
        lines = PRELUDE + [note("client", "$/cancel_request", {"requestId": 2}),
                           note("agent", "$/cancel_request", {"requestId": 3})]
        self.assertEqual(run(lines), [])


class LifecycleTest(unittest.TestCase):
    NEW = req("client", 1, "session/new", {"cwd": "/tmp/demo", "mcpServers": []})

    def test_new_before_initialize_accepted(self) -> None:
        self.assertEqual(run([self.NEW, ok("agent", 1, {"sessionId": SID})]), [
            '1 before-initialize error: "session/new" request before initialize completed'
            " was not rejected with -32600"])

    def test_new_before_initialize_rejected(self) -> None:
        self.assertEqual(run([self.NEW, err("agent", 1, -32600)]), [
            '1 before-initialize-rejected info: "session/new" request before initialize'
            " completed was rejected with -32600"])

    def test_new_before_initialize_other_error(self) -> None:
        self.assertEqual(run([self.NEW, err("agent", 1, -32601)]), [
            '1 before-initialize error: "session/new" request before initialize completed'
            " was not rejected with -32600"])

    def test_new_before_initialize_never_answered(self) -> None:
        self.assertEqual(run([self.NEW]), [
            '1 before-initialize error: "session/new" request before initialize completed'
            " was never answered"])

    def test_new_before_initialize_response(self) -> None:
        lines = [PRELUDE[0], self.NEW, ok("agent", 0, {"protocolVersion": 1}),
                 ok("agent", 1, {"sessionId": SID})]
        self.assertEqual(run(lines), [
            '2 before-initialize error: "session/new" request before initialize completed'
            " was not rejected with -32600"])

    def test_failed_initialize_does_not_complete(self) -> None:
        lines = [PRELUDE[0], err("agent", 0, -32603), self.NEW, err("agent", 1, -32600)]
        self.assertEqual(run(lines), [
            '3 before-initialize-rejected info: "session/new" request before initialize'
            " completed was rejected with -32600"])

    def test_session_requests_before_initialize_rejected_skip_unknown_session_warning(self) -> None:
        cases = [
            ("session/prompt", {"sessionId": SID, "prompt": TEXT}),
            ("session/set_mode", {"sessionId": SID, "modeId": "ask"}),
            ("session/set_config_option", {"sessionId": SID, "configId": "c", "value": "v"}),
        ]
        for method, params in cases:
            with self.subTest(method=method):
                lines = [req("client", 1, method, params), err("agent", 1, -32600)]
                self.assertEqual(run(lines), [
                    '1 before-initialize-rejected info: "%s" request before initialize'
                    " completed was rejected with -32600" % method])

    def test_session_prompt_before_initialize_accepted_reports_both(self) -> None:
        lines = [PROMPT, ok("agent", 2, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [
            '1 before-initialize error: "session/prompt" request before initialize completed'
            " was not rejected with -32600",
            '2 unknown-session-accepted error: "session/prompt" for unknown session'
            ' "sess_demo" was accepted; error -32002 expected'])

    def test_session_prompt_before_initialize_other_error_reports_both(self) -> None:
        lines = [PROMPT, err("agent", 2, -32601)]
        self.assertEqual(run(lines), [
            '1 before-initialize error: "session/prompt" request before initialize completed'
            " was not rejected with -32600",
            '2 unknown-session-code warning: "session/prompt" for unknown session'
            ' "sess_demo" was not rejected with -32002 and data.sessionId'])

    def test_string_protocol_version(self) -> None:
        lines = [req("client", 0, "initialize", {"protocolVersion": "1"}),
                 ok("agent", 0, {"protocolVersion": 1})]
        self.assertEqual(run(lines), [
            "1 bad-protocol-version error: initialize protocolVersion is not an integer"])

    def test_missing_protocol_version(self) -> None:
        lines = [req("client", 0, "initialize"), ok("agent", 0, {"protocolVersion": 1})]
        self.assertEqual(run(lines), [
            "1 bad-protocol-version error: initialize protocolVersion is not an integer"])

    def test_new_bad_params(self) -> None:
        # A session/new with bad params never makes its result's session known.
        lines = PRELUDE + [req("client", 5, "session/new", {"cwd": "/tmp/demo"}),
                           ok("agent", 5, {"sessionId": "sess_two"}),
                           req("client", 6, "session/prompt", {"sessionId": "sess_two",
                                                               "prompt": TEXT}),
                           ok("agent", 6, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [
            "5 bad-params error: session/new params need cwd (string) and mcpServers (array)",
            '8 unknown-session-accepted error: "session/prompt" for unknown session'
            ' "sess_two" was accepted; error -32002 expected'])

    def test_new_bad_result(self) -> None:
        lines = PRELUDE[:3] + [ok("agent", 1, {"session": SID})]
        self.assertEqual(run(lines), [
            "4 bad-result error: session/new result needs sessionId (string)"])

    def test_unknown_session_accepted(self) -> None:
        line = req("client", 2, "session/prompt", {"sessionId": "sess_other", "prompt": TEXT})
        self.assertEqual(run(PRELUDE + [line, ok("agent", 2, {"stopReason": "end_turn"})]), [
            '6 unknown-session-accepted error: "session/prompt" for unknown session'
            ' "sess_other" was accepted; error -32002 expected'])

    def test_unknown_session_rejected_with_data(self) -> None:
        line = req("client", 2, "session/prompt", {"sessionId": "sess_other", "prompt": TEXT})
        answer = err("agent", 2, -32002, {"sessionId": "sess_other"})
        self.assertEqual(run(PRELUDE + [line, answer]), [])

    def test_unknown_session_rejected_without_data(self) -> None:
        line = req("client", 2, "session/prompt", {"sessionId": "sess_other", "prompt": TEXT})
        expected = ['6 unknown-session-code warning: "session/prompt" for unknown session'
                    ' "sess_other" was not rejected with -32002 and data.sessionId']
        for answer in (err("agent", 2, -32002), err("agent", 2, -32602, {"sessionId": "sess_other"}),
                       err("agent", 2, -32002, {"sessionId": SID})):
            with self.subTest(answer=answer):
                self.assertEqual(run(PRELUDE + [line, answer]), expected)

    def test_unknown_session_set_mode(self) -> None:
        line = req("client", 3, "session/set_mode", {"sessionId": "sess_other", "modeId": "ask"})
        self.assertEqual(run(PRELUDE + [line, ok("agent", 3, {})]), [
            '6 unknown-session-accepted error: "session/set_mode" for unknown session'
            ' "sess_other" was accepted; error -32002 expected'])

    def test_unknown_session_set_config_option(self) -> None:
        line = req("client", 3, "session/set_config_option",
                   {"sessionId": "sess_other", "configId": "c", "value": "v"})
        self.assertEqual(run(PRELUDE + [line, ok("agent", 3, {})]), [
            '6 unknown-session-accepted error: "session/set_config_option" for unknown'
            ' session "sess_other" was accepted; error -32002 expected'])

    def test_loaded_and_resumed_sessions_are_known(self) -> None:
        for method in ("session/load", "session/resume"):
            with self.subTest(method=method):
                lines = PRELUDE[:2] + [
                    req("client", 1, method, {"sessionId": "sess_old", "cwd": "/tmp/demo",
                                              "mcpServers": []}),
                    ok("agent", 1, {}),
                    req("client", 2, "session/prompt", {"sessionId": "sess_old", "prompt": TEXT}),
                    ok("agent", 2, {"stopReason": "end_turn"})]
                self.assertEqual(run(lines), [])

    def test_failed_load_is_not_known(self) -> None:
        lines = PRELUDE[:2] + [
            req("client", 1, "session/load", {"sessionId": "sess_old", "cwd": "/tmp/demo",
                                              "mcpServers": []}),
            err("agent", 1, -32002, {"sessionId": "sess_old"}),
            req("client", 2, "session/prompt", {"sessionId": "sess_old", "prompt": TEXT}),
            ok("agent", 2, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [
            '6 unknown-session-accepted error: "session/prompt" for unknown session'
            ' "sess_old" was accepted; error -32002 expected'])

    def test_bad_params_skip_session_rules(self) -> None:
        line = req("client", 2, "session/prompt", {"sessionId": "sess_other"})
        self.assertEqual(run(PRELUDE + [line, ok("agent", 2, {"stopReason": "done"})]), [
            "5 bad-params error: session/prompt params need sessionId (string) and prompt (array)"])

    def test_session_id_params(self) -> None:
        cases = [
            (req("client", 5, "session/prompt", {"sessionId": SID}),
             "session/prompt params need sessionId (string) and prompt (array)"),
            (req("client", 5, "session/set_mode", {"modeId": "ask"}),
             "session/set_mode params need sessionId (string)"),
            (req("client", 5, "session/set_config_option", {"sessionId": 1}),
             "session/set_config_option params need sessionId (string)"),
            (req("client", 5, "session/load", {"cwd": "/tmp/demo"}),
             "session/load params need sessionId (string)"),
            (req("client", 5, "session/resume", {}),
             "session/resume params need sessionId (string)"),
            (note("client", "session/cancel", {}),
             "session/cancel params need sessionId (string)"),
            (note("agent", "session/update", {"update": {}}),
             "session/update params need sessionId (string)"),
            (req("agent", 5, "session/request_permission", {"sessionId": SID, "options": [{}]}),
             "session/request_permission params need sessionId (string) and options"
             " (array of objects with a string optionId)"),
        ]
        for line, text in cases:
            with self.subTest(text=text):
                self.assertEqual(run(PRELUDE + [line]), ["5 bad-params error: " + text])


class TurnTest(unittest.TestCase):
    def test_bad_stop_reason(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, ok("agent", 2, {"stopReason": "done"})]), [
            '6 bad-stop-reason error: stopReason "done" is not one of end_turn, max_tokens,'
            " max_turn_requests, refusal, cancelled"])

    def test_missing_stop_reason(self) -> None:
        for result in ({}, None, "end_turn"):
            with self.subTest(result=result):
                self.assertEqual(run(PRELUDE + [PROMPT, ok("agent", 2, result)]), [
                    "6 bad-stop-reason error: session/prompt result has no stopReason"])

    def test_every_stop_reason_passes(self) -> None:
        for reason in tables.STOP_REASONS:
            with self.subTest(reason=reason):
                self.assertEqual(run(PRELUDE + [PROMPT, ok("agent", 2, {"stopReason": reason})]),
                                 [])

    def test_cancel_then_end_turn(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, CANCEL, ok("agent", 2, {"stopReason": "end_turn"})]), [
            '7 cancel-not-cancelled error: prompt cancelled on line 6 ended with stopReason'
            ' "end_turn"; "cancelled" expected'])

    def test_cancel_then_cancelled(self) -> None:
        lines = PRELUDE + [PROMPT, CANCEL, ok("agent", 2, {"stopReason": "cancelled"})]
        self.assertEqual(run(lines), [])

    def test_cancel_then_error(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, CANCEL, err("agent", 2, -32800)]), [
            '7 cancel-not-cancelled error: prompt cancelled on line 6 ended with error'
            ' -32800; stopReason "cancelled" expected'])

    def test_cancel_then_no_stop_reason(self) -> None:
        self.assertEqual(run(PRELUDE + [PROMPT, CANCEL, ok("agent", 2, {})]), [
            "7 bad-stop-reason error: session/prompt result has no stopReason",
            '7 cancel-not-cancelled error: prompt cancelled on line 6 ended with no'
            ' stopReason; "cancelled" expected'])

    def test_cancel_with_no_prompt_in_flight(self) -> None:
        lines = PRELUDE + [CANCEL, PROMPT, ok("agent", 2, {"stopReason": "end_turn"})]
        self.assertEqual(run(lines), [])

    def test_pending_permission_never_answered(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM),
                           CANCEL, ok("agent", 2, {"stopReason": "cancelled"})]
        self.assertEqual(run(lines), [
            "6 cancel-permission error: permission request id 7 pending at session/cancel"
            " on line 7 was never answered"])

    def test_pending_permission_selected(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM), CANCEL,
                           ok("client", 7, {"outcome": {"outcome": "selected",
                                                        "optionId": "allow_once"}}),
                           ok("agent", 2, {"stopReason": "cancelled"})]
        self.assertEqual(run(lines), [
            "8 cancel-permission error: permission request id 7 pending at session/cancel"
            ' on line 7 was not answered with outcome "cancelled"'])

    def test_pending_permission_error_answer(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM), CANCEL,
                           err("client", 7, -32603),
                           ok("agent", 2, {"stopReason": "cancelled"})]
        self.assertEqual(run(lines), [
            "8 cancel-permission error: permission request id 7 pending at session/cancel"
            ' on line 7 was not answered with outcome "cancelled"'])

    def test_pending_permission_cancelled(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM), CANCEL,
                           ok("client", 7, {"outcome": {"outcome": "cancelled"}}),
                           ok("agent", 2, {"stopReason": "cancelled"})]
        self.assertEqual(run(lines), [])

    def test_late_update_after_cancelled_prompt(self) -> None:
        lines = PRELUDE + [PROMPT, CANCEL, ok("agent", 2, {"stopReason": "cancelled"}),
                           note("agent", "session/update", CHUNK)]
        self.assertEqual(run(lines), [
            '8 late-update warning: session/update for "sess_demo" after the cancelled'
            " prompt ended on line 7"])

    def test_update_after_normal_prompt_passes(self) -> None:
        lines = PRELUDE + [PROMPT, ok("agent", 2, {"stopReason": "end_turn"}),
                           note("agent", "session/update", CHUNK)]
        self.assertEqual(run(lines), [])

    def test_next_prompt_closes_late_window(self) -> None:
        lines = PRELUDE + [PROMPT, CANCEL, ok("agent", 2, {"stopReason": "cancelled"}),
                           req("client", 3, "session/prompt", {"sessionId": SID, "prompt": TEXT}),
                           note("agent", "session/update", CHUNK),
                           ok("agent", 3, {"stopReason": "end_turn"}),
                           note("agent", "session/update", CHUNK)]
        self.assertEqual(run(lines), [])

    def test_selected_option_not_offered(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM),
                           ok("client", 7, {"outcome": {"outcome": "selected",
                                                        "optionId": "allow_always"}})]
        self.assertEqual(run(lines), [
            '7 bad-option-id error: optionId "allow_always" is not an option of permission'
            " request id 7"])

    def test_selected_option_offered_passes(self) -> None:
        lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM),
                           ok("client", 7, {"outcome": {"outcome": "selected",
                                                        "optionId": "reject_once"}})]
        self.assertEqual(run(lines), [])

    def test_bad_permission_result(self) -> None:
        for result in ({"outcome": {"outcome": "maybe"}}, {"outcome": {"outcome": "selected"}},
                       {}, None):
            with self.subTest(result=result):
                lines = PRELUDE + [PROMPT, req("agent", 7, "session/request_permission", PERM),
                                   ok("client", 7, result)]
                self.assertEqual(run(lines), [
                    '7 bad-result error: session/request_permission result needs outcome'
                    ' "cancelled", or "selected" with a string optionId'])


class CliTest(unittest.TestCase):
    def cli(self, args: List[str]) -> Any:
        out = io.StringIO()
        errs = io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(errs):
            code = main(args)
        return code, out.getvalue(), errs.getvalue()

    def test_samples_match_expected(self) -> None:
        for name, want_code in (("clean", 0), ("methods", 1), ("cancel-flow", 1),
                                ("framing", 1)):
            with self.subTest(name=name):
                path = os.path.join(SAMPLES, name + ".ndjson")
                code, out, errs = self.cli([path])
                with open(os.path.join(SAMPLES, name + ".expected"), encoding="utf-8") as fh:
                    want = fh.read().replace("samples/" + name + ".ndjson", path)
                self.assertEqual((code, out, errs), (want_code, want, ""))

    def test_two_files(self) -> None:
        clean = os.path.join(SAMPLES, "clean.ndjson")
        methods = os.path.join(SAMPLES, "methods.ndjson")
        code, out, _ = self.cli([clean, methods])
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith("summary: files=2 lines=20 errors=2 warnings=1 info=1\n"))

    def test_unreadable_file(self) -> None:
        missing = os.path.join(SAMPLES, "no-such-file.ndjson")
        code, out, errs = self.cli([os.path.join(SAMPLES, "clean.ndjson"), missing])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(errs, "acp-trace-check: error: " + missing + ": cannot read file\n")

    def test_directory_is_unreadable(self) -> None:
        code, out, errs = self.cli([SAMPLES])
        self.assertEqual((code, out), (2, ""))
        self.assertEqual(errs, "acp-trace-check: error: " + SAMPLES + ": cannot read file\n")

    def test_empty_file_bytes(self) -> None:
        self.assertEqual(check_trace(b""), [])


if __name__ == "__main__":
    unittest.main()
