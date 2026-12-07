"""Knowledge base (docs-only answers), the copyable decision note, and the bounded rate limiter."""

import re
from pathlib import Path

from app.copilot import knowledge, note, service
from app.copilot.ratelimit import RateLimiter

from fakes import FakeBackend

DOCS = Path(__file__).resolve().parents[2]


def _ask(q, page=None):
    return service.ask(q, {"page": page} if page else None, "u@x", FakeBackend(), limiter=RateLimiter(100, 60))


def test_the_knowledge_base_has_at_least_eight_entries_with_a_real_source_and_no_figures():
    kb = knowledge.load()
    assert len(kb) >= 8
    for e in kb:
        assert (DOCS / e["source"]).exists(), e["id"]
        assert not re.search(r"\d|[۰-۹]", e["answer_fa"]), e["id"]                       # nothing in it can be a made-up number
        assert e["answer_fa"].count(".") <= 4, e["id"]                                      # at most four sentences


def test_a_how_does_it_work_question_is_answered_from_the_docs_with_its_source():
    a = _ask("مدل زبانی به صورت پیش فرض روشن است؟")
    assert a["status"] == "DATA_OK" and a["tools_used"][0]["name"] == "knowledge_base"
    assert a["evidence"][0]["source"] == "docs/LLM_AGENT.md"
    assert a["counter_evidence"], "the docs-only answer must say it is not live data"


def test_a_data_question_never_goes_to_the_knowledge_base():
    for q in ("سلامت داده‌ها چطور است؟", "چند تخفیف بالاتر از سقف داریم؟", "ROAS چقدر است؟"):
        assert _ask(q)["tools_used"][0]["name"] != "knowledge_base", q


def test_an_unrelated_question_is_still_unknown_not_a_knowledge_guess():
    a = _ask("امروز هوا چطور است؟")
    assert a["status"] == "OUT_OF_SCOPE" and a["decision_note"] == ""


def test_the_decision_note_repeats_the_answer_and_never_decides_anything():
    a = _ask("چند تخفیف بالاتر از سقف داریم؟", page="promotions")
    n = a["decision_note"]
    assert "صفحه: promotions" in n and "پرسش:" in n and "جمع‌بندی:" in n and "وضعیت داده:" in n
    assert "تأیید نهایی: توسط مدیر" in n and "promotions" in n
    assert "شاهد نقض یا احتیاط:" in n


def test_a_refusal_or_help_gives_no_note():
    assert _ask("این پیشنهاد را تأیید کن")["decision_note"] == ""
    assert _ask("چه کارهایی می‌توانی انجام بدهی؟")["decision_note"] == ""


def test_note_says_none_found_when_there_is_no_counter_evidence():
    out = {"status": "DATA_OK", "answer": "x", "evidence": [{"summary": "e"}], "tools_used": [{"name": "t"}],
           "counter_evidence": [], "missing_data": []}
    assert note.NONE_FOUND in note.build("q", out)


def test_rate_limiter_is_bounded_and_still_limits():
    rl = RateLimiter(max_calls=2, window_s=60, max_keys=5)
    assert rl.allow("a", now=0) and rl.allow("a", now=1) and not rl.allow("a", now=2)
    for i in range(50):
        rl.allow(f"u{i}", now=3 + i * 0.01)
    assert len(rl._hits) <= 5
    assert rl.allow("a", now=100)                                                         # the window has passed
