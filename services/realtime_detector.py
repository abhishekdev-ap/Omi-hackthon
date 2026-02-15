"""
CommitCatcher — Real-Time Detector Service (Gemini)
Analyzes transcript segments in real-time to detect promises, decisions,
and task assignments as they happen using Google Gemini.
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
    # Strip markdown code fences if present
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```\w*\n?", "", text)
        text = re.sub(r"\n?```$", "", text)
        text = text.strip()

    # Try direct parse first
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Remove trailing commas before } or ]
    cleaned = re.sub(r",\s*([}\]])", r"\1", text)
    return json.loads(cleaned)

USER_GOALS = [
    {"name": "Fitness & Sports", "icon": "🏃", "keywords": "running, gym, workout, exercise, sports, jogging, cricket, football, swimming, cycling, yoga, marathon, steps, training"},
    {"name": "Healthy Eating", "icon": "🥗", "keywords": "food, eating, diet, nutrition, calories, meal, breakfast, lunch, dinner, snack, panipuri, biryani, pizza, cooking, recipe, protein, healthy"},
    {"name": "Work & Career", "icon": "💼", "keywords": "project, deadline, meeting, code, deploy, presentation, client, sprint, release, standup, review, interview, promotion, salary"},
    {"name": "Learning & Growth", "icon": "📚", "keywords": "learn, study, course, book, reading, tutorial, skill, practice, certification, exam, lecture, class, workshop"},
    {"name": "Social & Family", "icon": "👥", "keywords": "friends, family, party, hangout, call, visit, birthday, wedding, trip, travel, vacation, outing, reunion"},
    {"name": "Health & Wellness", "icon": "🧘", "keywords": "sleep, meditate, doctor, medicine, rest, mental health, stress, water, hydration, routine, habit, walk"},
]

GOALS_TEXT = "\n".join(
    f"  - {g['icon']} **{g['name']}**: {g['keywords']}"
    for g in USER_GOALS
)

DETECT_PROMPT = f"""You are CommitCatcher, a real-time conversation analyzer with goal tracking.

## PART 1: Detect commitments
Detect ANY of these in the transcript:
1. 🔔 **PROMISE**: Someone commits to doing something ("I'll send...", "I will finish...", "Let me handle...")
2. ⚖️ **DECISION**: A decision is made ("We've decided to...", "Let's go with...", "We agreed...")
3. 📋 **TASK**: A task is assigned ("John will...", "Can you take care of...", "Your job is to...")
4. 🚧 **BLOCKER**: A problem or blocker is raised ("I'm stuck on...", "The issue is...", "We can't proceed until...")

## PART 2: Match to user goals
The user has set these life goals:
{GOALS_TEXT}

For EVERY transcript segment, determine if it relates to any goal — even if there's no commitment.

## Response format
Return JSON:
{{
  "detections": [
    {{
      "type": "promise" | "decision" | "task" | "blocker",
      "text": "concise description",
      "speaker": "who said it",
      "confidence": 0.0-1.0,
      "goal_category": "matching goal name or null",
      "goal_insight": "brief motivational or informational insight related to the goal"
    }}
  ],
  "goal_matches": [
    {{
      "category": "goal name",
      "icon": "goal icon emoji",
      "insight": "a short, helpful insight about what was said in context of the goal",
      "speaker": "who said it"
    }}
  ]
}}

Rules:
- Only include commitment detections with confidence >= 0.6
- ALWAYS include goal_matches if speech relates to ANY goal, even without commitments
- goal_insight should be brief, helpful, and motivating (e.g., "Running boosts productivity by 20%!")
- Be precise and concise
"""


async def detect_realtime(
    segments: list[dict],
    api_key: str = "",
) -> dict:
    """
    Analyze transcript segments for promises, decisions, tasks, blockers,
    AND match speech to user goals.
    Returns {"detections": [...], "goal_matches": [...]}
    """
    if not segments:
        return {"detections": [], "goal_matches": []}

    transcript_text = "\n".join(
        f"{seg.get('speaker', 'Unknown')}: {seg.get('text', '')}"
        for seg in segments
    )

    if not transcript_text.strip():
        return {"detections": [], "goal_matches": []}

    # Try Gemini detection
    if api_key:
        try:
            return await _gemini_detect(transcript_text, api_key)
        except Exception as e:
            logger.error(f"Gemini detection failed: {e}", exc_info=True)

    # Fallback: keyword-based detection
    kw_detections, kw_goals = _keyword_detect(segments)
    return {"detections": kw_detections, "goal_matches": kw_goals}


def _call_gemini(transcript_text: str, api_key: str) -> str:
    """Synchronous Gemini API call (runs in thread executor)."""
    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model="gemini-1.5-flash",
        contents=DETECT_PROMPT + "\n\nTranscript:\n" + transcript_text,
        config={
            "temperature": 0.2,
            "max_output_tokens": 2000,
            "response_mime_type": "application/json",
        },
    )
    return response.text


async def _gemini_detect(transcript_text: str, api_key: str) -> dict:
    """Use Gemini for intelligent detection + goal matching (async wrapper)."""
    loop = asyncio.get_event_loop()
    content = await loop.run_in_executor(
        None, partial(_call_gemini, transcript_text, api_key)
    )

    content = content.strip()
    logger.info(f"Gemini raw response: {content[:300]}")
    parsed = _safe_json_parse(content)

    detections = []
    goal_matches = []

    if isinstance(parsed, list):
        detections = parsed
    elif isinstance(parsed, dict):
        detections = parsed.get("detections", parsed.get("items", []))
        goal_matches = parsed.get("goal_matches", [])

    return {"detections": detections, "goal_matches": goal_matches}


def _keyword_detect(segments: list[dict]) -> tuple[list[dict], list[dict]]:
    """Fallback keyword-based detection when Gemini is unavailable."""
    detections = []
    goal_matches = []

    promise_keywords = [
        "i will", "i'll", "i am going to", "i'm going to",
        "let me", "i can", "i promise", "i shall", "i plan to",
        "will send", "will do", "will finish", "will complete",
    ]
    decision_keywords = [
        "we decided", "we've decided", "let's go with", "we agreed",
        "the decision is", "we're going with", "we'll use",
        "decided to", "agreement is", "consensus is",
    ]
    task_keywords = [
        "you should", "can you", "please do", "your task",
        "take care of", "handle the", "responsible for",
        "assigned to", "needs to", "will handle",
    ]
    blocker_keywords = [
        "blocked", "stuck", "can't proceed", "blocker",
        "the issue is", "problem is", "waiting on",
        "dependency", "blocked by", "preventing",
    ]

    # Demo-specific goal keywords for fallback
    goal_rules = [
        ({"run", "running", "gym", "workout", "sports"}, "Fitness & Sports", "🏃", "Consistent exercise improves focus and energy levels!"),
        ({"panipuri", "food", "eat", "eating", "lunch", "dinner"}, "Healthy Eating", "🥗", "Tracking your meals is the first step to better health."),
        ({"meeting", "project", "work", "deadline", "deploy"}, "Work & Career", "💼", "Stay on top of your deliverables to boost your career."),
        ({"study", "exam", "learn", "course", "book"}, "Learning & Growth", "📚", "Learning new things keeps your mind sharp!"),
        ({"trip", "family", "friends", "party"}, "Social & Family", "👥", "Work-life balance is key to long-term success."),
        ({"sleep", "tired", "rest", "doctor"}, "Health & Wellness", "🧘", "Prioritize your well-being to avoid burnout."),
    ]

    for seg in segments:
        text_lower = seg.get("text", "").lower()
        speaker = seg.get("speaker", "Unknown")

        # Check for commitments
        for kw in promise_keywords:
            if kw in text_lower:
                detections.append({
                    "type": "promise", "text": seg["text"], "speaker": speaker, "confidence": 0.7,
                })
                break
        for kw in decision_keywords:
            if kw in text_lower:
                detections.append({
                    "type": "decision", "text": seg["text"], "speaker": speaker, "confidence": 0.7,
                })
                break
        for kw in task_keywords:
            if kw in text_lower:
                detections.append({
                    "type": "task", "text": seg["text"], "speaker": speaker, "confidence": 0.7,
                })
                break
        for kw in blocker_keywords:
            if kw in text_lower:
                detections.append({
                    "type": "blocker", "text": seg["text"], "speaker": speaker, "confidence": 0.7,
                })
                break

        # Check for goal matches (fallback mode)
        for keywords, category, icon, insight in goal_rules:
            if any(k in text_lower for k in keywords):
                goal_matches.append({
                    "category": category,
                    "icon": icon,
                    "insight": insight,
                    "speaker": speaker
                })
                break

    return detections, goal_matches
