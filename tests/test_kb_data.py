import json
from pathlib import Path

from app.knowledge import base as kb_base

SPOTS_PATH = Path(kb_base.__file__).resolve().parents[2] / "knowledge" / "city_spots.json"
PARTIES = {"solo", "couple", "friends", "family_kids", "family_elders"}


def test_city_spots_file_has_30_cities_25_to_40():
    data = json.loads(SPOTS_PATH.read_text(encoding="utf-8"))
    assert isinstance(data, dict) and len(data) == 30
    for city, spots in data.items():
        # 已扩到每城 25 个；后续可继续扩到上限 40
        assert 25 <= len(spots) <= 40, city
        names = [s["name"] for s in spots]
        assert len(set(names)) == len(spots), f"{city} 有重名景点"
        for s in spots:
            assert set(s) == {"name", "aliases", "category", "activities", "tags", "best_for"}
            assert s["name"] and isinstance(s["aliases"], list)
            assert isinstance(s["category"], str) and s["category"]
            assert 1 <= len(s["activities"]) <= 4
            assert 2 <= len(s["tags"]) <= 4
            assert set(s["best_for"]) <= PARTIES


def test_real_city_spots_loaded_by_context():
    kb_base.load_city_spots.cache_clear()
    try:
        assert len(kb_base.get_city_spots("杭州市")) == 25
        assert len(kb_base.get_city_spots("上海")) == 25
        assert kb_base.get_city_spots("深圳") == []
        ref = kb_base.get_reference_spots("深圳")
        assert ref and ref["reference_city"] == "广州" and len(ref["spots"]) == 6
    finally:
        kb_base.load_city_spots.cache_clear()
