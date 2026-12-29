"""The public page: is it up to date, does everything on it exist, and does it keep to itself?"""

import json
import re
import shutil
from html.parser import HTMLParser

import pytest

from ukcb.agent.without import RESULTS, total
from ukcb.runs import read_json
from ukcb.site import build as site
from ukcb.site.build import OUT, as_data, as_written, pick_tests
from ukcb.site.calls import changed_words


class Page(HTMLParser):
    """Every tag on a page, with what it points at."""

    def __init__(self, html: str):
        super().__init__()
        self.tags: list[tuple[str, dict]] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def all(self, *names) -> list[dict]:
        return [attrs for tag, attrs in self.tags if tag in names]


@pytest.fixture(scope="module")
def fresh(tmp_path_factory):
    """The page built again from the run folders, as somebody without the recordings would."""

    def not_downloaded(archive):
        raise FileNotFoundError(archive)

    out = tmp_path_factory.mktemp("site")
    (out / "sound").mkdir()
    shutil.copy(OUT / "sound" / "band.json", out / "sound")
    # The address is part of the page, so build this one for the same address.
    address = re.search(r'rel="canonical" href="([^"]+)"', (OUT / "index.html").read_text("utf-8"))
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(site, "load_clips", not_downloaded)
        site.build(address[1] if address else "", out)
    return out


def test_the_page_in_the_repo_is_the_one_this_code_builds(fresh):
    for file in sorted(f for f in fresh.rglob("*") if f.is_file()):
        name = file.relative_to(fresh)
        assert file.read_bytes() == (OUT / name).read_bytes(), f"{name}: run ukcb site"


def section(folder, name: str) -> str:
    html = (folder / "index.html").read_text("utf-8")
    return re.search(rf'<section[^>]* id="{name}">.*?</section>', html, re.DOTALL)[0]


def test_every_number_in_the_table_is_the_one_in_the_run_folder(fresh):
    runs = site.comparable_runs()
    assert len(runs) >= 3
    shown = re.findall(r'<td class="n">(\d+)<span class="of"> of (\d+)', section(fresh, "results"))
    kept = [
        (str(d["right"]), str(d["total"]))
        for run in runs
        for line in ("clean", "phone")
        for d in [read_json(run["folder"] / "summary.json")["details"][line]["all"]]
    ]
    assert shown == kept


def test_the_table_of_missing_rules_shows_what_was_measured(fresh):
    results = read_json(RESULTS)
    cells = re.findall(r'<td class="n">(?:<b>)?(\d+)(?:</b>)?<span', section(fresh, "agent"))
    rows = ["nothing", "sound", "birthday", "readback", "remember", "postcode"]
    kept = [
        n
        for r in rows
        for n in (
            total(results, r, "one")["right_booking"],
            total(results, r, "two")["right_booking"],
            total(results, r, "one", "two", "three")["wrong_booking"],
            total(results, r, "one, says yes")["wrong_booking"],
        )
    ]
    assert [int(c) for c in cells] == kept
    # The two rules that are not in the table changed nothing.
    assert results["verbatim"] == results["aloud"] == results["nothing"]


def test_every_sound_and_picture_is_there(fresh):
    html = (fresh / "index.html").read_text("utf-8")
    data = json.loads(re.search(r'id="data">(.*?)</script>', html, re.DOTALL)[1])
    page = Page(html)
    wanted = {
        f"audio/{d['clip']}-{line}.mp3" for d in data["details"] for line in ("clean", "phone")
    }
    wanted |= {f"sound/{t['clip']}-phone.png" for t in data["tests"]}
    wanted |= {b["data-sound"] for b in page.all("button") if "data-sound" in b}
    wanted |= {t["src"] for t in page.all("img", "script") if "src" in t}
    missing = sorted(name for name in wanted if not (OUT / name).exists())
    assert len(wanted) > 100 and not missing


@pytest.mark.parametrize("name", ["index.html", "record/index.html"])
def test_a_page_asks_nobody_else_for_anything(fresh, name):
    """No fonts, scripts, counters or trackers from anywhere else. A volunteer was promised that
    nothing leaves their device, and this is what keeps the promise."""
    page = Page((fresh / name).read_text("utf-8"))
    loads = [t.get("src") or "" for t in page.all("script", "img", "audio", "iframe", "source")]
    loads += [t["href"] for t in page.all("link") if t.get("rel") != "canonical"]
    assert loads and not [u for u in loads if re.match(r"(https?:)?//", u)]


def test_the_recording_page_has_no_way_to_send_anything(fresh):
    script = (fresh / "record" / "record.js").read_text("utf-8")
    ways = r"\bfetch\b|XMLHttpRequest|sendBeacon|WebSocket|EventSource|RTCPeer|https?://"
    assert not re.search(ways, script)


@pytest.mark.parametrize("name", ["index.html", "record/index.html"])
def test_a_screen_reader_can_use_the_page(fresh, name):
    page = Page((fresh / name).read_text("utf-8"))
    labelled = {t.get("for") for t in page.all("label")}
    assert all(t.get("id") in labelled for t in page.all("input", "select"))
    assert all("alt" in t for t in page.all("img"))
    assert page.all("html")[0]["lang"] == "en-GB"
    ids = [t["id"] for _, t in page.tags if "id" in t]
    assert len(ids) == len(set(ids))


def test_words_from_a_model_cannot_break_out_of_the_page():
    nasty = {"heard": "</script><script>alert(1)</script>"}
    assert "</script>" not in as_data(nasty) and json.loads(as_data(nasty)) == nasty


def test_an_answer_is_shown_the_way_the_model_wrote_it():
    assert as_written("From Urmston, to Birkenhead Central.", "birkenhead central") == (
        "Birkenhead Central"
    )
    assert as_written("Call Callie Murray", "") == ""


def test_the_listening_test_uses_only_recordings_that_fooled_a_model():
    def detail(clip, want, *marks, kind="name"):
        heard = [{"phone": [m, "x"], "clean": [0, want]} for m in marks]
        return {
            "clip": clip,
            "said": f"Call {want} now",
            "type": kind,
            "want": want,
            "heard": heard,
        }

    chosen = pick_tests(
        [
            detail("a", "Danny", 0, 0),
            detail("b", "Alisha", 2, 2),
            detail("c", "Zak", 2, 1),
            detail("c", "Robyn", 2, 2),
            detail("d", "the first of May", 2, 2, kind="date"),
        ]
    )
    assert [(t["clip"], t["want"]) for t in chosen] == [("c", "Zak"), ("b", "Alisha")]
    assert (chosen[0]["before"], chosen[0]["after"]) == ("Call ", " now")


def test_only_the_misheard_words_are_marked():
    marked = changed_words(
        "It's the thirteenth of June, nineteen fifty eight.",
        "It's the thirtieth of June, nineteen fifty eight.",
    )
    assert [word for word, changed in marked if changed] == ["thirtieth"]
