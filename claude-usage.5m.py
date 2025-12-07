#!/usr/bin/env python3
# -*- coding: utf-8 -*-

# <xbar.title>Claude Usage</xbar.title>
# <xbar.version>v1.0</xbar.version>
# <xbar.author>lkollar</xbar.author>
# <xbar.desc>Shows Claude API 5-hour and weekly usage limits</xbar.desc>
# <xbar.dependencies>python3</xbar.dependencies>

import json
import os
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import URLError


CACHE_FILE = Path.home() / ".claude" / ".xbar_usage_cache.json"
CACHE_TTL = timedelta(minutes=5)


def get_oauth_token():
    """Get OAuth token from macOS Keychain or fallback to credentials file."""
    # Try macOS Keychain first
    try:
        result = subprocess.run(
            ["security", "find-generic-password",
             "-a", os.getenv("USER", "user"),
             "-w", "-s", "Claude Code-credentials"],
            capture_output=True,
            text=True,
            timeout=2
        )
        if result.returncode == 0 and result.stdout.strip():
            creds = json.loads(result.stdout.strip())
            token = creds.get("claudeAiOauth", {}).get("accessToken")
            if token:
                return token
    except (subprocess.TimeoutExpired, json.JSONDecodeError, FileNotFoundError):
        pass

    # Fallback to credentials file
    try:
        creds_path = Path.home() / ".claude" / ".credentials.json"
        if creds_path.exists():
            creds = json.loads(creds_path.read_text())
            return creds.get("claudeAiOauth", {}).get("accessToken")
    except (json.JSONDecodeError, OSError):
        pass

    return None


def format_time_remaining(iso_timestamp):
    """Convert ISO timestamp to human-readable time remaining."""
    if not iso_timestamp:
        return "unknown"

    try:
        reset_time = datetime.fromisoformat(iso_timestamp.replace("Z", "+00:00"))
        now = datetime.now(reset_time.tzinfo)
        delta = reset_time - now

        if delta.total_seconds() < 0:
            return "now"

        days = delta.days
        hours = delta.seconds // 3600
        minutes = (delta.seconds % 3600) // 60

        if days > 0:
            return f"{days}d {hours}h"
        elif hours > 0:
            return f"{hours}h {minutes}m"
        else:
            return f"{minutes}m"
    except (ValueError, AttributeError):
        return "unknown"


def get_usage_data():
    """Fetch usage data from API with caching."""
    # Check cache
    if CACHE_FILE.exists():
        try:
            cache = json.loads(CACHE_FILE.read_text())
            cached_at = datetime.fromisoformat(cache["cached_at"])
            if datetime.now() - cached_at < CACHE_TTL:
                return cache["data"]
        except (json.JSONDecodeError, KeyError, ValueError):
            pass

    # Fetch from API
    token = get_oauth_token()
    if not token:
        return None

    try:
        req = Request("https://api.anthropic.com/api/oauth/usage")
        req.add_header("Authorization", f"Bearer {token}")
        req.add_header("anthropic-beta", "oauth-2025-04-20")

        with urlopen(req, timeout=5) as response:
            data = json.loads(response.read())

        # Extract and format usage data
        result = {}

        # 5-hour limit
        if "five_hour" in data:
            five_hour = data["five_hour"]
            result["five_hour"] = {
                "percent": round(five_hour.get("utilization", 0)),
                "reset": format_time_remaining(five_hour.get("resets_at"))
            }

        # Weekly limit (field name TBD, try common variations)
        for key in ["weekly", "week", "seven_day"]:
            if key in data:
                weekly = data[key]
                result["weekly"] = {
                    "percent": round(weekly.get("utilization", 0)),
                    "reset": format_time_remaining(weekly.get("resets_at"))
                }
                break

        # Cache result
        CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        CACHE_FILE.write_text(json.dumps({
            "data": result,
            "cached_at": datetime.now().isoformat()
        }))

        return result

    except (URLError, json.JSONDecodeError, KeyError, OSError):
        # Fallback to stale cache
        if CACHE_FILE.exists():
            try:
                cache = json.loads(CACHE_FILE.read_text())
                return cache.get("data")
            except (json.JSONDecodeError, KeyError):
                pass
        return None


def get_color(percent):
    """Get color based on usage percentage."""
    if percent >= 80:
        return "red"
    elif percent >= 50:
        return "orange"
    else:
        return "green"


def main():
    usage = get_usage_data()

    if not usage:
        print("--% | color=gray")
        print("---")
        print("Unable to fetch usage data")
        return

    # Menu bar: show highest percentage
    max_percent = 0
    if "five_hour" in usage:
        max_percent = max(max_percent, usage["five_hour"]["percent"])
    if "weekly" in usage:
        max_percent = max(max_percent, usage["weekly"]["percent"])

    color = get_color(max_percent)
    print(f"{max_percent}% | color={color}")

    # Dropdown details
    print("---")

    if "five_hour" in usage:
        five_hour = usage["five_hour"]
        print(f"5-hour {five_hour['percent']}% (resets in {five_hour['reset']})")

    if "weekly" in usage:
        weekly = usage["weekly"]
        print(f"Weekly {weekly['percent']}% (resets in {weekly['reset']})")

    print("---")
    print("Refresh | refresh=true")


if __name__ == "__main__":
    main()
