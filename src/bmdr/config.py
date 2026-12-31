"""Read the YAML config file, and work out where the repository and the results live."""
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS = REPO_ROOT / "results" / "rerun"  # new results go here; the original study's results are in results/original/


def load_config(path=None) -> dict:
    path = Path(path) if path else REPO_ROOT / "configs" / "default.yaml"
    with open(path, encoding="utf-8") as f:
        return yaml.safe_load(f)


def add_results_option(parser):
    """--results: the folder that holds stage1/, stage2/ and stage3/."""
    parser.add_argument("--results", type=lambda p: Path(p).resolve(), default=RESULTS, metavar="FOLDER",
                        help="folder that holds stage1/, stage2/ and stage3/ (default: results/rerun)")
