"""
ConvoCommit — Notion Service
Creates formatted pages in a Notion database for each standup entry.
"""

import logging
from datetime import datetime
import httpx

logger = logging.getLogger("convocommit")

NOTION_API_URL = "https://api.notion.com/v1/pages"
NOTION_VERSION = "2022-06-28"


async def create_standup_page(
    entry: dict,
    api_key: str = "",
    database_id: str = "",
) -> str | None:
    """
    Create a Notion page for a standup entry.

    Args:
        entry: StandupEntry as dict
        api_key: Notion Integration API key
        database_id: Target Notion database ID

    Returns:
        URL of created page, or None if skipped/failed
    """
    if not api_key or not database_id:
        logger.info("Notion not configured — skipping")
        return None

    try:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
            "Notion-Version": NOTION_VERSION,
        }

        # Build the page
        page_data = {
            "parent": {"database_id": database_id},
            "icon": {"type": "emoji", "emoji": entry.get("emoji", "📋")},
            "properties": {
                "Name": {
                    "title": [
                        {
                            "text": {
                                "content": f"{entry.get('emoji', '📋')} {entry.get('title', 'Standup Entry')}"
                            }
                        }
                    ]
                },
            },
            "children": _build_page_blocks(entry),
        }

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                NOTION_API_URL, json=page_data, headers=headers
            )
            response.raise_for_status()
            result = response.json()
            page_url = result.get("url", "")
            logger.info(f"Notion page created: {page_url}")
            return page_url

    except Exception as e:
        logger.error(f"Notion integration failed: {e}")
        return None


def _build_page_blocks(entry: dict) -> list:
    """Build Notion block children for the standup entry."""
    blocks = []

    # Summary
    if entry.get("summary"):
        blocks.append(_callout_block(entry["summary"], "💡"))

    # Timestamp
    blocks.append(
        _paragraph_block(
            f"📅 {entry.get('timestamp', datetime.now().isoformat())}"
        )
    )

    blocks.append(_divider())

    # Yesterday
    if entry.get("yesterday"):
        blocks.append(_heading_block("✅ What was done"))
        for item in entry["yesterday"]:
            desc = item.get("description", "") if isinstance(item, dict) else str(item)
            owner = item.get("owner", "") if isinstance(item, dict) else ""
            text = f"{desc} ({owner})" if owner else desc
            blocks.append(_todo_block(text, checked=True))

    # Today
    if entry.get("today"):
        blocks.append(_heading_block("🎯 What's planned"))
        for item in entry["today"]:
            desc = item.get("description", "") if isinstance(item, dict) else str(item)
            owner = item.get("owner", "") if isinstance(item, dict) else ""
            text = f"{desc} ({owner})" if owner else desc
            blocks.append(_todo_block(text, checked=False))

    # Blockers
    if entry.get("blockers"):
        blocks.append(_heading_block("🚧 Blockers"))
        for item in entry["blockers"]:
            desc = item.get("description", "") if isinstance(item, dict) else str(item)
            blocks.append(_callout_block(desc, "🔴"))

    # Decisions
    if entry.get("decisions"):
        blocks.append(_heading_block("⚖️ Key Decisions"))
        for item in entry["decisions"]:
            decision = item.get("decision", "") if isinstance(item, dict) else str(item)
            rationale = item.get("rationale", "") if isinstance(item, dict) else ""
            text = f"**{decision}**"
            if rationale:
                text += f" — {rationale}"
            blocks.append(_callout_block(text, "✅"))

    # Action Items
    if entry.get("action_items"):
        blocks.append(_heading_block("📋 Action Items"))
        for item in entry["action_items"]:
            desc = item.get("description", "") if isinstance(item, dict) else str(item)
            owner = item.get("owner", "") if isinstance(item, dict) else ""
            text = f"{desc} → @{owner}" if owner else desc
            blocks.append(_todo_block(text, checked=False))

    # Participants
    if entry.get("participants"):
        blocks.append(_divider())
        names = ", ".join(entry["participants"])
        blocks.append(_paragraph_block(f"👥 Participants: {names}"))

    return blocks


# ── Notion Block Helpers ────────────────────────────────────────────

def _heading_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "heading_2",
        "heading_2": {
            "rich_text": [{"type": "text", "text": {"content": text}}]
        },
    }


def _paragraph_block(text: str) -> dict:
    return {
        "object": "block",
        "type": "paragraph",
        "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": text}}]
        },
    }


def _todo_block(text: str, checked: bool = False) -> dict:
    return {
        "object": "block",
        "type": "to_do",
        "to_do": {
            "rich_text": [{"type": "text", "text": {"content": text}}],
            "checked": checked,
        },
    }


def _callout_block(text: str, emoji: str = "💡") -> dict:
    return {
        "object": "block",
        "type": "callout",
        "callout": {
            "rich_text": [{"type": "text", "text": {"content": text}}],
            "icon": {"type": "emoji", "emoji": emoji},
        },
    }


def _divider() -> dict:
    return {"object": "block", "type": "divider", "divider": {}}
