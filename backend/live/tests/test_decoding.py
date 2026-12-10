"""Accented fighter names survive the live decoding path, and no fixture is mojibake.

The live path is sources._get: a real HTTP request (here to a local server
sending fixed bytes), then the reply turned into JSON. The replies are UTF-8
bytes under each Content-Type the sources might send, plus UFC.com-style
\\u escapes. The Nov 21 ESPN fixture was once saved through a cp1252 pipe
("Procházka" became "ProchÃ¡zka"); the fixture check catches that for every
fixture, including ones made later from a recording.
"""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from core.config import settings
from live import sources
from live.replay.rebuild import FIXTURES

ACCENTED = "Jiří Procházka"
ESPN_DOC = json.loads((FIXTURES / "nov21_espn_final.json").read_text(encoding="utf-8"))


def _ufc_doc() -> dict:
    """The Nov 21 UFC.com feed with Prochazka's name as it would read with accents (UFC.com folds them today)."""
    doc = json.loads((FIXTURES / "nov21_ufc_final.json").read_text(encoding="utf-8"))
    for f in doc["LiveEventDetail"]["FightCard"]:
        for x in f["Fighters"]:
            if x["Name"]["LastName"] == "Prochazka":
                x["Name"]["FirstName"], x["Name"]["LastName"] = "Jiří", "Procházka"
    return doc


@pytest.fixture
def serve(monkeypatch):
    """serve(body_bytes, content_type) points both feed URLs at a local server sending exactly that."""
    reply = {}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            if reply["type"] is not None:
                self.send_header("Content-Type", reply["type"])
            self.send_header("Content-Length", str(len(reply["body"])))
            self.end_headers()
            self.wfile.write(reply["body"])

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    monkeypatch.setattr(settings, "live_ufc_feed_url", base + "/api/v3/event/live/{fmid}.json")
    monkeypatch.setattr(settings, "live_espn_scoreboard_url", base + "/scoreboard?dates={date}")

    def set_reply(body: bytes, content_type: str | None):
        reply.update(body=body, type=content_type)

    yield set_reply
    server.shutdown()


# ESPN sends the first today; UFC.com's CloudFront the second. The others are
# what a CDN or proxy could send: requests would decode text/plain without a
# charset as ISO-8859-1.
CONTENT_TYPES = ["application/json;charset=UTF-8", "application/json", "text/plain", "application/octet-stream", None]


@pytest.mark.parametrize("content_type", CONTENT_TYPES)
def test_espn_accented_names_decode_through_the_live_path(serve, content_type):
    serve(json.dumps(ESPN_DOC, ensure_ascii=False).encode("utf-8"), content_type)
    bouts, problem = sources.read_espn(sources.fetch_espn(__import__("datetime").date(2026, 11, 21)))
    assert problem is None
    main = [b for b in bouts if "Stirling" in b.name_b]
    assert [b.name_a for b in main] == [ACCENTED]
    assert sources.orientation("Jiri Prochazka", "Navajo Stirling", main[0].name_a, main[0].name_b) == "same"


@pytest.mark.parametrize("ensure_ascii", [False, True], ids=["utf8_bytes", "u_escapes"])
@pytest.mark.parametrize("content_type", CONTENT_TYPES)
def test_ufc_accented_names_decode_through_the_live_path(serve, content_type, ensure_ascii):
    serve(json.dumps(_ufc_doc(), ensure_ascii=ensure_ascii).encode("utf-8"), content_type)
    fetched = sources.fetch_ufc(1348)
    assert fetched.ok
    bouts, *_ = sources.parse_ufc(fetched.doc)
    main = [b for b in bouts if b.fight_id == 13197]
    assert [b.name_a for b in main] == [ACCENTED]
    assert sources.orientation("Jiri Prochazka", "Navajo Stirling", main[0].name_a, main[0].name_b) == "same"


def _mojibake(text: str) -> list[str]:
    """Words that are UTF-8 read as cp1252: they turn into different, valid UTF-8 when reversed."""
    found = []
    for word in text.split():
        if word.isascii():
            continue
        try:
            repaired = word.encode("cp1252").decode("utf-8")
        except UnicodeError:
            continue          # genuine accented text ("Procházka", "Jiří") does not round-trip
        if repaired != word:
            found.append(word)
    return found


@pytest.mark.parametrize("path", sorted(FIXTURES.glob("*.json")), ids=lambda p: p.name)
def test_no_fixture_is_mojibake(path):
    assert _mojibake(path.read_text(encoding="utf-8")) == []


def test_mojibake_check_catches_the_original_fault():
    assert _mojibake("UFC 327: ProchÃ¡zka vs. Ulberg") == ["ProchÃ¡zka"]
    assert _mojibake(f"{ACCENTED} vs. Navajo Stirling, Medić") == []


def test_espn_fixture_has_the_accented_name():
    names = {c["athlete"]["displayName"] for e in ESPN_DOC["events"] for cc in e["competitions"] for c in cc["competitors"]}
    assert ACCENTED in names
