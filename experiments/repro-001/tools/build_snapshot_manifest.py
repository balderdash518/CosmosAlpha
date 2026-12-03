"""Write SNAPSHOT.json for an extracted CosmosAlpha data snapshot.

Usage: python -I build_snapshot_manifest.py <snapshot_dir> <download_dir>
"""
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def md5_file(path: Path) -> str:
    h = hashlib.md5()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> None:
    snap = Path(sys.argv[1]).resolve()
    dl = Path(sys.argv[2]).resolve()
    zip_path = dl / "data.zip"
    record = json.loads((dl / "record.json").read_text(encoding="utf-8"))

    lines = []
    providers = {}
    for provider in sorted(p for p in snap.iterdir() if p.is_dir()):
        files = sorted(f for f in provider.rglob("*") if f.is_file())
        ph = hashlib.sha256()
        total = 0
        for f in files:
            rel = f.relative_to(snap).as_posix()
            digest = sha256_file(f)
            size = f.stat().st_size
            total += size
            line = f"{digest}  {size}  {rel}"
            lines.append(line)
            ph.update((line + "\n").encode())
        cal = (provider / "calendars" / "day.txt").read_text(encoding="utf-8").split()
        providers[provider.name] = {
            "tree_sha256": ph.hexdigest(),
            "file_count": len(files),
            "bytes": total,
            "calendar_first": cal[0],
            "calendar_last": cal[-1],
            "calendar_days": len(cal),
            "instrument_dirs": len(list((provider / "features").iterdir())),
        }

    listing = "\n".join(lines) + "\n"
    (snap / "FILES.sha256").write_text(listing, encoding="utf-8")
    zip_md5 = md5_file(zip_path)
    expected_md5 = next(
        f["checksum"].split(":", 1)[1] for f in record["files"] if f["key"] == "data.zip"
    )
    manifest = {
        "snapshot_id": snap.name,
        "snapshot_sha256": hashlib.sha256(listing.encode()).hexdigest(),
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": {
            "title": record["metadata"].get("title"),
            "doi": record.get("doi"),
            "record_url": "https://zenodo.org/records/23857833",
            "download_url": "https://zenodo.org/records/23857833/files/data.zip?download=1",
            "publication_date": record["metadata"].get("publication_date"),
            "license": (record["metadata"].get("license") or {}).get("id"),
            "referenced_by": "CosmosAlpha README / arXiv:2611.04555",
        },
        "archive": {
            "file": "data.zip",
            "bytes": zip_path.stat().st_size,
            "md5": zip_md5,
            "md5_matches_zenodo": zip_md5 == expected_md5,
            "sha256": sha256_file(zip_path),
        },
        "providers": providers,
        "verify": "Recompute FILES.sha256 and compare; snapshot_sha256 = sha256(FILES.sha256 bytes).",
    }
    (snap / "SNAPSHOT.json").write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(json.dumps({k: manifest[k] for k in ("snapshot_id", "snapshot_sha256", "archive", "providers")}, indent=2))


if __name__ == "__main__":
    main()
