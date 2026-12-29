"""Download the public recordings (SLR83) and the speech models, from their publishers."""

from __future__ import annotations

import hashlib
import shutil
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

from .data import DATA, RECORDINGS

SERVERS = (
    "https://openslr.trmal.net/resources/83",
    "https://openslr.elda.org/resources/83",
)
# Size in MB as listed at openslr.org/83, so nobody starts 7 GB by accident.
ARCHIVES = {
    "irish_english_male": 157,
    "midlands_english_female": 98,
    "midlands_english_male": 159,
    "northern_english_female": 300,
    "northern_english_male": 780,
    "scottish_english_female": 335,
    "scottish_english_male": 592,
    "southern_english_female": 1536,
    "southern_english_male": 1638,
    "welsh_english_female": 568,
    "welsh_english_male": 723,
}
# The publisher lists no checksums. These are from the copies our published runs used.
SHA256 = {
    "midlands_english_female": "aa1083a319e52d658b85c162905ec27cdf2ac6d5645b4caeab05a385a2c8a37f",
}
# Models that need a download: where they live, the exact version our runs used, and size in MB.
WEIGHTS = {
    "whisper-large-v3-turbo": (
        "openai/whisper-large-v3-turbo",
        "41f01f3fe87f28c78e2fbf8b568835947dd65ed9",
        1622,
    ),
}


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def download(url: str, path: Path) -> None:
    """Carries on from where it stopped if a part of the file is already here."""
    part = path.with_suffix(".part")
    done = part.stat().st_size if part.exists() else 0
    request = urllib.request.Request(url, headers={"Range": f"bytes={done}-"} if done else {})
    with urllib.request.urlopen(request, timeout=60) as reply:
        carry_on = done and reply.status == 206
        with part.open("ab" if carry_on else "wb") as f:
            shutil.copyfileobj(reply, f, 1 << 20)
    part.replace(path)


def unpack(archive: Path, folder: Path) -> int:
    """Unpack plain files into one folder. Refuses names that point anywhere else."""
    folder.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as z:
        if bad := z.testzip():
            raise ValueError(f"{archive.name} is damaged at {bad}")
        files = [m for m in z.infolist() if not m.is_dir()]
        for m in files:
            if Path(m.filename).name != m.filename:
                raise ValueError(f"{archive.name} holds an unsafe path: {m.filename}")
        z.extractall(folder)
    return len(files)


def fetch_model(name: str) -> None:
    """The version is written down last, so a download that stopped halfway is never used."""
    repo, version, size = WEIGHTS[name]
    folder = DATA / "models" / name
    if (folder / "REVISION").exists():
        print(f"{name}: already here")
        return
    from huggingface_hub import snapshot_download

    print(f"{name}: downloading {size:,} MB")
    snapshot_download(repo, revision=version, local_dir=folder, token=False)
    (folder / "REVISION").write_text(version)
    print(f"{name}: saved to {folder}")


def fetch(name: str) -> None:
    if name in WEIGHTS:
        return fetch_model(name)
    folder = RECORDINGS / name
    if (folder / "line_index.csv").exists():
        print(f"{name}: already here")
        return
    path = RECORDINGS / "_archives" / f"{name}.zip"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print(f"{name}: downloading {ARCHIVES[name]:,} MB")
        for i, server in enumerate(SERVERS):
            try:
                download(f"{server}/{name}.zip", path)
                break
            except (urllib.error.URLError, TimeoutError) as error:
                print(f"  {server} said: {error}")
                if i == len(SERVERS) - 1:
                    raise SystemExit("No server answered. Try again later.") from error
    if name in SHA256 and sha256(path) != SHA256[name]:
        raise SystemExit(f"{name}: this is not the file our runs used. Delete {path} and retry.")
    print(f"{name}: {unpack(path, folder):,} files, sha256 {sha256(path)}")
