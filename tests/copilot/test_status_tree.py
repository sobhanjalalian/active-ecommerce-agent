"""The status tree: every line comes from a read-only tool, nothing is typed in with a number, a failure never breaks it."""

from app.copilot import status_tree, tools

from fakes import FakeBackend


def _items(t):
    return [i for g in t["groups"] for i in g["items"]]


def test_the_tree_has_the_menus_areas_and_only_allowlisted_tools():
    t = status_tree.build(FakeBackend())
    assert [g["id"] for g in t["groups"]] == ["media_budget", "market", "promo_stock", "operations"]
    assert len(_items(t)) == 10 and all(i["tool"] in tools.ALLOWLIST for i in _items(t))


def test_every_line_is_the_tools_own_first_evidence_line():
    be = FakeBackend()
    for i in _items(status_tree.build(be)):
        r = tools.run_tool(i["tool"], be)
        assert i["text"] == r.evidence[0]["summary"] and i["status"] == r.status


def test_an_area_has_the_worst_status_of_its_items():
    t = status_tree.build(FakeBackend())
    for g in t["groups"]:
        assert g["status"] == tools.worst(i["status"] for i in g["items"])
    promo = next(g for g in t["groups"] if g["id"] == "promo_stock")
    assert promo["status"] == tools.PARTIAL                      # unknown policy and unknown stock make it partial


def test_a_tool_with_no_data_says_so_instead_of_inventing_a_line():
    t = status_tree.build(FakeBackend(promos=[]))
    p = next(i for i in _items(t) if i["tool"] == "promotions")
    assert p["status"] == tools.INSUFFICIENT and p["text"] == "تخفیف فعالی ثبت نشده است." and p["note"] is None


def test_a_failing_read_turns_into_one_honest_item_and_the_rest_still_work():
    class Broken(FakeBackend):
        def promotions(self, **kw):
            raise RuntimeError("db down")
    t = status_tree.build(Broken())
    p = next(i for i in _items(t) if i["tool"] == "promotions")
    assert p["status"] == tools.INSUFFICIENT and p["text"] == status_tree.MISSING_FA and p["route"] is None
    assert next(i for i in _items(t) if i["tool"] == "cases_summary")["status"] == tools.DATA_OK


def test_the_approvals_item_opens_the_queue_page():
    p = next(i for i in _items(status_tree.build(FakeBackend())) if i["tool"] == "pending_recommendations")
    assert p["route"] == "approvals"


def test_the_budget_line_has_no_english_codes():
    b = next(i for i in _items(status_tree.build(FakeBackend())) if i["tool"] == "budget_runs")
    assert "OPTIMAL" not in b["text"] and "IMPORTED" not in b["text"] and "بهینه" in b["text"]
