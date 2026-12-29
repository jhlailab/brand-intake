"""Only the explicit search action submits a keyword to AMap. No model or profile input."""
import json
import os
import re
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import parse_qsl, urlencode

from dotenv import dotenv_values
from pydantic import ValidationError

from .schemas import AmapPoi


def setting(name: str) -> str:
    if name in os.environ:
        return os.environ[name].strip()
    try:
        config = dotenv_values(Path.cwd() / ".env", interpolate=False, encoding="utf-8-sig")
    except (OSError, UnicodeError):
        return ""
    return (config.get(name) or "").strip()


def api_key() -> str:
    return setting("AMAP_WEB_SERVICE_KEY")


def js_key() -> str:
    return setting("AMAP_JS_KEY") if setting("AMAP_JS_SECURITY_CODE") else ""


def _text(value):
    # Missing fields from the provider can be [] or null.
    return str(value).strip() if type(value) in (str, int, float) else ""


def _candidate(item: dict) -> dict | None:
    province, city, district, street = (_text(item.get(k)) for k in ("pname", "cityname", "adname", "address"))
    location = _text(item.get("location"))
    coordinates = [s.strip() for s in location.split(",")]
    lon = lat = ""
    if len(coordinates) == 2 and all(re.fullmatch(r"-?\d{1,3}(?:\.\d{1,15})?", s) for s in coordinates):
        if abs(float(coordinates[0])) <= 180 and abs(float(coordinates[1])) <= 90:
            lon, lat = coordinates
    name = _text(item.get("name"))
    # Some results repeat the municipality, or include part of the
    # administrative path in the street field. Avoid duplicating either.
    regions = list(dict.fromkeys(s for s in (province, city, district) if s))
    for i in range(len(regions)):
        if street.startswith("".join(regions[i:])):
            regions = regions[:i]
            break
    full_address = "".join(regions) + street
    # A place name alone isn't an address. Every result must be saveable
    # as-is by the web address field, which accepts up to 200 characters.
    if not full_address or len(full_address) > 200:
        return None
    try:
        poi = AmapPoi(id=_text(item.get("id")), name=name, full_address=full_address,
                      province=province, city=city, district=district, address=street,
                      adcode=_text(item.get("adcode")), business_area=_text(item.get("business_area")),
                      longitude=lon, latitude=lat, category=_text(item.get("type")))
    except ValidationError:
        return None
    candidate = poi.model_dump()
    if lon and lat:
        query = urlencode({"position": f"{lon},{lat}", "name": name, "src": "brand-intake"}, safe=",")
        candidate["map_url"] = "https://uri.amap.com/marker?" + query
    return candidate


def _house_number(address: str) -> dict | None:
    query = urlencode({"key": api_key(), "address": address})
    conn = HTTPSConnection("restapi.amap.com", timeout=5)
    try:
        conn.request("GET", "/v3/geocode/geo?" + query)
        response = conn.getresponse()
        if response.status != 200:
            return None
        data = json.loads(response.read(1000000))
        for row in data.get("geocodes") or []:
            if not isinstance(row, dict) or row.get("level") != "门址":
                continue
            full = _text(row.get("formatted_address"))
            street = _text(row.get("street")) + _text(row.get("number"))
            prefix = address.removesuffix(street)
            regions = [_text(row.get(k)) for k in ("province","city","district")]
            if not full.endswith(address) and not (street and address.endswith(street) and prefix in (
                    *regions, "".join(regions[:2]), "".join(regions[1:]))):
                continue
            candidate = _candidate({**row, "name": "门牌定位 · " + address,
                                    "address": full, "pname": row.get("province"),
                                    "cityname": row.get("city"), "adname": row.get("district")})
            if candidate and candidate["longitude"]:
                return candidate
    except (OSError, HTTPException, ValueError, TypeError, AttributeError):
        return None
    finally:
        conn.close()


def search(keyword: str) -> list[dict]:
    short = re.sub(r"[（(][^()（）]*(?:地铁站|步行|出口|导航|米内)[^()（）]*[）)]", "", keyword).strip()
    if not re.search(r"\d+号$", short):
        return _search_places(keyword)
    exact = _house_number(short)
    try:
        places = _search_places(short)
    except ValueError:
        if not exact:
            raise
        places = []
    def rank(place):
        return not any(re.search(r"(?<!\d)" + re.escape(short) + r"(?!楼)", place[k])
                       for k in ("full_address", "name"))
    places.sort(key=rank)
    return ([exact] + places[:9]) if exact else places


def _search_places(keyword: str) -> list[dict]:
    key = api_key()
    if not key:
        raise ValueError("暂未配置高德门店搜索，可直接填写公司地址。")
    query = urlencode({"key": key, "keywords": keyword, "page": 1, "offset": 10, "extensions": "all"})
    # Do not follow redirects or log URLs containing the query-string credential.
    conn = HTTPSConnection("restapi.amap.com", timeout=7)
    try:
        conn.request("GET", "/v3/place/text?" + query)
        response = conn.getresponse()
        if response.status != 200:
            raise HTTPException()
        data = json.loads(response.read(2_000_000))
    except (OSError, HTTPException, ValueError, RecursionError):
        raise ValueError("高德门店搜索暂时不可用，可稍后重试或手动填写地址。") from None
    finally:
        conn.close()
    if not isinstance(data, dict) or _text(data.get("status")) != "1":
        raise ValueError("高德未能完成检索，请检查 Web 服务 Key 与调用额度，或手动填写地址。")
    rows = data.get("pois")
    if not isinstance(rows, list):
        return []
    return [poi for row in rows[:10] if isinstance(row, dict) and (poi := _candidate(row))]

def proxy_js(path: str, query: str):
    """Keep the JS API security code server-side and forward only to AMap."""
    if not re.fullmatch(r"[A-Za-z0-9_./-]+", path) or ".." in path or "//" in path or path.startswith("/"):
        raise ValueError("地图服务路径无效。")
    code = setting("AMAP_JS_SECURITY_CODE")
    if not code or not setting("AMAP_JS_KEY"):
        raise ValueError("尚未配置高德 JS API。")
    parameters = [(k, v) for k, v in parse_qsl(query, keep_blank_values=True, max_num_fields=100)
                  if k.lower() != "jscode"]
    parameters.append(("jscode", code))
    host = "webapi.amap.com" if path == "v4/map/styles" else "restapi.amap.com"
    conn = HTTPSConnection(host, timeout=8)
    try:
        conn.request("GET", f"/{path}?{urlencode(parameters)}")
        response = conn.getresponse()
        mime = (response.getheader("Content-Type") or "application/octet-stream").split(";")[0].strip()
        if mime in {"text/html", "image/svg+xml", "application/xhtml+xml"}:
            mime = "text/plain"
        body = response.read(8_000_001)
        if len(body) > 8_000_000 or not 200 <= response.status <= 599 or 300 <= response.status < 400:
            raise HTTPException()
        return response.status, body, mime
    except (HTTPException, OSError):
        return 502, b'{"message":"AMap upstream unavailable"}', "application/json"
    finally:
        conn.close()
