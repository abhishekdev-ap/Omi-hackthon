"""
ConvoCommit — Pydantic Models
Defines the data structures for Omi webhook payloads and parsed standup entries.
"""

from pydantic import BaseModel, Field
from typing import Optional
from datetime import datetime


# ── Omi Webhook Payload Models ──────────────────────────────────────

class TranscriptSegment(BaseModel):
    """A single segment of the conversation transcript."""
    text: str
    speaker: str = "SPEAKER_00"
    speaker_id: Optional[int] = Field(None, alias="speakerId")
    is_user: bool = False
    start: float = 0.0
    end: float = 0.0


class ActionItem(BaseModel):
    """An action item extracted by Omi."""
    description: str
    completed: bool = False


class StructuredMemory(BaseModel):
    """Omi's structured analysis of the conversation."""
    title: str = "Untitled Conversation"
    overview: str = ""
    emoji: str = "💬"
    category: str = "general"
    action_items: list[ActionItem] = []
    events: list = []


class OmiMemory(BaseModel):
    """Complete Omi Memory object received via webhook."""
    id: str = ""
    created_at: Optional[str] = None
    started_at: Optional[str] = None
    finished_at: Optional[str] = None
    transcript_segments: list[TranscriptSegment] = []
    structured: StructuredMemory = StructuredMemory()
    apps_response: list = []
    discarded: bool = False

    def get_full_transcript(self) -> str:
        """Combine all transcript segments into a single text."""
        return "\n".join(
            f"{seg.speaker}: {seg.text}" for seg in self.transcript_segments
        )


# ── ConvoCommit Output Models ───────────────────────────────────────

class Decision(BaseModel):
    """A key decision captured from the conversation."""
    decision: str
    rationale: str = ""
    owner: str = ""


class StandupItem(BaseModel):
    """A single standup line item."""
    description: str
    owner: str = ""


class StandupEntry(BaseModel):
    """Parsed standup entry — the core output of ConvoCommit."""
    id: str = ""
    timestamp: str = ""
    title: str = ""
    emoji: str = "📋"
    category: str = "general"

    # Standup sections
    yesterday: list[StandupItem] = []
    today: list[StandupItem] = []
    blockers: list[StandupItem] = []
    decisions: list[Decision] = []
    action_items: list[StandupItem] = []

    # Metadata
    summary: str = ""
    participants: list[str] = []
    notion_url: Optional[str] = None
    github_url: Optional[str] = None
    raw_transcript: str = ""
