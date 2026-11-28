"""Where the pipeline's generated data lives: ``<repo>/data/`` (git-ignored).

Each stage reads the previous stage's output from here:

    data/synthea/    raw Synthea output (fhir/, symptoms/csv/)   <- case_generation
    data/cases/      ground-truth cases, one JSON per case       <- case_generation
    data/briefings/  actor briefings, one JSON per case          <- patient_simulation
"""

from pathlib import Path

# modules/shared/src/shared/paths.py -> repo root
REPO_ROOT = Path(__file__).resolve().parents[4]
DATA_DIR = REPO_ROOT / "data"
SYNTHEA_OUTPUT_DIR = DATA_DIR / "synthea"
CASES_DIR = DATA_DIR / "cases"
BRIEFINGS_DIR = DATA_DIR / "briefings"
