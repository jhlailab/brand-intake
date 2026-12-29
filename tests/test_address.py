"""Synthetic place responses only. No provider, .env file or real merchant profile."""
import json
from urllib.parse import parse_qs, urlparse

import pytest

from brand_intake import amap
from brand_intake.engine import _interview_context, _view
from brand_intake.interview import _plan
from brand_intake.schemas import Profile
from brand_intake.workspace import Workspace


PLACE = dict(id="POI-test", name="蓝月工坊", pname="示例市", cityname="示例市",
             adname="南区", address="南区虚构街17号", location="101.51, 32.62",
             business_area=[], adcode="888888", type="假设分类")


def test_search_is_explicit_and_returns_saveable_addresses_only(monkeypatch, tmp_path):
    sent = []

    class Connection:
        def __init__(self, host, timeout):
            assert host == "restapi.amap.com" and timeout > 0

        def request(self, method, path):
            sent.append((method, urlparse(path)))

        def getresponse(self):
            return self

        status = 200

        def read(self, size):
            rows = [None, {"name": "无地址"}, {}, dict(PLACE, address="甲" * 201),
                    PLACE, dict(PLACE, location="88,91", address=None)]
            return json.dumps({"status": "1", "pois": rows}).encode()[:size]

        def close(self):
            pass

    monkeypatch.setattr(amap, "HTTPSConnection", Connection)
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", "test-key")
    ws = Workspace(tmp_path)
    assert ws.action("sessions", {})["amap_enabled"] and not sent
    first, second = ws.action("places", {"keyword": "工坊 & 手作", "id": "unrelated"})["places"]
    (method, url), = sent
    assert method == "GET" and url.path == "/v3/place/text"
    assert parse_qs(url.query)["keywords"] == ["工坊 & 手作"] and "unrelated" not in url.query
    assert first["full_address"] == "示例市南区虚构街17号"
    marker = urlparse(first["map_url"])
    assert marker.scheme == "https" and marker.hostname == "uri.amap.com"
    assert parse_qs(marker.query)["position"] == ["101.51,32.62"]
    assert not first["business_area"] and "test-key" not in str(first)
    assert not second["longitude"] and not second["latitude"] and "map_url" not in second
    assert not ws.action("sessions", {})["sessions"]


def test_missing_key_or_network_failure_does_not_echo_credentials(monkeypatch):
    class Offline:
        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, url):
            raise OSError(url)

        def close(self):
            pass

    monkeypatch.setattr(amap, "HTTPSConnection", Offline)
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", " ")
    with pytest.raises(ValueError, match="暂未配置"):
        amap.search("内部地址")
    monkeypatch.setenv("AMAP_WEB_SERVICE_KEY", "test-key")
    with pytest.raises(ValueError, match="手动填写") as exc:
        amap.search("内部地址")
    assert "test-key" not in str(exc.value) and "内部地址" not in str(exc.value)


def test_profile_address_is_private_even_when_identity_is_shared(tmp_path, monkeypatch):
    monkeypatch.setattr(amap, "search", lambda *args: pytest.fail("Save must never search"))
    ws = Workspace(tmp_path)
    current = ws.action("create", {})
    sid = current["profile"]["id"]

    def action(route, **args):
        nonlocal current
        result = ws.action(route, dict(args, id=sid, version=current["version"]))
        if "profile" in result:
            current = result
        return result

    candidate = amap._candidate(PLACE)
    industry = "手工乐器维护与改装"
    saved = action("basic", industry=industry, poi=candidate, name="新橡", contact="仅前台知晓")
    assert Workspace(tmp_path).action("open", {"id": sid}) == saved
    assert not action("export")["facts"]
    internal = action("export", purpose="internal")
    assert internal["brand"]["poi"]["longitude"] == "101.51"
    assert "map_url" not in internal["brand"]["poi"]

    action("fact", scope="brand", label="可接业务", value="换弦")
    key = current["profile"]["facts"][-1]["id"]
    action("review", share_identity=True, operations=[{"action": "confirm", "id": key}])
    shared = action("export", scope="*")
    assert shared["brand"]["name"] == "新橡"
    assert [f["value"] for f in shared["facts"]] == [industry]
    assert "poi" not in shared["brand"] and "仅前台知晓" not in str(shared)

    action("basic", address_public=True)
    public = action("export")
    assert [f["value"] for f in public["facts"]] == [industry, candidate["full_address"]]
    profile = Profile.model_validate(current["profile"])
    extraction = _interview_context(_view(profile), None, None)
    # Industry informs the interviewer. The extractor must not turn a
    # category into a new offering or conflate it with merchant evidence.
    assert industry not in str(extraction)
    assert _plan(profile, None)[0]["industry"] == industry
    with pytest.raises(ValueError, match="基础信息"):
        action("review", operations=[{"action": "delete", "id": current["basic"]["address"]}])
    private = ["虚构街", "仅前台知晓", "101.51", "POI-test", "蓝月工坊"]
    assert not any(token in str([extraction, _plan(profile, None)]) for token in private)
    assert not any(token in str(public) for token in private[1:])

    edited = action("basic", address="另一个店址", industry="新行业")
    assert edited["profile"]["brand"]["poi"] is None
    assert not action("export")["facts"]
    assert edited["basic"]["address"] != saved["basic"]["address"]
    action("basic", poi=candidate)
    removed = action("basic", address="", industry="")
    assert removed["profile"]["brand"]["poi"] is None
    assert not removed["basic"].get("address") and not removed["basic"].get("industry")


def test_full_address_with_walking_note_prefers_house_number(monkeypatch):
    from brand_intake import amap
    visited = []
    def lookup(address):
        visited.append(address)
        return {"full_address":"广州市天河区体育东横街13号"}
    monkeypatch.setattr(amap, "_house_number", lookup)
    monkeypatch.setattr(amap, "_search_places", lambda q: [{"full_address":"体育东横街3号", "name":"附近店"}])
    rows = amap.search("体育东横街13号(冼村地铁站B口步行420米)")
    assert visited == ["体育东横街13号"]
    assert rows[0]["full_address"].endswith("横街13号")
