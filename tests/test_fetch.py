"""Downloads, tried against a small server on this machine. Nothing here uses the internet."""

import sys
import threading
import zipfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from ukcb import fetch

BODY = bytes(range(256)) * 40


@pytest.fixture(params=[True, False], ids=["resumes", "always sends everything"])
def server(request):
    """One kind of server can carry on from the middle. The other ignores the question."""
    asked = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            wanted = self.headers.get("Range")
            asked.append(wanted)
            start = int(wanted[6:-1]) if wanted and request.param else 0
            self.send_response(206 if start else 200)
            self.send_header("Content-Length", str(len(BODY) - start))
            self.end_headers()
            self.wfile.write(BODY[start:])

        def log_message(self, *_):
            pass

    shop = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=shop.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{shop.server_port}/file.zip", asked
    shop.shutdown()
    shop.server_close()


def test_a_broken_download_carries_on_and_comes_out_whole(server, tmp_path):
    url, asked = server
    path = tmp_path / "file.zip"
    path.with_suffix(".part").write_bytes(BODY[:1000])
    fetch.download(url, path)
    assert path.read_bytes() == BODY and asked == ["bytes=1000-"]
    assert not path.with_suffix(".part").exists()


def zipped(path, names):
    with zipfile.ZipFile(path, "w") as z:
        for name in names:
            z.writestr(name, "hello")
    return path


def test_an_archive_cannot_write_outside_its_folder(tmp_path):
    archive = zipped(tmp_path / "bad.zip", ["fine.wav", "../../escaped.wav"])
    with pytest.raises(ValueError, match="unsafe path"):
        fetch.unpack(archive, tmp_path / "out")
    assert list((tmp_path / "out").iterdir()) == []


def test_a_file_that_is_not_the_one_we_used_is_refused(tmp_path, monkeypatch):
    monkeypatch.setattr(fetch, "RECORDINGS", tmp_path)
    (tmp_path / "_archives").mkdir()
    zipped(tmp_path / "_archives" / "midlands_english_female.zip", ["line_index.csv"])
    with pytest.raises(SystemExit, match="not the file our runs used"):
        fetch.fetch("midlands_english_female")
    assert not (tmp_path / "midlands_english_female").exists()


def test_half_a_model_is_never_mistaken_for_a_whole_one(tmp_path, monkeypatch):
    given = []

    def working(repo, **options):
        given.append((repo, options["revision"], options["token"]))

    def failing(repo, **options):
        raise ConnectionError("the line dropped")

    monkeypatch.setattr(fetch, "DATA", tmp_path)
    name = "whisper-large-v3-turbo"
    (tmp_path / "models" / name).mkdir(parents=True)
    finished = tmp_path / "models" / name / "REVISION"
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=failing))
    with pytest.raises(ConnectionError):
        fetch.fetch(name)
    assert not finished.exists()
    monkeypatch.setitem(sys.modules, "huggingface_hub", SimpleNamespace(snapshot_download=working))
    fetch.fetch(name)
    repo, version, _ = fetch.WEIGHTS[name]
    assert finished.read_text() == version and given == [(repo, version, False)]
