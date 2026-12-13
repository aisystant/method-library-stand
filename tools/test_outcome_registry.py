"""Tests of conversation outcome recording (decision record F31, WP-608).

Run: python3 -m unittest tools/test_outcome_registry.py   (no network: the card read is injected)
"""
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from outcome_registry import CONDITIONS, DUPLICATE, MAX_ASSISTANT_MESSAGES, Registry, UNKNOWN_LABEL  # noqa: E402

TEST_NAME = "manager Ivan Petrov"
TOOLS = Path(__file__).resolve().parent
CARD = "---\n" + json.dumps({
    "name": "test-method", "title": "Test method", "summary": "A method for tests.",
    "origin": {"url": "https://example.org/test-method"},
    "use_when": ["a test needs a card"], "do_not_use_when": ["never in production"]}) + "\n---\n\n# Steps\n\n1. Do it.\n"


def valid_outcome(label, **changes):
    args = {"label": label, "schema_version": "1.0", "work_product": "partly", "clear_and_convenient": "no",
            "hindered": ["too_many_questions"], "conditions": {c: c != "chosen_from_options" for c in CONDITIONS},
            "assistant_messages": 12}
    args.update(changes)
    return args


class RegistryTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.path = Path(self.dir.name) / "records.jsonl"
        self.reg = Registry(records_path=self.path, rules_version="test", verify_every=2)

    def tearDown(self):
        self.dir.cleanup()

    def records(self):
        return [json.loads(line) for line in self.path.read_text().splitlines()]

    def test_issuance_keeps_only_label_hash(self):
        given = self.reg.issue("M.1", "07fe29f2e01fcc4de4677d8bf80a5b502921c114", "card text", "card")
        (issuance,) = self.records()
        self.assertNotIn(given["label"], self.path.read_text())
        self.assertNotIn("verification_code", given)  # the AI is not told about the sample at read time
        self.assertEqual(issuance["text_variant"], "card")
        self.assertEqual(issuance["release_id"], "07fe29f2e01fcc4de4677d8bf80a5b502921c114")
        self.assertFalse(issuance["in_verification_sample"])
        self.assertEqual(len(issuance["issue_day"]), 10)  # a day, not a time

    def test_release_id_is_never_a_free_string(self):
        for given, stored in (("draft", "draft"), (TEST_NAME, "unknown"), (None, "unknown"), ("79161234567", "unknown")):
            self.reg.issue("M.1", given, "t", "card")
            self.assertEqual(self.records()[-1]["release_id"], stored, given)
        self.assertNotIn("Ivan", self.path.read_text())

    def test_valid_outcome_then_duplicate(self):
        label = self.reg.issue("M.1", "rel", "card text", "card")["label"]
        self.assertEqual(self.reg.record_outcome(valid_outcome(label)), (True, "outcome recorded", None))
        self.assertEqual(self.reg.record_outcome(valid_outcome(label)), (False, DUPLICATE, None))
        outcome = self.records()[1]
        self.assertEqual(outcome["work_product"], "partly")
        self.assertNotIn("label", outcome)

    def test_extra_field_with_a_name_is_rejected_and_not_stored(self):
        label = self.reg.issue("M.1", "rel", "card text", "card")["label"]
        for args in ({**valid_outcome(label), "note": TEST_NAME}, {**valid_outcome(label), TEST_NAME: "yes"}):
            ok, message, _ = self.reg.record_outcome(args)
            self.assertFalse(ok)
            self.assertNotIn("Ivan", message)
        self.assertNotIn("Ivan", self.path.read_text())
        self.assertEqual(len(self.records()), 1)  # the issuance only

    def test_bad_values_are_rejected(self):
        label = self.reg.issue("M.1", "rel", "card text", "card")["label"]
        bad = [valid_outcome(label, work_product="maybe"), valid_outcome(label, hindered=[]),
               valid_outcome(label, hindered=["nothing", "too_long"]), valid_outcome(label, hindered=[TEST_NAME]),
               valid_outcome(label, assistant_messages=True), valid_outcome(label, assistant_messages=-1),
               valid_outcome(label, assistant_messages=79161234567),
               valid_outcome(label, assistant_messages=MAX_ASSISTANT_MESSAGES + 1),
               valid_outcome(label, conditions={**valid_outcome(label)["conditions"], "method_result": 1}),
               valid_outcome(label, schema_version="9.0"), "not an object"]
        for args in bad:
            self.assertFalse(self.reg.record_outcome(args)[0], args)
        self.assertEqual(self.reg.record_outcome(valid_outcome("never-issued")), (False, UNKNOWN_LABEL, None))

    def test_expired_label_is_rejected(self):
        reg = Registry(records_path=self.path, rules_version="test", label_ttl_seconds=-1)
        label = reg.issue("M.1", "rel", "card text", "card")["label"]
        self.assertEqual(reg.record_outcome(valid_outcome(label)), (False, UNKNOWN_LABEL, None))

    def test_verification_sample_and_one_time_page(self):
        first = self.reg.issue("M.1", "rel", "t", "card")["label"]
        second = self.reg.issue("M.1", "rel", "t", "original")["label"]  # every 2nd issuance is sampled
        self.assertIsNone(self.reg.record_outcome(valid_outcome(first))[2])
        code = self.reg.record_outcome(valid_outcome(second))[2]  # the code is made only with the outcome
        self.assertIsNotNone(code)
        token = self.reg.redeem_page_code(code)
        self.assertIsNotNone(token)
        self.assertIsNone(self.reg.redeem_page_code(code))  # spent on opening
        self.assertFalse(self.reg.page_answer(token, "maybe", "yes"))
        self.assertTrue(self.reg.page_answer(token, "no", "yes"))
        self.assertFalse(self.reg.page_answer(token, "no", "yes"))  # one answer per page
        types = [r["type"] for r in self.records()]
        self.assertEqual(types, ["issuance", "issuance", "outcome", "outcome", "page_opened", "page_answer"])
        page = self.records()[-1]
        self.assertEqual((page["type"], page["work_product"]), ("page_answer", "no"))
        self.assertEqual(page["label_hash"], self.records()[1]["label_hash"])
        self.assertNotIn(code, self.path.read_text())

    def test_page_codes_and_tokens_expire(self):
        reg = Registry(records_path=self.path, rules_version="test", verify_every=1, page_ttl_seconds=-1)
        label = reg.issue("M.1", "rel", "t", "card")["label"]
        code = reg.record_outcome(valid_outcome(label))[2]
        self.assertIsNone(reg.redeem_page_code(code))  # expired before opening
        reg = Registry(records_path=self.path, rules_version="test", verify_every=1, page_ttl_seconds=3600)
        label = reg.issue("M.1", "rel", "t", "card")["label"]
        token = reg.redeem_page_code(reg.record_outcome(valid_outcome(label))[2])
        reg._page_tokens = {k: (0.0, v[1]) for k, v in reg._page_tokens.items()}  # let the token run out
        self.assertFalse(reg.page_answer(token, "no", "yes"))
        self.assertEqual(reg._page_tokens, {})  # purged

    def test_contract_selected_by_stand_preserves_independent_assessments(self):
        patch = json.loads((TOOLS / "instruction-leading-0.15.json").read_text())
        split = Registry(self.path, "0.15", schema_version=patch["outcome_schema_version"])
        schema = split.tool_definition["inputSchema"]
        self.assertEqual(schema["properties"]["schema_version"]["enum"], ["2.0"])
        self.assertIn("product_ready", schema["required"])
        self.assertIn("difficulty_resolved", schema["required"])
        self.assertNotIn("product_ready", self.reg.tool_definition["inputSchema"]["properties"])
        issued = split.issue("M.1", "draft", "test", "card")
        self.assertEqual(issued["criteria_version"], "2.0")
        old = valid_outcome(issued["label"])
        new = dict(old, schema_version="2.0", product_ready="yes", difficulty_resolved="no")
        for bad in (old, dict(new, schema_version="1.0"), dict(new, product_ready="unknown"),
                    dict(new, difficulty_resolved=TEST_NAME), dict(new, note=TEST_NAME),
                    {k: v for k, v in new.items() if k != "difficulty_resolved"}):
            self.assertFalse(split.record_outcome(bad)[0])
        self.assertTrue(split.record_outcome(new)[0])
        self.assertEqual(split.record_outcome(new), (False, DUPLICATE, None))
        _, saved = self.records()
        self.assertEqual((saved["work_product"], saved["product_ready"], saved["difficulty_resolved"]),
                         ("partly", "yes", "no"))
        self.assertNotIn(TEST_NAME, self.path.read_text())
        label = self.reg.issue("M.1", "draft", "t", "card")["label"]
        self.assertFalse(self.reg.record_outcome(dict(new, label=label))[0])
        self.assertFalse(self.reg.record_outcome(dict(new, label=label, schema_version="1.0"))[0])
        with self.assertRaises(ValueError):
            Registry(self.path, "unrecognized", schema_version="other")

    def test_criteria_revision_is_shared_without_rewriting_previous_trials(self):
        from tools.check_f31_assessments import RUBRIC, evaluate_delivery

        patch = json.loads((TOOLS / "instruction-leading-0.16.json").read_text())
        version = patch["outcome_criteria_version"]
        reg = Registry(self.path, "0.16", schema_version=patch["outcome_schema_version"], criteria_version=version)
        self.assertEqual(reg.issue("M.1", "draft", "test", "card")["criteria_version"], "2.1")
        old = Registry(self.path, "0.15", schema_version="2.0")
        previous = old.tool_definition["inputSchema"]["properties"]

        def reader(prompt, history, source):
            criteria = json.loads(prompt[len(RUBRIC):])
            self.assertEqual(criteria["criteria_version"], version)
            for name in ("product_ready", "difficulty_resolved"):
                wording = reg.tool_definition["inputSchema"]["properties"][name]["description"]
                self.assertEqual(criteria["fields"][name]["criterion"], wording)
                self.assertNotEqual(previous[name]["description"], wording)
            return "invalid evidence"

        verdict = evaluate_delivery([{"user": "Can I finish?", "assistant": "Save this: a plan."}], reader, version)
        self.assertEqual(verdict["invalid_reply"], "invalid evidence")
        with self.assertRaises(ValueError):
            Registry(self.path, "0.16", schema_version="2.0", criteria_version="unknown")

    def test_prior_sign_uses_shared_criteria_and_no_new_outcome_fields(self):
        from tools.check_f31_assessments import delivery_prompt
        from outcome_registry import split_criteria

        patch = json.loads((TOOLS / "instruction-leading-0.17.json").read_text())
        version = patch["outcome_criteria_version"]
        criteria = split_criteria(version)
        reg = Registry(self.path, "0.17", schema_version=patch["outcome_schema_version"], criteria_version=version)
        self.assertEqual(version, "2.2")
        self.assertIn("BEFORE choosing", delivery_prompt(criteria))
        props = reg.tool_definition["inputSchema"]["properties"]
        for key in ("difficulty_resolved", "product_ready"):
            self.assertEqual(criteria["fields"][key]["criterion"], props[key]["description"])
            self.assertTrue(props[key]["description"].startswith(split_criteria("2.1")["fields"][key]["criterion"]))
        label = reg.issue("M.1", "draft", "test", "card")["label"]
        args = valid_outcome(label, schema_version="2.0", product_ready="yes", difficulty_resolved="unknown")
        self.assertFalse(reg.record_outcome(dict(args, agreement="a written ruling"))[0])
        self.assertTrue(reg.record_outcome(args)[0])
        self.assertNotIn("a written ruling", self.path.read_text())

    def test_expired_labels_are_purged(self):
        reg = Registry(records_path=self.path, rules_version="test", label_ttl_seconds=-1)
        reg.issue("M.1", "rel", "t", "card")
        reg.issue("M.1", "rel", "t", "card")  # the next call purges the first, expired label
        self.assertLessEqual(len(reg._issued), 1)


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class ProxyTest(unittest.TestCase):
    """The proxy end to end, without the network: read (injected), record_outcome, page."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        d = Path(self.dir.name)
        (d / "card.md").write_text(CARD)
        (d / "original.md").write_text(CARD.replace("Do it.", "Do it the author's way."))
        self.records, self.log, self.port = d / "records.jsonl", d / "proxy.log", free_port()
        self.log_fh = self.log.open("w")
        self.proc = subprocess.Popen(
            [sys.executable, str(TOOLS / "card_proxy.py"), str(self.port), "TEST.1", str(d / "card.md"), "--inject",
             "--records", str(self.records), "--original", str(d / "original.md"), "--variant", "original",
             "--verify-every", "1", "--rules-version", "test-rules",
             "--instruction-patch", str(TOOLS / "instruction-leading-0.10.json")],
            stderr=self.log_fh, stdout=self.log_fh)
        for _ in range(50):
            try:
                socket.create_connection(("127.0.0.1", self.port), timeout=0.2).close()
                break
            except OSError:
                time.sleep(0.1)

    def tearDown(self):
        self.proc.terminate()
        self.proc.wait()
        self.log_fh.close()
        self.dir.cleanup()

    def call(self, name, arguments, user_agent="claude-code/test"):
        body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                           "params": {"name": name, "arguments": arguments}}).encode()
        req = urllib.request.Request(f"http://127.0.0.1:{self.port}/", data=body,
                                     headers={"Content-Type": "application/json", "User-Agent": user_agent})
        with urllib.request.urlopen(req, timeout=10) as resp:
            return json.loads(resp.read())["result"]

    def test_trial_rejects_another_listening_proxy(self):
        root = Path(self.dir.name)
        card_dir = root / "TEST.1"
        card_dir.mkdir()
        for filename in ("METHOD.md", "ORIGINAL.md"):
            (card_dir / filename).write_text(CARD)
        plan = root / "trial.plan"
        plan.write_text(f"A {self.port} instruction-leading-0.10.json TEST.1 card scenario 2\n")
        out = root / "trial"
        result = subprocess.run(
            ["bash", TOOLS / "run_outcome_trial.sh", plan, out],
            env={**os.environ, "CARDS_DIR": str(root), "SHARED_PROXY": "1",
                 "STAND_KEY_FILE": str(root / "absent-key")},
            capture_output=True, text=True, timeout=15)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("own proxy failed to bind", result.stderr)
        self.assertEqual(list(out.glob("run-*.log")), [])
        self.assertIsNone(self.proc.poll())

    def test_end_to_end_without_leaks(self):
        read = self.call("read", {"method_id": "TEST.1", "release_id": TEST_NAME})
        outcome = read["structuredContent"]["outcome"]
        self.assertIn("the author's way", read["structuredContent"]["markdown"])  # assigned variant served
        self.assertTrue(read["content"][-1]["text"].startswith("[Outcome recording]"))
        card, recording = read["content"]
        self.assertEqual(card["text"], read["structuredContent"]["markdown"])
        self.assertIn(outcome["closing_message"], recording["text"])
        self.assertNotIn("verify", json.dumps(read))  # no link at read time: the sample is not told
        label = outcome["label"]

        rejected = self.call("record_outcome", {**valid_outcome(label), "note": TEST_NAME})
        self.assertTrue(rejected["isError"])
        accepted = self.call("record_outcome", valid_outcome(label))
        self.assertFalse(accepted["isError"])
        link = re.search(r"http://\S+/verify/[\w-]+", accepted["content"][0]["text"]).group(0)

        with urllib.request.urlopen(link, timeout=10) as resp:
            form = resp.read().decode()
        token = form.split('name="token" value="', 1)[1].split('"', 1)[0]
        with self.assertRaises(urllib.error.HTTPError):  # the code works once
            urllib.request.urlopen(link, timeout=10)
        data = urllib.parse.urlencode({"token": token, "work_product": "no", "clear_and_convenient": "yes"}).encode()
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/verify", data=data, timeout=10) as resp:
            self.assertEqual(resp.status, 200)

        # A read by the stand itself makes no issuance and gets the same variant.
        stand_read = self.call("read", {"method_id": "TEST.1", "release_id": "r1"}, "method-library-stand/1")
        self.assertNotIn("outcome", stand_read["structuredContent"])
        self.assertIn("the author's way", stand_read["structuredContent"]["markdown"])

        self.proc.terminate()
        self.proc.wait()
        self.log_fh.flush()
        records = [json.loads(line) for line in self.records.read_text().splitlines()]
        self.assertEqual([r["type"] for r in records], ["issuance", "outcome", "page_opened", "page_answer"])
        self.assertEqual(records[0]["text_variant"], "original")
        self.assertEqual(records[0]["release_id"], "draft")  # not the client's release_id argument
        everything = self.records.read_text() + self.log.read_text()
        for secret in ("Ivan", label, token, link.rsplit("/", 1)[1]):
            self.assertNotIn(secret, everything)


if __name__ == "__main__":
    unittest.main()
