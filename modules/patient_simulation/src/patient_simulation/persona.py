"""Character the patient is played as, independent of the medical case.

The same case can be played by different characters (talkative or terse, anxious or
dismissive, plain or colourful speech, ...).

TODO: define the traits and how a persona is chosen (random, from demographics, ...).
"""

from pydantic import BaseModel


class Persona(BaseModel):
    """Placeholder. Traits to be designed."""
