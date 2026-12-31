"""Work out the primary endpoints (docs/DECISIONS.md, entry 5) for every finished damaged model. CPU only, under a minute.

Reads stage2/ in the results folder and writes endpoint_floor.csv and endpoints.csv there. It changes no result file of the run.
"""
import argparse
import json
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from bmdr.config import REPO_ROOT, add_results_option, load_config  # noqa: E402
from bmdr.endpoints import endpoints, floor  # noqa: E402
from bmdr.stage2 import extension_runs, model_name, substages  # noqa: E402


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    add_results_option(parser)
    cfg, out = load_config(), parser.parse_args().results / "stage2"
    ref = cfg["seeds"]["inference"][0]
    runs = [("none", 0, 0, ref), *sum(substages(cfg).values(), []), *extension_runs(load_config(REPO_ROOT / "configs" / "block4.yaml"), cfg)]
    known, reference = {model_name(*r) for r in runs}, model_name("none", 0, 0, ref)
    sizes, n_boot = cfg["metrics"]["size_bin_names"], cfg["stage1"]["bootstrap"]
    status = {p.parent.name: json.loads(p.read_text()) for p in sorted(out.glob("*/status.json")) if p.parent.name in known}  # not a renamed old copy
    undamaged = [n for n, s in status.items() if s["damage"] == "none" and s["status"] != "failed"]
    if reference not in undamaged or len(undamaged) < 2:
        raise SystemExit(f"the noise floor needs {reference} and at least one more undamaged run, found {undamaged}")
    if len(undamaged) != 1 + len(cfg["stage2"]["undamaged_extra_seeds"]):
        print(f"WARNING: the noise floor uses only {undamaged}")
    read = lambda name, file: pd.read_csv(out / name / file)
    lesions, slices = ({n: read(n, f) for n in undamaged} for f in ("lesions.csv", "slices.csv"))
    floors = floor(lesions, slices, sizes)
    floors.to_csv(out / "endpoint_floor.csv", index=False)
    tables = []
    for name, s in status.items():
        if s["damage"] == "none":
            continue
        if s["status"] == "failed":
            print(f"{name}: FAILED, not scored")
            continue
        t = endpoints(read(name, "lesions.csv"), read(name, "slices.csv"), lesions[reference], slices[reference],
                      floors, sizes, n_boot)
        tables.append(t.assign(model=name, damage=s["damage"], level=s["level"], status=s["status"],
                               relative_change=json.loads((out / name / "damage_check.json").read_text())["relative_change"]))
    if not tables:
        print("no damaged model is finished yet; only the noise floor was written")
        return
    result = pd.concat(tables, ignore_index=True)
    result.to_csv(out / "endpoints.csv", index=False)
    print((floors.assign(floor=100 * floors["floor"])).round(2).to_string(index=False))
    for c in ("value", "low", "high", "floor"):
        result[c] = (100 * result[c]).round(2)
    print("\nPercentage points, damaged minus undamaged")
    print(result.sort_values(["endpoint", "policy", "size", "damage", "level"], ascending=[True, True, True, True, False])
          [["model", "status", "endpoint", "policy", "size", "what", "value", "low", "high", "floor", "beyond"]].to_string(index=False))


if __name__ == "__main__":
    main()
