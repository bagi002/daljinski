import pytest

from bt_remote.config import Config
from bt_remote.context import Context
from bt_remote.errors import BadArgs, NotReady
from bt_remote.modules import youtube as yt
from bt_remote.modules.youtube import YoutubeModule, clamp_position, convert_page_videos, convert_results, parse_duration

# Skraćen stvarni izlaz yt-dlp (extract_flat) za "ytsearch:lofi".
SAMPLE = [
    {"id": "0S_SnT1ah7M", "title": "Lofi Zen - Lofi Beats", "channel": "Lofi Zen", "uploader": "Lofi Zen",
     "duration": 12067.0, "live_status": None, "ie_key": "Youtube"},
    {"id": "rFZHOHl-L8A", "title": "lofi hip hop radio", "channel": None, "uploader": "Lofi Girl",
     "duration": None, "live_status": "is_live", "ie_key": "Youtube"},
    {"id": "UCSJ4gkVC6NrvII8umztf0Ow", "title": "Lofi Girl (kanal)", "ie_key": "YoutubeTab"},
    {"id": None, "title": "bez id-a"},
    {"id": "sF80I-TQiW0", "title": None, "duration": 42825, "live_status": "was_live"},
]


def test_convert_results():
    assert convert_results(SAMPLE) == [
        {"id": "0S_SnT1ah7M", "title": "Lofi Zen - Lofi Beats", "channel": "Lofi Zen", "duration_s": 12067,
         "live": False, "thumbnail": "https://i.ytimg.com/vi/0S_SnT1ah7M/mqdefault.jpg"},
        {"id": "rFZHOHl-L8A", "title": "lofi hip hop radio", "channel": "Lofi Girl", "duration_s": None,
         "live": True, "thumbnail": "https://i.ytimg.com/vi/rFZHOHl-L8A/mqdefault.jpg"},
        {"id": "sF80I-TQiW0", "title": "", "channel": "", "duration_s": 42825,
         "live": False, "thumbnail": "https://i.ytimg.com/vi/sF80I-TQiW0/mqdefault.jpg"},
    ]


@pytest.mark.parametrize(
    "position, duration, expected",
    [(-5, 100, 0.0), (50, 100, 50.0), (150, 100, 99.5), (42.123, None, 42.1), (10, 0.2, 0.0)],
)
def test_clamp_position(position, duration, expected):
    assert clamp_position(position, duration) == expected


class FakeChrome:
    """Glumi stranicu sa videom: evaluate vraća stanje, bilježi skripte."""

    def __init__(self, state):
        self.state = state
        self.scripts = []

    async def evaluate(self, expression, await_promise=False, timeout=10.0):
        self.scripts.append(expression)
        if expression == yt.STATE_JS:
            return dict(self.state) if self.state else None
        if expression.strip().startswith("(() => {\n  const v") and "currentTime =" in expression:
            self.state["position_s"] = float(expression.split("currentTime = ")[1].split(";")[0])
            return True
        return True

    async def connect_if_running(self):
        return self.state is not None


@pytest.fixture
def module(monkeypatch):
    def make(state):
        chrome = FakeChrome(state)
        monkeypatch.setattr(yt, "get_chrome", lambda ctx: chrome)
        return YoutubeModule(Context(Config())), chrome

    return make


VIDEO = {"video_id": "edlJaN2Xwhg", "title": "t", "position_s": 100.0, "duration_s": 200.0,
         "paused": False, "ended": False, "fullscreen": True, "ad": False}


async def test_seek_and_seek_to(module):
    mod, chrome = module(dict(VIDEO))
    assert (await mod.seek(delta_s=30))["position_s"] == 130.0
    assert (await mod.seek(delta_s=-500))["position_s"] == 0.0
    assert (await mod.seek_to(position_s=999))["position_s"] == 199.5


async def test_seek_blocked_during_ad(module):
    mod, _ = module({**VIDEO, "ad": True})
    with pytest.raises(NotReady, match="reklama"):
        await mod.seek(delta_s=10)


async def test_controls_need_open_video(module):
    mod, _ = module(None)
    for call in (mod.toggle_pause(), mod.seek(delta_s=1), mod.seek_to(position_s=1), mod.fullscreen(on=True)):
        with pytest.raises(NotReady, match="nijedan video"):
            await call
    assert await mod.state() == {"video_id": None}


@pytest.mark.parametrize("vid", ["", "abc", "edlJaN2Xwhg1", "edlJaN2Xwh!", "../../etc/x"])
async def test_play_rejects_bad_id(module, vid):
    mod, _ = module(None)
    with pytest.raises(BadArgs):
        await mod.play(id=vid)


@pytest.mark.parametrize("kwargs", [{"query": "  "}, {"query": "x" * 201}, {"query": "a", "limit": 0},
                                    {"query": "a", "limit": 51}])
async def test_search_rejects_bad_args(module, kwargs):
    mod, _ = module(None)
    with pytest.raises(BadArgs):
        await mod.search(**kwargs)


async def test_close_closes_remote_chrome(module):
    mod, chrome = module(dict(VIDEO))
    calls = []

    async def close_browser():
        calls.append(1)
        return True

    chrome.close_browser = close_browser
    assert await mod.close() == {"closed": True}
    assert calls == [1]


@pytest.mark.parametrize("text, expected", [("4:05", 245), ("1:02:05", 3725), ("0:07", 7), ("UŽIVO", None), ("", None), ("1:2:3:4", None)])
def test_parse_duration(text, expected):
    assert parse_duration(text) == expected


def test_convert_page_videos_dedupes_and_limits():
    videos = [
        {"id": "edlJaN2Xwhg", "title": "A", "channel": "K", "duration": "2:20:06"},
        {"id": "edlJaN2Xwhg", "title": "dupli"},
        {"id": "loš"},
        {"id": "suoo5_h3KWU", "title": "B", "channel": "", "duration": ""},
        {"id": "0S_SnT1ah7M", "title": "C"},
    ]
    assert convert_page_videos(videos, 2) == [
        {"id": "edlJaN2Xwhg", "title": "A", "channel": "K", "duration_s": 8406, "live": False,
         "thumbnail": "https://i.ytimg.com/vi/edlJaN2Xwhg/mqdefault.jpg"},
        {"id": "suoo5_h3KWU", "title": "B", "channel": "", "duration_s": None, "live": False,
         "thumbnail": "https://i.ytimg.com/vi/suoo5_h3KWU/mqdefault.jpg"},
    ]


def _stub_search(mod, monkeypatch, page, ytdlp):
    queries = []

    def fake_search(q, limit):
        queries.append(q)
        return ytdlp(q)

    monkeypatch.setattr(yt, "search_youtube", fake_search)

    async def show(url):
        pass

    async def read_page(query):
        return page

    mod._show_youtube = show
    mod._read_results_page = read_page
    return queries


async def test_search_uses_page_list_first(module, monkeypatch):
    mod, _ = module(None)
    page = {"corrected": None, "showing_corrected": False, "videos": [
        {"id": "edlJaN2Xwhg", "title": "Niki - Make some noise", "channel": "Niki", "duration": "3:10"},
        {"id": "rFZHOHl-L8A", "title": "uživo", "channel": "K", "duration": "", "live": True},
    ]}
    queries = _stub_search(mod, monkeypatch, page, lambda q: [{"id": "x" * 11, "title": "yt-dlp"}])
    out = await mod.search(query="niki prva pesmicu")
    assert queries == []  # yt-dlp se ne koristi kad stranica ima rezultate
    assert [r["id"] for r in out["results"]] == ["edlJaN2Xwhg", "rFZHOHl-L8A"]
    assert out["results"][0]["duration_s"] == 190
    assert out["results"][1]["live"] is True
    assert out["corrected_query"] is None


async def test_search_reports_correction_shown_by_page(module, monkeypatch):
    mod, _ = module(None)
    page = {"corrected": "simo matavulj", "showing_corrected": True,
            "videos": [{"id": "edlJaN2Xwhg", "title": "A"}]}
    _stub_search(mod, monkeypatch, page, lambda q: [])
    out = await mod.search(query="sima matavluj")
    assert out["corrected_query"] == "simo matavulj"


async def test_search_falls_back_to_ytdlp_with_correction(module, monkeypatch):
    mod, _ = module(None)
    page = {"corrected": "simo matavulj", "showing_corrected": False, "videos": []}
    queries = _stub_search(mod, monkeypatch, page,
                           lambda q: [] if q == "sima matavluj" else [{"id": "x" * 11, "title": q}])
    shown = []

    async def navigate(url):
        shown.append(url)

    mod.chrome.navigate = navigate
    out = await mod.search(query="sima matavluj")
    assert shown == ["https://www.youtube.com/results?search_query=simo+matavulj"]
    assert queries == ["sima matavluj", "simo matavulj"]
    assert out["corrected_query"] == "simo matavulj"
    assert out["results"][0]["title"] == "simo matavulj"


async def test_search_falls_back_when_chrome_fails(module, monkeypatch):
    mod, _ = module(None)
    _stub_search(mod, monkeypatch, None, lambda q: [{"id": "x" * 11, "title": q}])

    async def broken(url):
        raise RuntimeError("nema Chrome-a")

    mod._show_youtube = broken
    out = await mod.search(query="lofi")
    assert out["results"][0]["title"] == "lofi"


async def test_skip_ad_needs_ad(module):
    mod, chrome = module(dict(VIDEO))
    orig = chrome.evaluate

    async def evaluate(expression, await_promise=False, timeout=10.0):
        if expression == yt.SKIP_AD_JS:
            return None
        return await orig(expression, await_promise, timeout)

    chrome.evaluate = evaluate
    with pytest.raises(NotReady, match="nema reklame"):
        await mod.skip_ad()


async def test_next_waits_for_new_video(module):
    mod, chrome = module(dict(VIDEO))
    mod.video_wait_s = 2
    orig = chrome.evaluate

    async def evaluate(expression, await_promise=False, timeout=10.0):
        if expression == yt.NEXT_JS:
            chrome.state["video_id"] = "vE3sR8Zl5Y0"
            return True
        return await orig(expression, await_promise, timeout)

    chrome.evaluate = evaluate
    assert (await mod.next())["video_id"] == "vE3sR8Zl5Y0"


async def test_set_quality_validates(module):
    mod, chrome = module(dict(VIDEO))
    data = {"current": "hd720", "preferred": "auto",
            "available": [{"id": "hd1080", "label": "1080p"}, {"id": "hd720", "label": "720p"}]}
    orig = chrome.evaluate

    async def evaluate(expression, await_promise=False, timeout=10.0):
        if expression == yt.QUALITY_JS:
            return data
        return await orig(expression, await_promise, timeout)

    chrome.evaluate = evaluate
    for bad in ("1080p", "hd1080; alert(1)", ""):
        with pytest.raises(BadArgs):
            await mod.set_quality(quality=bad)
    with pytest.raises(BadArgs, match="nema taj"):
        await mod.set_quality(quality="hd2160")
    assert await mod.set_quality(quality="hd1080") == data
    assert yt.SET_QUALITY_JS % '"hd1080"' in chrome.scripts
    assert await mod.set_quality(quality="auto") == data


async def test_play_puts_start_time_in_url(module):
    mod, chrome = module(dict(VIDEO))
    urls = []

    async def show(url):
        urls.append(url)

    async def nothing(*args):
        return None

    mod._show_youtube = show
    mod._wait_for_video = nothing
    mod._set_player_fullscreen = nothing
    await mod.play(id="edlJaN2Xwhg", start_s=90)
    await mod.play(id="edlJaN2Xwhg")
    assert urls[0].endswith("/watch?v=edlJaN2Xwhg&t=90s")
    assert urls[1].endswith("/watch?v=edlJaN2Xwhg")
    with pytest.raises(BadArgs):
        await mod.play(id="edlJaN2Xwhg", start_s=-5)
