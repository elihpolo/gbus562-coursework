"""Offline tests: QA output limit, truncated answers, compact QA input, concise-report prompt rules."""
import json
import unittest
from types import SimpleNamespace
from unittest import mock

import agents


def response(stop="end_turn", text="{}"):
    return SimpleNamespace(stop_reason=stop, content=[SimpleNamespace(type="text", text=text)],
                           usage=SimpleNamespace(input_tokens=10, output_tokens=5))


class FakeClient:
    def __init__(self, resp):
        self.calls = []
        self.messages = SimpleNamespace(create=self.create)
        self.resp = resp

    def create(self, **kw):
        self.calls.append(kw)
        return self.resp


class Limits(unittest.TestCase):
    def test_qa_gets_larger_limit_others_keep_default(self):
        ok = json.dumps({"findings": [], "calculations": [], "recommendations": [], "limitations": [],
                         "approval_status": "PENDING_HUMAN_APPROVAL"})
        fc = FakeClient(response(text=ok))
        with mock.patch.object(agents, "_get_client", return_value=fc):
            agents.qa_reviewer("r", "s", [{"a": 1}], "n", "o", "c", agents.Usage())
            agents._single_call("operations_analyst", "x", agents.Usage())
        self.assertEqual(fc.calls[0]["max_tokens"], 16000)
        self.assertEqual(fc.calls[1]["max_tokens"], 8000)

    def test_truncated_answer_is_a_clear_error_not_a_result(self):
        fc = FakeClient(response(stop="max_tokens", text='{"findings": ['))
        with mock.patch.object(agents, "_get_client", return_value=fc):
            with self.assertRaises(agents.TruncatedAnswer) as cm:
                agents.qa_reviewer("r", "s", [], "n", "o", "c", agents.Usage())
        self.assertIn("16000", str(cm.exception))
        self.assertIn("discarded", str(cm.exception))
        self.assertIsInstance(cm.exception, agents.AnalysisError)
        self.assertEqual(len(fc.calls), 1)            # no automatic (paid) retry

    def test_qa_input_is_compact_json(self):
        ok = json.dumps({"findings": [], "calculations": [], "recommendations": [], "limitations": [],
                         "approval_status": "PENDING_HUMAN_APPROVAL"})
        fc = FakeClient(response(text=ok))
        with mock.patch.object(agents, "_get_client", return_value=fc):
            agents.qa_reviewer("r", "s", [{"tool": "t", "result": {"x": 1}}], "n", "o", "c", agents.Usage())
        sent = fc.calls[0]["messages"][0]["content"]
        self.assertIn('[{"tool":"t","result":{"x":1}}]', sent)

    def test_prompt_asks_for_concise_complete_output(self):
        p = agents.read_prompt("qa_reviewer")
        self.assertIn("Be concise and complete", p)
        self.assertIn("Always finish the whole JSON object", p)


if __name__ == "__main__":
    unittest.main()
