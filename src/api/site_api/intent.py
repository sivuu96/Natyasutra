"""Where the composer learns about the visitor (PDF section 9.1, steps 2 to 4).

The composer asks an ``IntentProvider`` for the visit and does not care where the answer comes from:

- ``NoIntent`` (the default, until the intent engine exists): depth ``none``, so every visitor gets the page's
  baseline composition.
- ``MockIntent`` (``SITE_API_INTENT=mock``, for a test site and the demo): six made-up visitor states, chosen by
  ``visit_id``, to try personalisation before the real engine. It never runs unless it is turned on.

A ``Visit`` is the intent of this visit (PDF 4.2) and the visitor's learning state, which is a profile fact, not an
intent one (PDF 4.1 and 4.4). The composer reads ``Visit.depth`` and ``Visit.confidence``: with signals that
contradict each other (``is_coherent`` false) both fall back to nothing known, as the PDF says the composer
"stays conservative". The response still reports the intent as given.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Protocol

from site_api.contract import Dimension, Intent

DEPTHS = ("none", "hints", "partial", "full")


def depth_for(confidence: float) -> str:
    """PDF 4.3: none below 0.20, hints to 0.40, partial to 0.65, full from 0.65."""
    if confidence >= 0.65:
        return "full"
    if confidence >= 0.40:
        return "partial"
    if confidence >= 0.20:
        return "hints"
    return "none"


@dataclass(frozen=True)
class Visit:
    intent: Intent
    learning_state: int | None = None      # 1 Curious Visitor … 6 Community Member (dim_learning_state.state_no)

    @property
    def depth(self) -> str:
        return self.intent.personalization_depth if self.intent.is_coherent else "none"

    @property
    def confidence(self) -> float:
        return float(self.intent.overall_confidence) if self.intent.is_coherent else 0.0

    @property
    def personalised(self) -> bool:
        return self.depth != "none"

    def top(self, dimension: str) -> str | None:
        """The most likely value of a dimension (PDF 9.1 step 4), or None."""
        found = [d for d in self.intent.top_dimensions if d.dimension == dimension]
        return max(found, key=lambda d: d.probability).value if found else None


NEUTRAL = Visit(Intent(personalization_depth="none", overall_confidence=0.0, is_coherent=True, top_dimensions=[]))


class IntentProvider(Protocol):
    def visit_for(self, visit_id: str | None) -> Visit: ...


class NoIntent:
    """Knows nothing about anyone: the neutral page for everyone."""

    def visit_for(self, visit_id: str | None) -> Visit:
        return NEUTRAL


# ---------------------------------------------------------------------------------------------------------------
# The mock: six visitor states
# ---------------------------------------------------------------------------------------------------------------

@dataclass(frozen=True)
class VisitorState:
    code: str
    label: str
    description: str
    confidence: float
    learning_state: int | None = None
    dimensions: tuple[tuple[str, str, float], ...] = ()
    coherent: bool = True
    visit: Visit = field(init=False, compare=False)

    def __post_init__(self):
        intent = Intent(personalization_depth=depth_for(self.confidence), overall_confidence=self.confidence,
                        is_coherent=self.coherent,
                        top_dimensions=[Dimension(dimension=d, value=v, probability=p) for d, v, p in self.dimensions])
        object.__setattr__(self, "visit", Visit(intent, self.learning_state))


# One for each depth band, two at full (sticky and floating buttons), and one with mixed signals. The referral
# sources and confidences follow the PDF's table "Intent initialization at visit start" (4.3), a few clicks on.
STATES: dict[str, VisitorState] = {s.code: s for s in (
    VisitorState("new_visitor", "A new visitor",
                 "Came straight to the site with no profile. Nothing is known: the baseline page.", 0.05),
    VisitorState("curious_explorer", "Curious, from an Instagram ad",
                 "Clicked a Mohiniyattam ad. Hints only: soft buttons, one 'you might like' change.", 0.35, 1,
                 (("experience", "explore-dance", 0.70), ("dance_form", "mohiniyattam", 0.60))),
    VisitorState("beginner", "A beginner, from the beginners' email",
                 "Opened the 'Beginners welcome' email. Partial: one or two blocks change.", 0.50, 3,
                 (("experience", "start-learning", 0.65), ("purchase_readiness", "browsing", 0.55))),
    VisitorState("ready_to_enrol", "Ready to enrol",
                 "Searched for Mohiniyattam classes and compared prices. Full: the decision moves up, sticky button.",
                 0.75, 3,
                 (("experience", "find-classes", 0.80), ("dance_form", "mohiniyattam", 0.85),
                  ("purchase_readiness", "high", 0.70), ("conversion_trigger", "free_trial", 0.60))),
    VisitorState("returning_student", "A returning student",
                 "An active learner coming back. Full and very sure: the boldest button.", 0.90, 4,
                 (("experience", "continue-learning", 0.85), ("content_focus", "programme", 0.70))),
    VisitorState("mixed_signals", "Mixed signals",
                 "Clicks that contradict each other. The composer stays conservative: the baseline page.", 0.70, 2,
                 (("experience", "explore-dance", 0.45), ("experience", "attend-events", 0.44)), coherent=False),
)}


class MockIntent:
    """The visit_id names one of STATES; anything else is a new visitor."""

    def visit_for(self, visit_id: str | None) -> Visit:
        state = STATES.get(visit_id or "")
        return state.visit if state else STATES["new_visitor"].visit
