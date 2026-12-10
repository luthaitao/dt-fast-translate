"""免费翻译引擎：必应网页版翻译（主，免 key）+ MyMemory（兜底）。

必应流程：GET bing.com/translator 页面提取 key/token/IG/IID，
再 POST /translator/api/Translate/TranslateArray。
自动识别中/英文并互译。
"""
import re
import threading

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
BING_PAGE = "https://www.bing.com/translator"
BING_API = "https://www.bing.com/translator/api/Translate/TranslateArray"
MYMEMORY_API = "https://api.mymemory.translated.net/get"

_lock = threading.Lock()
_session = None
_creds = None  # (key, token, ig, iid)


def _get_creds(force_refresh: bool = False):
    global _session, _creds
    with _lock:
        if _creds is None or force_refresh:
            s = requests.Session()
            s.headers.update({"User-Agent": UA})
            page = s.get(BING_PAGE, timeout=15).text
            m = re.search(r"params_AbusePreventionHelper = \[(\d+),\"([^\"]+)\"", page)
            ig = re.search(r'IG:"([0-9A-F]+)"', page)
            iid = re.search(r'data-iid="([^"]+)"', page)
            if not (m and ig and iid):
                raise RuntimeError("必应翻译页面参数解析失败")
            _session = s
            _creds = (m.group(1), m.group(2), ig.group(1), iid.group(1))
        return _session, _creds


def detect_target_lang(text: str) -> str:
    """含中文字符 -> 译为英文；否则 -> 译为中文。"""
    for ch in text:
        if "一" <= ch <= "鿿":
            return "en"
    return "zh-Hans"


def _bing_translate(text: str, to_lang: str) -> str:
    session, (key, token, ig, iid) = _get_creds()

    def _do():
        return session.post(
            BING_API,
            params={"from": "auto", "to": to_lang, "IG": ig, "IID": iid},
            data={"text": text, "token": token, "key": key},
            timeout=20,
        )

    resp = _do()
    if resp.status_code != 200:  # 凭据过期则刷新重试一次
        session, (key, token, ig, iid) = _get_creds(force_refresh=True)
        resp = _do()
    resp.raise_for_status()
    data = resp.json()
    return data[0]["translations"][0]["text"]


def _mymemory_translate(text: str, to_lang: str) -> str:
    langpair = f"zh-CN|{to_lang}" if to_lang == "en" else "en|zh-CN"
    r = requests.get(MYMEMORY_API, params={"q": text, "langpair": langpair}, timeout=20)
    r.raise_for_status()
    data = r.json()
    result = data.get("responseData", {}).get("translatedText", "")
    if not result or data.get("responseStatus") not in (200, "200"):
        raise RuntimeError(f"MyMemory 返回异常：{data.get('responseDetails')}")
    return result


def translate(text: str) -> str:
    """中英互译，返回译文。必应优先，失败自动切 MyMemory。失败抛出异常。"""
    text = text.strip()
    if not text:
        return ""
    to_lang = detect_target_lang(text)
    try:
        return _bing_translate(text, to_lang)
    except Exception:  # noqa: BLE001 - 主引擎失败走兜底
        return _mymemory_translate(text, to_lang)


if __name__ == "__main__":
    print(translate("你好，世界"))
    print(translate("Hello, world"))
