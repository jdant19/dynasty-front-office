"""decide.designations: every legal 2027 plan (one tag, two RFAs) and each matched RFA's follow-ons."""
import pandas as pd

from dfo.decide.designations import follow_ons, plans_2027


def _c():
    return pd.DataFrame(dict(can_tag=[True, True, True], can_rfa=[True, False, True]), index=["lamb", "hub", "gibbs"])


def test_plans_respect_one_tag_two_rfas():
    plans = plans_2027(_c())
    assert len(plans) == 3 * 2 * 3 - 6          # minus the six with two or three tags
    for p in plans:
        assert list(p.values()).count("tag") <= 1 and list(p.values()).count("rfa") <= 2
    assert {"lamb": "go", "hub": "go", "gibbs": "tag"} in plans
    assert {"lamb": "go", "hub": "go", "gibbs": "go"} in plans


def test_follow_ons_one_2028_tag():
    fo = follow_ons({"lamb": 108.0, "gibbs": 136.0})
    assert len(fo) == 4 * 4 - 1                  # both tagged in 2028 is not allowed
    assert follow_ons({}) == [{}]
