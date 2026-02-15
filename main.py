"""
CommitCatcher — Main FastAPI Application
Real-time promise & decision detector for Omi AI.
Receives both Memory Triggers and Real-Time Transcripts,
detects commitments live, and pushes to Notion/GitHub/Dashboard.
"""

import asyncio
import json
import logging
import os
import uuid
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from models import OmiMemory, StandupEntry
from services.openai_parser import parse_transcript
from services.notion_service import create_standup_page
from services.github_service import create_decision_issue
from services.realtime_detector import detect_realtime

# ── Setup ───────────────────────────────────────────────────────────

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("commitcatcher")

# Data directories
DATA_DIR = Path(__file__).parent / "data"
DATA_DIR.mkdir(exist_ok=True)

# In-memory store for real-time detections + SSE subscribers
live_detections: list[dict] = []
sse_subscribers: list[asyncio.Queue] = []

# Session tracking: session_id -> {detections, last_activity, transcript, finalized}
active_sessions: dict[str, dict] = {}
SESSION_IDLE_TIMEOUT = 120  # seconds of inactivity before auto-save

# ── FastAPI App ─────────────────────────────────────────────────────

app = FastAPI(
    title="CommitCatcher",
    description="Real-Time Promise & Decision Detector for Omi AI",
    version="2.0.0",
)

# Mount static files
STATIC_DIR = Path(__file__).parent / "static"
if STATIC_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


# ── Helper: Push to all SSE subscribers ─────────────────────────────

async def broadcast_detection(detection: dict):
    """Push a detection event to all connected SSE clients."""
    dead_queues = []
    for queue in sse_subscribers:
        try:
            await queue.put(detection)
        except Exception:
            dead_queues.append(queue)
    for q in dead_queues:
        sse_subscribers.remove(q)


# ── Routes ──────────────────────────────────────────────────────────

@app.get("/")
async def dashboard():
    """Serve the web dashboard."""
    return FileResponse(str(STATIC_DIR / "index.html"))


@app.post("/webhook/realtime")
async def handle_realtime(
    request: Request,
    uid: str = "anonymous",
    session_id: str = "",
):
    """
    Receives Omi Real-Time Transcript webhook.
    Detects promises, decisions, tasks, blockers instantly.
    """
    try:
        body = await request.json()
        logger.info(f"🔴 Raw payload from uid={uid}: {json.dumps(body)[:500]}")

        # Handle both list and dict formats from Omi
        if isinstance(body, list):
            segments = body
        elif isinstance(body, dict):
            # Omi may wrap segments in a dict
            segments = body.get("segments", body.get("transcript_segments", []))
            # Extract session_id from body if not in query string
            if not session_id:
                session_id = body.get("session_id", "")
            if not segments and "text" in body:
                # Single segment as dict
                segments = [body]
        else:
            segments = []

        logger.info(
            f"🔴 Real-time: {len(segments)} segments from uid={uid}, "
            f"session={session_id}"
        )

        if not segments:
            return {"message": ""}

        # Detect commitments + match goals in real-time
        result = await detect_realtime(
            segments=segments,
            api_key=os.getenv("GEMINI_API_KEY", ""),
        )

        detections = result.get("detections", [])
        goal_matches = result.get("goal_matches", [])

        # Track session
        sid = session_id or "live"
        if sid not in active_sessions:
            active_sessions[sid] = {
                "detections": [],
                "last_activity": datetime.now(),
                "transcript_parts": [],
                "goal_matches": [],
                "finalized": False,
            }
        session = active_sessions[sid]
        session["last_activity"] = datetime.now()

        # Store transcript text for session
        for seg in segments:
            text = seg.get("text", "") if isinstance(seg, dict) else str(seg)
            speaker = seg.get("speaker", "") if isinstance(seg, dict) else ""
            if text.strip():
                session["transcript_parts"].append(
                    f"{speaker}: {text}" if speaker else text
                )

        # Broadcast goal matches
        if goal_matches:
            logger.info(f"🎯 Goal matches: {len(goal_matches)}")
            for gm in goal_matches:
                gm["id"] = str(uuid.uuid4())[:8]
                gm["timestamp"] = datetime.now().isoformat()
                gm["session_id"] = sid
                gm["_type"] = "goal_match"
                session["goal_matches"].append(gm)
                await broadcast_detection(gm)

        if detections:
            logger.info(f"🎯 Detected {len(detections)} items in real-time!")
            for det in detections:
                det["id"] = str(uuid.uuid4())[:8]
                det["timestamp"] = datetime.now().isoformat()
                det["session_id"] = sid
                live_detections.append(det)
                session["detections"].append(det)

                # Broadcast to dashboard via SSE
                await broadcast_detection(det)

            # Save detections
            _save_detections(sid)

        # Build notification message for Omi app
        notif_parts = []
        type_icons = {
            "promise": "🔔", "decision": "⚖️",
            "task": "📋", "blocker": "🚧",
        }
        for det in detections:
            icon = type_icons.get(det.get("type", ""), "📌")
            text = det.get("text", "")[:80]
            conf = det.get("confidence", 0)
            notif_parts.append(f"{icon} {text} ({int(conf*100)}%)")

        for gm in goal_matches:
            gi = gm.get("icon", "🎯")
            cat = gm.get("category", "")
            insight = gm.get("insight", "")[:60]
            notif_parts.append(f"{gi} {cat}: {insight}")

        if notif_parts:
            notif_msg = "CommitCatcher: " + " | ".join(notif_parts)
            logger.info(f"📲 Sending notification to Omi: {notif_msg}")
            return {"message": notif_msg}

        return {"message": ""}

    except Exception as e:
        logger.error(f"Real-time processing failed: {e}", exc_info=True)
        return {"message": ""}


@app.post("/webhook")
async def handle_webhook(request: Request, uid: str = "anonymous"):
    """
    Receives Omi Memory Trigger webhook.
    Parses completed conversation into structured standup.
    """
    try:
        body = await request.json()
        logger.info(f"📦 Memory webhook from uid={uid}")

        memory = OmiMemory(**body)

        if memory.discarded:
            return {"status": "skipped", "reason": "discarded"}

        transcript = memory.get_full_transcript()
        if not transcript.strip():
            return {"status": "skipped", "reason": "empty_transcript"}

        # Parse with OpenAI
        parsed = await parse_transcript(
            transcript=transcript,
            title=memory.structured.title,
            overview=memory.structured.overview,
            existing_action_items=[
                ai.description for ai in memory.structured.action_items
            ],
            api_key=os.getenv("GEMINI_API_KEY", ""),
        )

        # Build standup entry
        entry_id = str(uuid.uuid4())[:8]
        entry = StandupEntry(
            id=entry_id,
            timestamp=datetime.now().isoformat(),
            title=memory.structured.title,
            emoji=memory.structured.emoji,
            category=memory.structured.category,
            summary=parsed.get("summary", memory.structured.overview),
            participants=parsed.get("participants", []),
            yesterday=parsed.get("yesterday", []),
            today=parsed.get("today", []),
            blockers=parsed.get("blockers", []),
            decisions=parsed.get("decisions", []),
            action_items=parsed.get("action_items", []),
            raw_transcript=transcript,
        )

        entry_dict = entry.model_dump()

        # Push to Notion
        notion_url = await create_standup_page(
            entry=entry_dict,
            api_key=os.getenv("NOTION_API_KEY", ""),
            database_id=os.getenv("NOTION_DATABASE_ID", ""),
        )
        if notion_url:
            entry_dict["notion_url"] = notion_url

        # Push to GitHub
        github_url = await create_decision_issue(
            entry=entry_dict,
            token=os.getenv("GITHUB_TOKEN", ""),
            repo=os.getenv("GITHUB_REPO", ""),
        )
        if github_url:
            entry_dict["github_url"] = github_url

        # Save
        save_entry(entry_dict)

        logger.info(f"✅ Entry {entry_id}: {memory.structured.title}")

        return {
            "status": "ok",
            "entry_id": entry_id,
            "title": memory.structured.title,
        }

    except Exception as e:
        logger.error(f"Webhook failed: {e}", exc_info=True)
        return JSONResponse(
            status_code=200,
            content={"status": "error", "message": str(e)},
        )


@app.get("/events")
async def sse_events():
    """Server-Sent Events endpoint for live dashboard updates."""
    queue: asyncio.Queue = asyncio.Queue()
    sse_subscribers.append(queue)
    logger.info(f"SSE client connected ({len(sse_subscribers)} total)")

    async def event_generator():
        try:
            while True:
                try:
                    detection = await asyncio.wait_for(queue.get(), timeout=25)
                    data = json.dumps(detection)
                    yield f"data: {data}\n\n"
                except asyncio.TimeoutError:
                    # Send keepalive to prevent connection drop
                    yield f": heartbeat\n\n"
        except (asyncio.CancelledError, GeneratorExit):
            pass
        finally:
            if queue in sse_subscribers:
                sse_subscribers.remove(queue)
            logger.info(f"SSE client disconnected ({len(sse_subscribers)} total)")

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/entries")
async def get_entries():
    """Return all saved standup entries + active live sessions."""
    entries = load_all_entries()

    # Also include active sessions as live entries
    for sid, session in active_sessions.items():
        if session["finalized"] or not session["detections"]:
            continue
        promises = [d for d in session["detections"] if d.get("type") == "promise"]
        decisions = [d for d in session["detections"] if d.get("type") == "decision"]
        tasks = [d for d in session["detections"] if d.get("type") == "task"]
        blockers = [d for d in session["detections"] if d.get("type") == "blocker"]
        entries.append({
            "id": sid[:8],
            "timestamp": session["last_activity"].isoformat(),
            "title": f"Live Session ({len(session['detections'])} detections)",
            "emoji": "🔴",
            "category": "live",
            "summary": _build_session_summary(session),
            "yesterday": [],
            "today": [],
            "blockers": [{"description": b["text"], "owner": b.get("speaker", "")} for b in blockers],
            "decisions": [{"decision": d["text"], "rationale": ""} for d in decisions],
            "action_items": [
                {"description": t["text"], "owner": t.get("speaker", "")} for t in (promises + tasks)
            ],
            "participants": list({d.get("speaker", "") for d in session["detections"] if d.get("speaker")}),
            "notion_url": None,
            "github_url": None,
            "_live": True,
        })

    entries.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return {"entries": entries, "count": len(entries)}


@app.get("/detections")
async def get_detections():
    """Return all live detections from real-time processing."""
    return {"detections": live_detections, "count": len(live_detections)}


@app.post("/detections/clear")
async def clear_detections():
    """Clear all live detections."""
    live_detections.clear()
    return {"status": "cleared"}


@app.get("/health")
async def health():
    """Health check."""
    return {
        "status": "healthy",
        "service": "CommitCatcher",
        "version": "2.0.0",
        "timestamp": datetime.now().isoformat(),
        "live_detections": len(live_detections),
        "sse_clients": len(sse_subscribers),
        "integrations": {
            "gemini": bool(os.getenv("GEMINI_API_KEY")),
            "notion": bool(os.getenv("NOTION_API_KEY")),
            "github": bool(os.getenv("GITHUB_TOKEN")),
        },
    }


# ── Storage ─────────────────────────────────────────────────────────

def save_entry(entry: dict):
    filepath = DATA_DIR / f"{entry['id']}.json"
    with open(filepath, "w") as f:
        json.dump(entry, f, indent=2, default=str)


def _save_detections(session_id: str):
    filepath = DATA_DIR / f"detections_{session_id}.json"
    with open(filepath, "w") as f:
        json.dump(live_detections, f, indent=2, default=str)


def load_all_entries() -> list:
    entries = []
    for filepath in DATA_DIR.glob("*.json"):
        if filepath.name.startswith("detections_"):
            continue
        try:
            with open(filepath) as f:
                entries.append(json.load(f))
        except Exception as e:
            logger.error(f"Failed to load {filepath}: {e}")
    entries.sort(key=lambda x: x.get("timestamp", ""), reverse=True)
    return entries


def _build_session_summary(session: dict) -> str:
    dets = session["detections"]
    parts = []
    type_counts = {}
    for d in dets:
        t = d.get("type", "item")
        type_counts[t] = type_counts.get(t, 0) + 1
    for t, c in type_counts.items():
        parts.append(f"{c} {t}{'s' if c > 1 else ''}")
    return f"Detected {', '.join(parts)} in this conversation"


def _finalize_session(sid: str):
    """Save an active session as a conversation history entry."""
    session = active_sessions.get(sid)
    if not session or session["finalized"] or not session["detections"]:
        return

    session["finalized"] = True
    promises = [d for d in session["detections"] if d.get("type") == "promise"]
    decisions = [d for d in session["detections"] if d.get("type") == "decision"]
    tasks = [d for d in session["detections"] if d.get("type") == "task"]
    blockers = [d for d in session["detections"] if d.get("type") == "blocker"]

    entry = {
        "id": sid[:8] if len(sid) >= 8 else str(uuid.uuid4())[:8],
        "timestamp": session["last_activity"].isoformat(),
        "title": f"Omi Session — {len(session['detections'])} detections",
        "emoji": "🎙️",
        "category": "omi-session",
        "summary": _build_session_summary(session),
        "yesterday": [],
        "today": [],
        "blockers": [{"description": b["text"], "owner": b.get("speaker", "")} for b in blockers],
        "decisions": [{"decision": d["text"], "rationale": ""} for d in decisions],
        "action_items": [
            {"description": t["text"], "owner": t.get("speaker", "")} for t in (promises + tasks)
        ],
        "participants": list({d.get("speaker", "") for d in session["detections"] if d.get("speaker")}),
        "notion_url": None,
        "github_url": None,
        "raw_transcript": "\n".join(session.get("transcript_parts", [])),
    }
    save_entry(entry)
    logger.info(f"📦 Finalized session {sid} → {len(session['detections'])} detections saved to history")


async def _session_reaper():
    """Background task: finalize sessions that have been idle."""
    while True:
        await asyncio.sleep(30)
        now = datetime.now()
        for sid, session in list(active_sessions.items()):
            if session["finalized"]:
                continue
            idle = (now - session["last_activity"]).total_seconds()
            if idle > SESSION_IDLE_TIMEOUT and session["detections"]:
                logger.info(f"⏰ Session {sid} idle for {idle:.0f}s, finalizing...")
                _finalize_session(sid)


@app.on_event("startup")
async def startup_event():
    asyncio.create_task(_session_reaper())


# ── Run ─────────────────────────────────────────────────────────────

if __name__ == "__main__":
    import uvicorn
    uvicorn.run("main:app", host="0.0.0.0", port=8000, reload=True)
