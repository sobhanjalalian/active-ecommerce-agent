"""Model-driven agent, tested with a scripted fake model (no network, no key).

The fake answers in the Anthropic wire format, so the request/response conversion is exercised too.
"""

import json
from pathlib import Path

import pytest

from core import agent, cases, ingest, llm, llm_agent, monitor

DATA = Path(__file__).resolve().parents[1] / "data" / "active_sample.xlsx"


@pytest.fixture(scope="module")
def wb():
    return ingest.load(DATA)


def _store(wb):
    st = cases.CaseStore()
    st.replay_history(wb)
    st.apply_findings(monitor.findings(wb), wb.config.cutoff_hours)
    return st


@pytest.fixture(autouse=True)
def _cache(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "CACHE_DIR", tmp_path / "llm_cache")


def _rule_drafts(wb):
    """What the model is compared with: the rule draft before related cases are joined."""
    st = _store(wb)
    return {c["case_id"]: agent.decide(c, agent.Tools(wb, wb.config.cutoff_hours, st))
            for c in st.cases(only_open=True)}


class FakeModel:
    """Reads the case from the first message, calls two tools, then submits.
    `write(case_id, rule_draft)` returns the submit_draft arguments."""

    def __init__(self, rules, write):
        self.rules, self.write, self.requests = rules, write, []

    def __call__(self, url, headers, body, timeout):
        assert url.endswith("/v1/messages") and headers["x-api-key"] == "test-key"
        self.requests.append(body)
        msgs = body["messages"]
        case = json.loads(msgs[0]["content"].split("\n", 1)[1])
        step = sum(m["role"] == "assistant" for m in msgs)
        if step == 0:
            call = {"name": "read_latest_observation", "input": {"offer_id": case["scope_id"]}}
        elif step == 1:
            call = {"name": "estimate_impact", "input": {}}
        else:
            call = {"name": "submit_draft", "input": self.write(case["case_id"], self.rules[case["case_id"]])}
        return {"type": "message", "content": [{"type": "text", "text": "بررسی می‌کنم."},
                                               {"type": "tool_use", "id": f"t{step}", **call}],
                "usage": {"input_tokens": 100, "output_tokens": 20}}


def _client(fake, **kw):
    s = llm.Settings(provider="anthropic", api_key="test-key", model="fake-model", mode="fresh",
                     max_cases=kw.get("max_cases", 3), max_steps=kw.get("max_steps", 6))
    return llm.Client(s, transport=fake)


def _good(case_id, r):
    return {"decision": r["decision"], "action": "[مدل] " + r["action"], "reason": r["reason"], "evidence_refs": []}


def test_model_draft_kept_when_it_passes_the_guard(wb):
    rules = _rule_drafts(wb)
    fake = FakeModel(rules, _good)
    st = _store(wb)
    run = agent.run_agent(st, wb, wb.config.cutoff_hours, client=_client(fake))
    m = run["llm"]
    assert m["enabled"] and m["reviewed"] == 3 and m["used"] == 3 and m["overruled"] == 0
    assert run["llm_tokens"] == 3 * 3 * 120
    top = sorted(run["results"], key=lambda r: -r["priority"])[:3]
    for r in top:
        assert r["author"] == "model" and r["action"].startswith("[مدل] ")
        assert r["decision"] == rules[r["case_id"]]["decision"]          # rules keep the decision
        assert [t["tool"] for t in r["trace"]][-2:] == ["submit_draft", "write_draft_action"]
        saved = st.db.execute("SELECT llm FROM drafts WHERE draft_id=?", (r["draft_id"],)).fetchone()[0]
        assert json.loads(saved)["used"] is True
    # the rest stay rule drafts
    assert sum(r["author"] == "model" for r in run["results"]) == 3
    # the tool results really went back to the model in Anthropic's format
    last = fake.requests[2]["messages"]
    assert last[2]["content"][0]["type"] == "tool_result" and "observation_id" in last[2]["content"][0]["content"]


def test_invented_number_is_overruled(wb):
    rules = _rule_drafts(wb)

    def invent(cid, r):
        d = _good(cid, r)
        d["reason"] += " زیان واقعی ۹۸۷٬۶۵۴ تومان است."
        return d
    run = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours, client=_client(FakeModel(rules, invent), max_cases=1))
    r = max(run["results"], key=lambda x: x["priority"])
    assert r["author"] == "rules" and r["action"].startswith(rules[r["case_id"]]["action"])
    assert any("عددی که از هیچ ابزاری نیامده" in g and "۹۸۷٬۶۵۴" in g for g in r["llm"]["guard"])
    assert run["llm"]["overruled"] == 1


def test_wrong_decision_and_lost_safety_phrase_are_overruled(wb):
    rules = _rule_drafts(wb)

    def bold(cid, r):
        return {"decision": agent.ACTION if r["decision"] != agent.ACTION else agent.HUMAN,
                "action": "اقدام کنید.", "reason": "مشکل: چیزی.", "evidence_refs": ["OBS-NOT-SEEN"]}
    run = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours, client=_client(FakeModel(rules, bold), max_cases=2))
    for r in sorted(run["results"], key=lambda x: -x["priority"])[:2]:
        g = " | ".join(r["llm"]["guard"])
        assert r["author"] == "rules"
        assert "قاعده‌ها" in g and "OBS-NOT-SEEN" in g


def test_api_down_keeps_rule_drafts(wb):
    rules = _rule_drafts(wb)

    def down(url, headers, body, timeout):
        raise llm.LLMError("اتصال برقرار نشد")
    run = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours, client=_client(down))
    assert run["llm"]["errors"] == 3 and run["llm"]["used"] == 0
    assert all(r["action"].startswith(rules[r["case_id"]]["action"]) for r in run["results"])


def test_replay_mode_needs_a_recording(wb, tmp_path):
    rules = _rule_drafts(wb)
    fake = FakeModel(rules, _good)
    rec = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours, client=_client(fake, max_cases=1))
    assert rec["llm"]["used"] == 1
    s = llm.Settings(provider="anthropic", model="fake-model", mode="replay", max_cases=1, max_steps=6)

    def never(*a):
        raise AssertionError("replay must not call the API")
    again = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours, client=llm.Client(s, transport=never))
    assert again["llm"]["used"] == 1
    top = max(again["results"], key=lambda x: x["priority"])
    assert top["llm"]["cached"] is True and top["action"].startswith("[مدل] ")


def test_off_by_default(wb, monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    assert llm.settings().enabled is False                 # conftest sets LLM_PROVIDER=off
    run = agent.run_agent(_store(wb), wb, wb.config.cutoff_hours)
    assert run["llm"]["enabled"] is False and run["llm_tokens"] == 0


def test_openai_format_round_trip():
    s = llm.Settings(provider="openai", api_key="k", model="m", base_url="http://localhost:11434/v1")
    url, headers, body = llm._openai_request(s, "sys", [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "read_product", "args": {"product_id": "P1"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "read_product", "content": "{}"}], llm_agent.TOOLS, 100)
    assert url == "http://localhost:11434/v1/chat/completions" and body["messages"][0]["role"] == "system"
    assert body["messages"][2]["tool_calls"][0]["function"]["arguments"] == '{"product_id": "P1"}'
    r = llm._openai_parse({"choices": [{"message": {"content": None, "tool_calls": [
        {"id": "x", "function": {"name": "submit_draft", "arguments": '{"decision": "بررسی تکمیلی"}'}}]}}],
        "usage": {"prompt_tokens": 5, "completion_tokens": 2}})
    assert r.tool_calls[0]["args"]["decision"] == "بررسی تکمیلی" and r.input_tokens == 5
    assert s.enabled                                       # a local server needs no key
    # extra fields of a tool call (Gemini's thought signature) go back unchanged
    raw = {"id": "g1", "type": "function", "function": {"name": "read_product", "arguments": "{}"},
           "extra_content": {"google": {"thought_signature": "sig"}}}
    rr = llm._openai_parse({"choices": [{"message": {"content": "", "tool_calls": [raw]}}]})
    _, _, b2 = llm._openai_request(s, "sys", [{"role": "assistant", "content": "", "tool_calls": rr.tool_calls}], [], 10)
    assert b2["messages"][1]["tool_calls"][0]["extra_content"]["google"]["thought_signature"] == "sig"


def test_ask_answers_with_tools_and_flags_unsourced_numbers(wb):
    st = _store(wb)
    agent.run_agent(st, wb, wb.config.cutoff_hours, use_llm=False)
    seen = {}

    def fake(url, headers, body, timeout):
        msgs = body["messages"]
        if len(msgs) == 1:
            return {"content": [{"type": "tool_use", "id": "a", "name": "list_open_cases", "input": {}}], "usage": {}}
        res = json.loads(msgs[-1]["content"][0]["content"])
        seen["top"] = res[0]["case_id"]
        return {"content": [{"type": "text", "text": f"پرونده‌ی {res[0]['case_id']} گران‌ترین است؛ حدود ۴۴۴۴۴ تومان."}],
                "usage": {"input_tokens": 50, "output_tokens": 10}}
    out = llm_agent.ask("کدام پرونده مهم‌تر است؟", st, wb, wb.config.cutoff_hours, _client(fake))
    assert seen["top"] in out["answer"] and out["tools"] == [{"tool": "list_open_cases"}]
    assert out["warnings"] and "۴۴٬۴۴۴" in out["warnings"][0]


def test_numbers_helper_reads_persian_digits():
    assert llm_agent.numbers("۱٫۸ میلیون و ۲۵٪ و ۱۲٬۰۰۰") == [1.8, 25.0, 12000.0]


def test_fallback_model_used_when_first_is_overloaded():
    tried = []

    def transport(url, headers, body, timeout):
        tried.append(body["model"])
        if body["model"] == "big":
            raise llm.LLMError("503", retriable=True)
        return {"choices": [{"message": {"content": "ok"}}], "usage": {}}
    s = llm.Settings(provider="openai", api_key="k", model="big", mode="fresh", fallbacks=("small",))
    r = llm.Client(s, transport=transport).chat("s", [{"role": "user", "content": "q"}])
    assert r.text == "ok" and tried == ["big", "small"]

    def bad_key(url, headers, body, timeout):
        raise llm.LLMError("401", retriable=False)
    import pytest as _p
    with _p.raises(llm.LLMError):
        llm.Client(s, transport=bad_key).chat("s", [{"role": "user", "content": "q"}])


def test_ollama_native_format_and_local_last_resort():
    s = llm.Settings(provider="ollama", model="gemma4:e4b", base_url="http://localhost:11434", num_ctx=8192)
    url, headers, body = llm._ollama_request(s, "sys", [
        {"role": "user", "content": "q"},
        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "read_product", "args": {"product_id": "P1"}}]},
        {"role": "tool", "tool_call_id": "c1", "name": "read_product", "content": "{}"}], llm_agent.TOOLS, 300)
    assert url == "http://localhost:11434/api/chat" and body["stream"] is False and body["think"] is False
    assert body["options"]["num_ctx"] == 8192 and body["messages"][2]["tool_calls"][0]["function"]["arguments"] == {"product_id": "P1"}
    assert body["messages"][3] == {"role": "tool", "tool_name": "read_product", "content": "{}"}
    r = llm._ollama_parse({"message": {"content": "", "tool_calls": [{"function": {"name": "submit_draft", "arguments": {"decision": "x"}}}]},
                           "prompt_eval_count": 40, "eval_count": 9})
    assert r.tool_calls[0]["args"] == {"decision": "x"} and r.input_tokens == 40 and r.output_tokens == 9
    assert s.enabled                                       # no key needed

    # cloud model down on every attempt -> the local model answers
    seen = []

    def transport(url, headers, body, timeout):
        seen.append(url)
        if "api.anthropic.com" in url:
            raise llm.LLMError("503", retriable=True)
        return {"message": {"content": "محلی"}, "prompt_eval_count": 5, "eval_count": 2}
    s2 = llm.Settings(provider="anthropic", api_key="k", model="claude-x", mode="fresh", local_model="gemma4:e4b")
    c = llm.Client(s2, transport=transport)
    assert c.chat("s", [{"role": "user", "content": "q"}]).text == "محلی"
    assert seen[0].startswith("https://api.anthropic.com") and seen[-1] == "http://localhost:11434/api/chat"
    assert c.used_model == "ollama:gemma4:e4b"
