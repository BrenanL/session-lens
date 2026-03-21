"""Claude API client using Claude Code OAuth credentials."""
from __future__ import annotations
import json
import os
import ssl
import urllib.request


def get_oauth_token() -> str:
    """Read Claude Code OAuth token from credentials file."""
    creds_path = os.path.expanduser("~/.claude/.credentials.json")
    if not os.path.exists(creds_path):
        raise FileNotFoundError(
            f"Claude Code credentials not found at {creds_path}. "
            "Make sure Claude Code is installed and you are logged in."
        )

    with open(creds_path) as f:
        creds = json.load(f)

    token = creds.get("claudeAiOauth", {}).get("accessToken")
    if not token:
        raise ValueError("No OAuth accessToken found in credentials.")

    return token


def call_claude(system_prompt: str, user_message: str,
                model: str = "claude-haiku-4-5-20251001",
                max_tokens: int = 4096) -> tuple[str, dict]:
    """Make a Claude API call using Claude Code OAuth credentials.
    Returns (response_text, usage_dict).
    """
    token = get_oauth_token()

    body = json.dumps({
        "model": model,
        "max_tokens": max_tokens,
        "system": [{"type": "text", "text": system_prompt}],
        "messages": [{"role": "user", "content": user_message}],
    }).encode()

    req = urllib.request.Request(
        "https://api.anthropic.com/v1/messages",
        data=body,
        headers={
            "Authorization": f"Bearer {token}",
            "anthropic-beta": "oauth-2025-04-20",
            "anthropic-version": "2023-06-01",
            "Content-Type": "application/json",
        },
    )

    ctx = ssl.create_default_context()
    with urllib.request.urlopen(req, context=ctx, timeout=120) as resp:
        result = json.loads(resp.read())

    response_text = result["content"][0]["text"] if result.get("content") else ""
    usage = result.get("usage", {})

    return response_text, usage
