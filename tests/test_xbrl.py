import json

from app.services.xbrl import accepted_concept, parse_period, parse_xbrl_json
from tests.conftest import FIX, TEF, VOLVO


def load(lei, name):
    return (FIX / "xbrl" / lei / name).read_bytes()


def test_period_conversion_instant_and_duration():
    from datetime import date

    assert parse_period("2025-01-01T00:00:00") == (None, date(2024, 12, 31))  # balance at 31 Dec 2024
    assert parse_period("2024-01-01T00:00:00/2025-01-01T00:00:00") == (date(2024, 1, 1), date(2024, 12, 31))


def test_real_telefonica_fy2024_values_and_dates():
    p = parse_xbrl_json(load(TEF, "549300EEJH4FEPDBBR25-20241231-en.json"), TEF)
    assert p.standard == "IFRS" and p.currency == "EUR" and p.conflicts == []
    from datetime import date

    by = {(f.concept, f.start, f.end): f.value for f in p.facts}
    assert by[("ifrs-full:Assets", None, date(2024, 12, 31))] == 100502000000
    assert by[("ifrs-full:Revenue", date(2024, 1, 1), date(2024, 12, 31))] == 41315000000
    assert by[("ifrs-full:Assets", None, date(2023, 12, 31))] == 104324000000  # prior-year comparative is kept with its own date


def test_volvo_retained_earnings_comes_from_equity_component():
    p = parse_xbrl_json(load(VOLVO, "abvolvo-2024-12-31-sv.json"), VOLVO)
    re_ = [f for f in p.facts if f.concept == "ifrs-full:RetainedEarnings" and str(f.end) == "2024-12-31"]
    assert len(re_) == 1 and re_[0].value == 179590000000


def test_other_entity_and_dimensioned_facts_are_ignored():
    dm = {"concept": "ifrs-full:Assets", "entity": "scheme:OTHER", "period": "2025-01-01T00:00:00", "unit": "iso4217:EUR"}
    assert accepted_concept(dm, TEF) is None
    dm["entity"] = f"scheme:{TEF}"
    assert accepted_concept(dm, TEF) == "ifrs-full:Assets"
    assert accepted_concept({**dm, "ifrs-full:SegmentsAxis": "x"}, TEF) is None
    assert accepted_concept({**dm, "unit": "xbrli:shares"}, TEF) is None


def test_conflicting_duplicates_are_dropped_not_guessed():
    def fact(v):
        return {"value": v, "dimensions": {"concept": "ifrs-full:Assets", "entity": f"scheme:{TEF}", "period": "2025-01-01T00:00:00", "unit": "iso4217:EUR"}}

    doc = {"documentInfo": {"namespaces": {"ifrs-full": "https://xbrl.ifrs.org/taxonomy/2022-03-24/ifrs-full"}}, "facts": {"a": fact("10"), "b": fact("10"), "c": fact("11")}}
    p = parse_xbrl_json(json.dumps(doc), TEF)
    assert p.facts == [] and len(p.conflicts) == 1
    doc["facts"].pop("c")
    assert len(parse_xbrl_json(json.dumps(doc), TEF).facts) == 1  # identical duplicates collapse
