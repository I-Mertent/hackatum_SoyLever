"""The actor briefing: everything the patient-playing LLM is allowed to know.

Think of it as the sheet a standardised-patient actor receives. It is written from the
patient's point of view, in everyday language. It must not contain the diagnosis or
medical terms the patient would not know.

TODO: define the fields (symptoms in lay terms, onset/timeline, what the patient
reveals freely vs. only when asked, worries, life context, ...).
"""

from pydantic import BaseModel


class ActorBriefing(BaseModel):
    """Placeholder. Fields to be designed."""
