"""Download historical engineering arrays from data-only release assets."""
from pathlib import Path
import hashlib
import json
import urllib.request
import zipfile
import argparse

CICA = Path(__file__).resolve().parent
REPO = CICA.parent


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    manifest = json.loads((CICA / "data/archive_manifest.json").read_text(encoding="utf8"))
    cache = CICA / "outputs/downloads"
    missing = 0
    for asset in manifest["assets"]:
        expected = {f["path"]: f for f in asset["files"]}
        needed = [name for name, record in expected.items()
                  if not (REPO / name).is_file() or digest(REPO / name) != record["sha256"]]
        if not needed:
            print(asset["name"], "already verified")
            continue
        missing += len(needed)
        if args.check_only:
            print(asset["name"], "missing or changed:", len(needed))
            continue
        cache.mkdir(parents=True, exist_ok=True)
        archive = cache / asset["name"]
        if not archive.is_file() or digest(archive) != asset["sha256"]:
            url = (f"https://github.com/{manifest['repository']}/releases/download/"
                   f"{manifest['release_tag']}/{asset['name']}")
            request = urllib.request.Request(url, headers={"User-Agent": "NC-REB-reproducibility"})
            with urllib.request.urlopen(request, timeout=120) as response, archive.open("wb") as stream:
                while chunk := response.read(1024 * 1024):
                    stream.write(chunk)
        if digest(archive) != asset["sha256"]:
            raise ValueError(f"Download checksum mismatch: {archive}")
        with zipfile.ZipFile(archive) as bundle:
            if set(bundle.namelist()) != set(expected):
                raise ValueError(f"Unexpected archive members: {archive}")
            for name in needed:
                target = (REPO / name).resolve()
                if REPO.resolve() not in target.parents or target.suffix not in (".npy", ".npz"):
                    raise ValueError(f"Unapproved output path: {name}")
                if target.exists():
                    raise FileExistsError(f"Preserve modified local data before restoring: {target}")
                content = bundle.read(name)
                if hashlib.sha256(content).hexdigest() != expected[name]["sha256"]:
                    raise ValueError(f"Member checksum mismatch: {name}")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(content)
        print(asset["name"], "restored", len(needed), "verified arrays")
    if args.check_only and missing:
        raise SystemExit(f"{missing} arrays need downloading.")


if __name__ == "__main__":
    main()
