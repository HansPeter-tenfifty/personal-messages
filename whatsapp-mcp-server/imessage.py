"""Read macOS Messages through the bundled imsg executable."""
import json
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any, Literal

SUPPORT = Path.home() / "Library/Application Support/WhatsApp Bridge"
CONSENT = SUPPORT / "imessage-enabled"
IMSG = Path(__file__).resolve().parent / "imsg-runtime" / "imsg"
SETUP = "Run whatsapp-bridge setup-imessage in Terminal to enable Apple Messages."
PERMISSIONS = (
    "Allow the app running this tool (such as ChatGPT Desktop) to read Messages in "
    "System Settings → Privacy & Security → Full Disk Access, then reopen that app."
)
DIALOG = (
    'display dialog "Allow WhatsApp Bridge to read iMessage and SMS on this Mac? '
    'Messages you request in ChatGPT or Claude will be returned to that app. '
    'You can turn access off at any time." with title "Apple Messages Access" '
    'buttons {"Not Now", "Allow Reading"} default button "Not Now" '
    'cancel button "Not Now" giving up after 90'
)


def available() -> bool:
    return sys.platform == "darwin" and IMSG.is_file()


def enable() -> bool:
    if CONSENT.is_file():
        return True
    result = subprocess.run(
        ["/usr/bin/osascript", "-e", DIALOG], capture_output=True, text=True,
        timeout=100, check=False,
    )
    if result.returncode:
        if "(-128)" in result.stderr:
            return False
        raise RuntimeError("The permission dialog could not open. Run setup from your Mac desktop.")
    if "button returned:Allow Reading" not in result.stdout:
        return False

    SUPPORT.mkdir(mode=0o700, parents=True, exist_ok=True)
    CONSENT.touch(mode=0o600)
    return True


def read(command: Literal["chats", "history", "search"], *args: str) -> list[dict[str, Any]]:
    if not available():
        raise RuntimeError("Apple Messages requires the packaged macOS bridge.")
    if not CONSENT.is_file():
        raise RuntimeError(SETUP)
    try:
        result = subprocess.run(
            [str(IMSG), command, *args, "--json"],
            capture_output=True, text=True, timeout=30, check=False,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Apple Messages did not respond in time.") from exc
    if result.returncode:
        error = result.stderr.lower()
        if any(word in error for word in ("access", "permission", "unable to open database")):
            raise RuntimeError(PERMISSIONS)
        raise RuntimeError("Apple Messages could not run the requested read.")
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def list_chats(limit: int) -> list[dict[str, Any]]:
    rows = read("chats", "--limit", str(max(1, min(limit, 100))))
    return [
        {
            "chat_id": row["id"],
            "name": chat_name(row),
            "service": row.get("service"),
            "last_message_time": row.get("last_message_at"),
            "is_group": row.get("is_group", False),
        }
        for row in rows
    ]


def list_messages(
    *, query: str | None, chat_id: int | None, after: str | None, before: str | None, limit: int
) -> list[dict[str, Any]]:
    limit_value = str(max(1, min(limit, 100)))
    if chat_id is not None:
        if query is not None:
            raise ValueError("For Apple Messages, use chat_id for history or query to search all chats.")
        args = ["--chat-id", str(chat_id), "--limit", limit_value]
        if after is not None:
            args.extend(["--start", after])
        if before is not None:
            args.extend(["--end", before])
        rows = read("history", *args)
    else:
        if not query or not query.strip():
            raise ValueError("Enter search text or select a chat_id from list_chats(type='imessage').")
        if after is not None or before is not None:
            raise ValueError("Use chat_id with after or before to read Apple Messages in a date range.")
        rows = read("search", "--query=" + query, "--limit", limit_value)
    return [message_summary(row) for row in rows]


def chat_name(row: dict[str, Any]) -> str:
    name = row.get("contact_name") or row.get("display_name") or row.get("chat_name")
    if name and name not in (row.get("identifier"), row.get("chat_identifier")):
        return name
    return "Unnamed group" if row.get("is_group") else "Unknown contact"


def message_summary(row: dict[str, Any]) -> dict[str, Any]:
    message = {
        key: row[key]
        for key in ("chat_id", "is_from_me", "reply_to_guid", "attachments", "reactions")
        if key in row
    }
    message["chat_name"] = chat_name(row)
    message["content"] = row.get("text")
    message["timestamp"] = row.get("created_at")
    message["sender"] = "You" if row.get("is_from_me") else row.get("sender_name") or "Unknown sender"
    return message


def main(operation: str) -> None:
    if not available():
        sys.exit("Apple Messages requires the packaged macOS bridge.")
    if int(platform.mac_ver()[0].split(".", 1)[0]) < 14:
        sys.exit("Apple Messages requires macOS 14 or later.")
    if operation == "disable":
        CONSENT.unlink(missing_ok=True)
        print("Apple Messages reading disabled.")
    elif operation == "status":
        print("enabled" if CONSENT.is_file() else "disabled")
    elif enable():
        print("Apple Messages reading enabled. " + PERMISSIONS)
    else:
        print("Apple Messages reading remains disabled.")


if __name__ == "__main__":
    main(sys.argv[1])
