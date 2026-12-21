import pytest

from app.knowledge import base


def test_city_terms_dataset_valid():
    data = base.load_city_terms()
    assert set(data["cities"]) == {"深圳", "杭州", "成都", "西安", "三亚"}
    for city, items in data["cities"].items():
        assert len(items) == 30, city
        names = [x["term"] for x in items]
        assert len(set(names)) == 30, city
        for x in items:
            assert set(x) == {"term", "category", "aliases"}
            assert x["category"] in data["categories"]
            assert x["term"].strip()
            assert isinstance(x["aliases"], list)


def test_holidays_dataset_valid():
    data = base.load_holidays()
    assert len(data["holidays"]) == 14
    assert {h["year"] for h in data["holidays"]} == {2026, 2027}
    assert {s["year"] for s in data["sources"]} == {2026, 2027}
    for h in data["holidays"]:
        assert h["start_date"] <= h["end_date"]
        for wd in h["workdays"]:
            assert wd.startswith(str(h["year"]))
    assert {b["name"] for b in data["school_breaks"]} == {"寒假", "暑假"}
    assert all(b["approximate"] for b in data["school_breaks"])


def test_list_and_get_city_terms():
    cities = base.list_cities()
    assert len(cities) == 5
    assert base.get_city_terms("深圳市") == base.get_city_terms("深圳")
    assert base.get_city_terms("北京") == []


def test_match_city_terms_by_name_and_alias():
    hits = base.match_city_terms("三亚", "想喝清补凉")
    assert len(hits) == 1
    assert hits[0]["term"] == "清补凉"
    assert hits[0]["category"] == "美食"
    assert hits[0]["matched_keyword"] == "清补凉"

    hits = base.match_city_terms("西安", "来碗泡馍")
    assert [h["term"] for h in hits] == ["牛羊肉泡馍"]
    assert hits[0]["matched_keyword"] == "泡馍"

    hits = base.match_city_terms("成都", "带爸妈去吃火锅")
    assert [h["term"] for h in hits] == ["四川火锅"]
    assert hits[0]["matched_keyword"] == "火锅"

    hits = base.match_city_terms("成都", "想吃串串再喝盖碗茶")
    assert [h["term"] for h in hits] == ["串串香", "盖碗茶"]
    assert base.match_city_terms("成都", "想吃串串再喝盖碗茶", limit=1) == [hits[0]]


def test_match_city_terms_no_cross_city_or_empty():
    assert base.match_city_terms("深圳", "想吃肉夹馍") == []
    assert base.match_city_terms("深圳", "") == []
    assert base.match_city_terms("北京", "想吃烤鸭") == []
    assert base.match_city_terms("深圳", "随便逛逛") == []


def test_find_holiday_overlap_2026_2027_new_year():
    r = base.find_holiday_overlap("2026-12-31", 3)
    assert [h["name"] for h in r["holidays"]] == ["元旦"]
    assert r["holidays"][0]["year"] == 2027
    assert r["holidays"][0]["hit_dates"] == ["2027-01-01", "2027-01-02"]
    assert r["adjust_workdays"] == []
    assert r["school_breaks"] == []


def test_find_holiday_overlap_spring_festival_and_adjust_workdays():
    r = base.find_holiday_overlap("2027-01-31", 2)
    assert r["holidays"] == []
    assert r["adjust_workdays"] == [{"date": "2027-01-31", "reason": "春节调休上班"}]
    assert [b["name"] for b in r["school_breaks"]] == ["寒假"]

    r = base.find_holiday_overlap("2027-02-04", 2)
    assert [h["name"] for h in r["holidays"]] == ["春节"]
    assert r["holidays"][0]["hit_dates"] == ["2027-02-05"]
    assert r["school_breaks"][0]["hit_dates"] == ["2027-02-04", "2027-02-05"]


def test_find_holiday_overlap_labor_day_and_makeup_workday():
    r = base.find_holiday_overlap("2026-05-01", 5)
    assert [h["name"] for h in r["holidays"]] == ["劳动节"]
    assert r["holidays"][0]["hit_dates"] == [
        "2026-05-01", "2026-05-02", "2026-05-03", "2026-05-04", "2026-05-05"
    ]

    r = base.find_holiday_overlap("2026-05-09", 1)
    assert r["holidays"] == []
    assert r["adjust_workdays"] == [{"date": "2026-05-09", "reason": "劳动节调休上班"}]


def test_find_holiday_overlap_national_day_workday_and_summer_break():
    r = base.find_holiday_overlap("2026-09-20", 1)
    assert r["adjust_workdays"] == [{"date": "2026-09-20", "reason": "国庆节调休上班"}]

    r = base.find_holiday_overlap("2026-07-10", 2)
    assert [b["name"] for b in r["school_breaks"]] == ["暑假"]
    assert r["school_breaks"][0]["hit_dates"] == ["2026-07-10", "2026-07-11"]


def test_find_holiday_overlap_plain_days_and_bad_date():
    r = base.find_holiday_overlap("2026-12-19", 2)
    assert r["holidays"] == []
    assert r["adjust_workdays"] == []
    assert r["school_breaks"] == []

    with pytest.raises(ValueError):
        base.find_holiday_overlap("not-a-date", 2)
