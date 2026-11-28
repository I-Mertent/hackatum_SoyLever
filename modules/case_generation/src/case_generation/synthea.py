"""Fetch the prebuilt Synthea jar (https://github.com/synthetichealth/synthea).

Synthea is not vendored into this repo: the jar is downloaded on demand into
`modules/case_generation/synthea/`, which is git-ignored.
"""

import shutil
import sys
import urllib.request
from pathlib import Path

SYNTHEA_VERSION = "v4.0.0"
JAR_URL = (
    "https://github.com/synthetichealth/synthea/releases/download/"
    f"{SYNTHEA_VERSION}/synthea-with-dependencies.jar"
)

# modules/case_generation/synthea/
SYNTHEA_DIR = Path(__file__).resolve().parents[2] / "synthea"
JAR_PATH = SYNTHEA_DIR / f"synthea-{SYNTHEA_VERSION}.jar"


def download_jar(force: bool = False) -> Path:
    """Download the pinned Synthea jar if it is not already present."""
    if JAR_PATH.exists() and not force:
        print(f"Synthea {SYNTHEA_VERSION} already present: {JAR_PATH}")
        return JAR_PATH

    SYNTHEA_DIR.mkdir(parents=True, exist_ok=True)
    tmp_path = JAR_PATH.with_suffix(".part")
    print(f"Downloading Synthea {SYNTHEA_VERSION} ...")
    with urllib.request.urlopen(JAR_URL) as response, tmp_path.open("wb") as out:
        shutil.copyfileobj(response, out)
    tmp_path.replace(JAR_PATH)
    print(f"Saved to {JAR_PATH}")
    return JAR_PATH


def main() -> None:
    download_jar(force="--force" in sys.argv[1:])
