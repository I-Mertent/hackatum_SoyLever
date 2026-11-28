"""Fetch the prebuilt Synthea jar (https://github.com/synthetichealth/synthea).

Synthea is not vendored into this repo: the jar is downloaded on demand into
`modules/case_generation/synthea/`, which is git-ignored. Its output goes to the
shared data folder, ``data/synthea/`` (see ``shared.paths``).
"""

import shutil
import sys
import urllib.request
from pathlib import Path

from shared.paths import SYNTHEA_OUTPUT_DIR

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


OUTPUT_DIR = SYNTHEA_OUTPUT_DIR
FHIR_DIR = OUTPUT_DIR / "fhir"
SYMPTOMS_CSV = OUTPUT_DIR / "symptoms" / "csv" / "symptoms.csv"


def generate(patients: int, seed: int) -> None:
    """Run Synthea into a fresh ``data/synthea/`` with the symptom export on.

    The old output is removed first: the symptom CSV is rewritten on every run, while
    old FHIR files would stay and no longer match it.
    """
    import subprocess

    if not JAR_PATH.exists():
        download_jar()
    shutil.rmtree(OUTPUT_DIR, ignore_errors=True)
    subprocess.run(
        [
            "java",
            "-jar",
            str(JAR_PATH),
            "-p",
            str(patients),
            "-s",
            str(seed),
            "--exporter.symptoms.csv.export",
            "true",
            "--exporter.baseDirectory",
            str(OUTPUT_DIR),
        ],
        cwd=SYNTHEA_DIR,
        check=True,
        stdout=subprocess.DEVNULL,
    )


def main() -> None:
    download_jar(force="--force" in sys.argv[1:])
