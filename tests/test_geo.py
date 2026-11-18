from receptionist import geo

HHL = {"name": "黄鹤楼公园", "lng": 114.307795, "lat": 30.542529}
BRIDGE = {"name": "武汉长江大桥", "lng": 114.290288, "lat": 30.548613}
MUSEUM = {"name": "湖北省博物馆", "lng": 114.365446, "lat": 30.561506}
HBX = {"name": "户部巷美食街", "lng": 114.297575, "lat": 30.548575}


def test_distance_known_pair():
    km = geo.distance_km(HHL, MUSEUM)
    assert 5.0 < km < 6.5  # 黄鹤楼到省博直线约 5.9 km


def test_order_by_distance_keeps_first_and_goes_nearest():
    out = geo.order_by_distance([HHL, MUSEUM, BRIDGE, HBX])
    assert [s["name"] for s in out] == ["黄鹤楼公园", "户部巷美食街", "武汉长江大桥", "湖北省博物馆"]


def test_order_without_coords_is_unchanged():
    stops = [{"name": "a"}, {"name": "b"}, {"name": "c"}]
    assert geo.order_by_distance(stops) == stops


def test_transit_and_nav():
    assert geo.transit_label(HHL, HBX, "x").startswith("步行")
    assert geo.transit_label(HHL, MUSEUM, "x").startswith("地铁/打车")
    assert geo.transit_hours({}, {}, 0.5) == 0.5
    assert geo.transit_cost(HHL, HBX, 9) == 0
    assert "uri.amap.com/navigation?to=114.307795,30.542529" in geo.nav_url(HHL)
    assert "uri.amap.com/search" in geo.nav_url({"name": "无坐标"})
