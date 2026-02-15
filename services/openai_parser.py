"""
CommitCatcher — Gemini AI Transcript Parser
Parses conversation transcripts into structured standup notes using Google Gemini.
"""

import asyncio
import json
import logging
import re
from functools import partial
from google import genai

logger = logging.getLogger("commitcatcher")


def _safe_json_parse(text: str) -> dict | list:
    """Parse JSON robustly, handling trailing commas and markdown fences."""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
        text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    cleaned = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(cleaned)

SYSTEM_PROMPT = """You are CommitCatcher, an AI that converts conversation transcripts into structured engineering standup notes.

Given a conversation transcript, extract the following and return as JSON:

{
  "yesterday": ["list of completed tasks mentioned"],
  "today": ["list of planned tasks mentioned"],
  "blockers": ["list of blockers or issues raised"],
  "decisions": [
    {"decision": "what was decided", "rationale": "why", "owner": "who decided"}
  ],
  "action_items": [
    {"description": "task description", "owner": "who is responsible"}
  ],
  "summary": "2-3 sentence summary of the conversation",
  "participants": ["list of participant names or speaker labels"]
}

Rules:
- Extract ONLY what is explicitly mentioned
- If a category has no items, use an empty list []
- For decisions, always try to capture rationale
- For action items, always try to identify the owner
- Be concise and specific
- Return VALID JSON only
"""


async def parse_transcript(
    transcript: str,
    title: str = "",
    overview: str = "",
    existing_action_items: list[str] | None = None,
    api_key: str = "",
) -> dict:
    """
    Parse a conversation transcript into structured standup data using Gemini.
    """
    if not api_key:
        logger.warning("No Gemini API key — using fallback parser")
        return _fallback_parse(transcript, title, overview, existing_action_items)

    try:
        # Build the user prompt
        user_message = f"Conversation Title: {title}\n"
        if overview:
            user_message += f"Overview: {overview}\n"
        if existing_action_items:
            user_message += f"Known action items: {', '.join(existing_action_items)}\n"
        user_message += f"\nTranscript:\n{transcript}"

        full_prompt = SYSTEM_PROMPT + "\n\n" + user_message

        loop = asyncio.get_event_loop()
        content = await loop.run_in_executor(
            None, partial(_call_gemini, full_prompt, api_key)
        )

        parsed = _safe_json_parse(content.strip())
        logger.info(f"Gemini parsed: {len(parsed.get('decisions', []))} decisions, "
                     f"{len(parsed.get('action_items', []))} actions")
        return parsed

    except Exception as e:
        logger.error(f"Gemini parsing failed: {e}", exc_info=True)
        return _fallback_parse(transcript, title, overview, existing_action_items)


def _call_gemini(prompt: str, api_key: str) -> str:
    """Synchronous Gemini API call (runs in thread executor)."""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=prompt,
        config={
            "temperature": 0.3,
            "max_output_tokens": 2000,
            "response_mime_type": "application/json",
        },
    )
    return response.text


def _fallback_parse(
    transcript: str,
    title: str = "",
    overview: str = "",
    existing_action_items: list[str] | None = None,
) -> dict:
    """Fallback parser when Gemini is unavailable."""
    logger.info("Using fallback parser")

    action_items = []
    if existing_action_items:
        action_items = [
            {"description": item, "owner": ""} for item in existing_action_items
        ]

    return {
        "yesterday": [],
        "today": [],
        "blockers": [],
        "decisions": [],
        "action_items": action_items,
        "summary": overview or f"Conversation: {title}",
        "participants": [],
    }
