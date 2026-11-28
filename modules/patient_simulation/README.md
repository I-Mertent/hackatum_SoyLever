# patient_simulation

Part 2 of SoyLever: takes a patient case from `case_generation` and turns it into the
**actor briefing** for the LLM that plays the patient.

- **Input:** a case from `case_generation` (format not settled yet; Synthea FHIR R4 for now).
- **Output:** a briefing the patient LLM plays from. The chat side plugs into the backend
  through `shared.PatientResponder` (replacing `MockPatient`).

**Rule:** the patient doesn't know their diagnosis or medical terms. They describe how
they feel in everyday language, in keeping with their character. Clinical facts must not
leak into the briefing.

Status: empty, nothing implemented yet.
