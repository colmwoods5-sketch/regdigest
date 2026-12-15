from regdigest.models import Item
from regdigest.relevance import Profile, Subscriber, find_codes, find_commodities, tag


def item(text="", title="t"):
    return Item(id="i", source="s", source_name="S", group="eu_law", title=title, url="", text=text)


def test_profile_keywords():
    p = Profile(name="eudr", keywords=["2023/1115", "deforestation", "EUDR"])
    assert p.matches("amending Regulation (EU) 2023/1115")
    assert p.matches("deforestation-free products")
    assert p.matches("New EUDR FAQ")
    assert not p.matches("Forestry Appeals Committee (Conduct of Appeals) Rules 2026")


def test_profile_exclude():
    p = Profile(name="x", keywords=["deforestation"], exclude=["fisheries"])
    assert not p.matches("deforestation and fisheries")


def test_find_codes_with_cues_and_lists():
    text = "the entry ‘9403 30 , 9403 40 , 9403 50 and 9403 91 Wooden furniture’; ex 4008 Plates; CN code 0901"
    assert find_codes(text) == ["940330", "940340", "940350", "940391", "4008", "0901"]


def test_find_codes_ignores_years_and_numbers():
    assert find_codes("In 2026, 4401 operators filed 9403 statements under Article 4008") == []


def test_general_texts_get_no_commodity():
    text = "products like soy, cattle, oil palm, cocoa, coffee, rubber, wood and furniture"
    assert find_commodities(text) == []
    assert find_commodities("Added a note on when the European Timber Regulation applies") == []
    assert find_commodities("due diligence for timber and forest risk commodities") == []


def test_specific_commodity():
    assert find_commodities("New guidance for coffee roasters") == ["coffee"]
    it = tag(item("Guidance on ex 9403 50 wooden bedroom furniture"))
    assert it.commodities == ["wood"] and it.cn_codes == ["9403 50"]


def test_subscriber_routing():
    furniture = Subscriber("F", "f", cn_codes=["9403 50", "4008"])
    coffee = Subscriber("C", "c", cn_codes=["0901"])
    everyone = Subscriber("A", "a")
    wood_item = tag(item("Wooden furniture guidance, ex 9403 50"))
    general = tag(item("Applies to all relevant commodities"))
    assert furniture.wants(wood_item) and furniture.code_hits(wood_item) == ["9403 50"]
    assert not coffee.wants(wood_item)
    assert coffee.wants(general) and everyone.wants(wood_item)
    assert furniture.commodities == ["wood", "rubber"]
