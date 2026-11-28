# case_generation

Part 1 of SoyLever: creates the ground-truth patient cases.

Cases come from [Synthea](https://github.com/synthetichealth/synthea), a synthetic
patient generator. Synthea is **not** checked into this repo. A pinned release jar is
downloaded into `synthea/` (git-ignored).

## Setup

Requires Java 17+.

```sh
uv run synthea-download          # fetches the pinned jar (see SYNTHEA_VERSION in synthea.py)
```

## Generating patients

```sh
cd modules/case_generation/synthea
java -jar synthea-v4.0.0.jar -p 10      # 10 living patients, Massachusetts by default
```

Records are written as FHIR R4 JSON bundles to `synthea/output/fhir/`.

Each patient file is a FHIR `Bundle` holding the patient's whole simulated life history
(conditions, encounters, observations, medications, ...). The
`hospitalInformation*.json` and `practitionerInformation*.json` files are not patients.

## Viewing records

- **[Synthea Patient Viewer](https://synthetichealth.github.io/spt/#/)**: drag a patient
  JSON file in to see conditions, medications, encounters, and other resources as readable lists.
  The data is synthetic, so uploading it is fine.
- **[clinFHIR Bundle Visualizer](https://clinfhir.com/clinfhir/bundleViewer.html)**: shows
  how the resources in a bundle reference each other, as a graph.
