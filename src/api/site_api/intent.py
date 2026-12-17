"""Where the composer learns about the visitor (PDF section 9.1, steps 2 to 4).

The composer asks an ``IntentProvider`` for the visit's intent and does not care where it comes from. Until the
intent engine exists the API uses ``NoIntent``: depth ``none``, so every visitor gets the page's baseline
composition, with no replacements and no promotion of the decision zone. Step 6 of the composer work adds a mock
provider with made-up visitor states, to try personalisation before the real engine.
"""

from __future__ import annotations

from typing import Protocol

from site_api.contract import Intent


class IntentProvider(Protocol):
    def intent_for(self, visit_id: str | None) -> Intent: ...


class NoIntent:
    """Knows nothing about anyone: the neutral page for everyone."""

    def intent_for(self, visit_id: str | None) -> Intent:
        return Intent(personalization_depth="none", overall_confidence=0.0, is_coherent=True, top_dimensions=[])
