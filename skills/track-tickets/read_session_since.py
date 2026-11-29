#!/usr/bin/env python3
import json
import sys
from datetime import datetime, timezone
from pathlib import Path


def parse_timestamp(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def extract_text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block["text"] for block in content if block.get("type") == "text")
    return ""


def main() -> None:
    if len(sys.argv) != 3:
        print("usage: read_session_since.py <session_id> <cutoff_timestamp>", file=sys.stderr)
        sys.exit(1)

    session_id, cutoff = sys.argv[1], parse_timestamp(sys.argv[2])
    matches = list(Path.home().glob(f".claude/projects/*/{session_id}.jsonl"))
    if not matches:
        print(f"no transcript found for session {session_id} on this machine", file=sys.stderr)
        sys.exit(1)
    if len(matches) > 1:
        print(f"multiple transcripts found for session {session_id}: {matches}", file=sys.stderr)
        sys.exit(1)

    with matches[0].open() as f:
        for line in f:
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                continue  # the live session may still be writing its last line

            timestamp = entry.get("timestamp")
            if timestamp is None or parse_timestamp(timestamp) < cutoff:
                continue
            if entry.get("type") not in ("user", "assistant"):
                continue

            text = extract_text(entry.get("message", {}))
            if text:
                print(f"[{timestamp}] {entry['type']}: {text}")


if __name__ == "__main__":
    main()
