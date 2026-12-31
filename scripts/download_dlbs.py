"""Download the healthy scans: Dallas Lifespan Brain Study, first visit, T1 only (about 3.2 GB). YOU run this.

  .venv\\Scripts\\python.exe scripts\\download_dlbs.py --check    lists files and sizes, downloads nothing
  .venv\\Scripts\\python.exe scripts\\download_dlbs.py            shows the terms, asks, then downloads

If it stops, run it again: finished files are checked and skipped.
"""
import argparse
import hashlib
import re
import shutil
import sys
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

BUCKET = "https://s3.amazonaws.com/openneuro.org"
DATASET = "ds004856"
OUT = Path(__file__).resolve().parents[1] / "data" / "dlbs"
SCAN = re.compile(rf"^{DATASET}/sub-\d+/ses-wave1/anat/sub-\d+_ses-wave1_acq-MPRAGE_run-\d+_T1w\.nii\.gz$")
INFO = ["README", "CHANGES", "dataset_description.json", "participants.tsv", "participants.json"]
EXPECTED_PEOPLE = 464
TERMS = """
OpenNeuro shows this agreement on its website (https://openneuro.org). By typing "I agree" YOU accept it:

  "I affirm that I have the appropriate institutional permissions to receive de-identified data for secondary
  data analysis, and that neither I nor my collaborators will attempt to reidentify individuals whose data are
  contained in downloads from OpenNeuro. Further, if for any reason the identity of participants contained in
  downloads from OpenNeuro become known to me I will make no effort to recontact such participants and will
  provide immediate notice to OpenNeuro staff."

The dataset itself is CC0 (public domain): https://openneuro.org/datasets/ds004856
"""


def list_files(prefix):
    token = None
    while True:
        query = {"list-type": 2, "max-keys": 1000, "prefix": prefix, **({"continuation-token": token} if token else {})}
        with urllib.request.urlopen(f"{BUCKET}?{urllib.parse.urlencode(query)}", timeout=60) as r:
            page = r.read().decode()
        for item in re.findall(r"<Contents>(.*?)</Contents>", page, re.S):
            key, size, etag = (re.search(rf"<{t}>(.*?)</{t}>", item)[1] for t in ("Key", "Size", "ETag"))
            yield key, int(size), etag.replace("&quot;", "").strip('"')
        more = re.search(r"<NextContinuationToken>(.*?)<", page)
        if not more:
            return
        token = more[1]


def find_files():
    with ThreadPoolExecutor(10) as pool:
        found = [f for part in pool.map(lambda d: list(list_files(f"{DATASET}/sub-{d}")), range(10)) for f in part]
    scans = [f for f in found if SCAN.match(f[0])]
    info = [f for name in INFO for f in list_files(f"{DATASET}/{name}") if f[0] == f"{DATASET}/{name}"]
    return info, scans


def is_good(path, size, etag):
    """Right size, and right checksum when the server gives a plain MD5 (no '-' in it)."""
    if not path.exists() or path.stat().st_size != size:
        return False
    return "-" in etag or hashlib.md5(path.read_bytes()).hexdigest() == etag


def fetch(key, size, etag):
    target = OUT / key.removeprefix(f"{DATASET}/")
    if is_good(target, size, etag):
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    for attempt in range(3):
        try:
            with urllib.request.urlopen(f"{BUCKET}/{urllib.parse.quote(key)}", timeout=120) as r, open(part, "wb") as f:
                shutil.copyfileobj(r, f)
            if is_good(part, size, etag):
                part.replace(target)
                return
            error = "size or checksum did not match"
        except OSError as e:
            error = e
    raise RuntimeError(f"{key}: {error}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true", help="list files and sizes only")
    args = ap.parse_args()
    info, scans = find_files()
    people = {k.split("/")[1] for k, _, _ in scans}
    total = sum(s for _, s, _ in info + scans)
    print(f"{len(scans)} scans of {len(people)} people plus {len(info)} information files: {total / 1e9:.2f} GB -> {OUT}")
    if not scans or not any(k.endswith("/participants.tsv") for k, _, _ in info):
        sys.exit("No scans or no participants.tsv found online, so nothing was downloaded.")
    if len(people) != EXPECTED_PEOPLE or len(info) != len(INFO):
        print(f"WARNING: the online dataset has changed. The original study used {EXPECTED_PEOPLE} people and {len(INFO)} information files.")
    if args.check:
        return
    if shutil.disk_usage(OUT.parents[1]).free < 2 * total:
        sys.exit("Not enough free disk space.")
    print(TERMS)
    if input('Type "I agree" to accept and start: ').strip().lower() != "i agree":
        sys.exit("Not accepted. Nothing was downloaded.")
    failed = []
    with ThreadPoolExecutor(4) as pool:
        jobs = [pool.submit(fetch, *f) for f in info + scans]
        for n, job in enumerate(as_completed(jobs), 1):
            if job.exception():
                failed.append(str(job.exception()))
            if n % 25 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} files", flush=True)
    if failed:
        print("\n".join(failed[:10]))
        sys.exit(f"{len(failed)} files failed. Run the script again to retry them.")
    print("All files downloaded and checked. The data is in place.")


if __name__ == "__main__":
    main()
