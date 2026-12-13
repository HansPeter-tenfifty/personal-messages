"""Read macOS Messages through the bundled imsg executable."""
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from typing import Any, Literal

from whatsapp import phone_number, search_contacts

SUPPORT = Path.home() / "Library/Application Support/WhatsApp Bridge"
CONSENT = SUPPORT / "imessage-enabled"
CONTACT_NAMES = SUPPORT / "contact-names-enabled"
IMSG = Path(__file__).resolve().parent / "imsg-runtime" / "imsg"
SETUP = "Run personal-messages setup-imessage in Terminal to enable Apple Messages."
PERMISSIONS = (
    "Allow the app running this tool (such as ChatGPT Desktop) to read Messages in "
    "System Settings → Privacy & Security → Full Disk Access, then reopen that app."
)
DIALOG = (
    'display dialog "Allow Personal Messages to read iMessage and SMS on this Mac '
    'and use your local Contacts to show names and find people? '
    'Messages you request in ChatGPT or Claude will be returned to that app." '
    'with title "Apple Messages and Contacts" buttons {"Not Now", "Allow Reading"} '
    'default button "Not Now" cancel button "Not Now" giving up after 90'
)


def available() -> bool:
    return sys.platform == "darwin" and IMSG.is_file()


def enable() -> bool:
    if CONSENT.is_file() and CONTACT_NAMES.is_file():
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
    CONTACT_NAMES.touch(mode=0o600)
    CONSENT.touch(mode=0o600)
    return True


def setup_status() -> str:
    if not CONSENT.is_file():
        return "disabled"
    return "enabled" if CONTACT_NAMES.is_file() else "needs-contact-approval"


def read(command: Literal["chats", "history", "search"], *args: str) -> list[dict[str, Any]]:
    if not available():
        raise RuntimeError("Apple Messages requires the packaged macOS bridge.")
    if not CONSENT.is_file():
        raise RuntimeError(SETUP)
    env = os.environ.copy()
    if CONTACT_NAMES.is_file():
        env["IMSG_CONTACTS_SOURCE"] = "addressbook"
    try:
        result = subprocess.run(
            [str(IMSG), command, *args, "--json"],
            capture_output=True, text=True, timeout=30, check=False, env=env,
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("Apple Messages did not respond in time.") from exc
    if result.returncode:
        error = result.stderr.lower()
        if any(word in error for word in ("access", "permission", "unable to open database")):
            raise RuntimeError(PERMISSIONS)
        raise RuntimeError("Apple Messages could not run the requested read.")
    return [json.loads(line) for line in result.stdout.splitlines() if line.strip()]


def chat_rows() -> list[dict[str, Any]]:
    return read("chats", "--limit", "5000")


def matches_name(name: str, query: str) -> bool:
    return all(part in name.casefold() for part in query.casefold().split())


def handle_key(handle: str) -> str:
    return phone_number(handle) or handle.casefold()


def chat_handles(row: dict[str, Any]) -> set[str]:
    if not row.get("is_group") and row.get("identifier"):
        return {row["identifier"]}
    return {handle for handle in row.get("participants") or [] if handle}


def matching_people(chats: list[dict[str, Any]], query: str) -> dict[str, str]:
    if number := phone_number(query):
        return {number: query}
    if not query.strip():
        raise ValueError("Enter a name or phone number.")
    # An unmapped linked ID counts for ambiguity, but its digits alone
    # are never a phone handle.
    people = {
        contact.phone_number or contact.jid: contact.name
        for contact in search_contacts(query)
        if contact.name and matches_name(contact.name, query)
    }
    for chat in chats:
        if chat.get("is_group"):
            continue
        name = chat_name(chat)
        if name != "Unknown contact" and matches_name(name, query):
            for handle in chat_handles(chat):
                people[handle_key(handle)] = name
    return people


def missing_match(chats: list[dict[str, Any]]) -> ValueError:
    message = "No matching Apple Messages conversation. Try a full phone number including country code."
    if not CONTACT_NAMES.is_file():
        message += " Contact-name lookup is disabled. Run personal-messages setup-imessage to enable it."
    elif not any(not row.get("is_group") and row.get("contact_name") for row in chats):
        message += " Contact lookup is enabled but returned no direct contact names."
    return ValueError(message)


def list_chats(limit: int, query: str | None = None, page: int = 0) -> list[dict[str, Any]]:
    if query:
        chats = chat_rows()
        people = matching_people(chats, query)
        rows = []
        for chat in chats:
            keys = {handle_key(handle) for handle in chat_handles(chat)} & people.keys()
            if chat.get("is_group"):
                if keys or matches_name(chat_name(chat), query):
                    rows.append(chat)
            elif keys or (chat_name(chat) != "Unknown contact" and matches_name(chat_name(chat), query)):
                if chat_name(chat) == "Unknown contact" and len(keys) == 1:
                    chat = {**chat, "contact_name": people[next(iter(keys))]}
                rows.append(chat)
        if not rows:
            raise missing_match(chats)
        # Keep a direct conversation visible even for prolific group members.
        rows.sort(key=lambda row: bool(row.get("is_group")))
        rows = rows[page * limit:(page + 1) * limit]
    else:
        rows = read("chats", "--limit", str((page + 1) * limit))[page * limit:]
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
    *, query: str | None, chat_id: int | None, after: str | None, before: str | None, limit: int,
    person: str | None = None, page: int = 0,
) -> list[dict[str, Any]]:
    if person:
        if chat_id is not None or query is not None:
            raise ValueError("Use a sender name or phone number without chat_id or query.")
        chats = chat_rows()
        people = matching_people(chats, person)
        if len(people) > 1:
            raise ValueError("Multiple contacts match. Use a full name or phone number.")
        if not people:
            raise missing_match(chats)
        key, name = next(iter(people.items()))
        found = False
        end = (page + 1) * limit
        rows = []
        for chat in chats:
            handles = {handle for handle in chat_handles(chat) if handle_key(handle) == key}
            if not handles:
                continue
            found = True
            args = history_args(chat["id"], after, before, end)
            args.extend(["--participants", ",".join(sorted(handles))])
            for row in read("history", *args):
                if not row.get("is_from_me") and handle_key(row.get("sender") or "") == key:
                    row["sender_name"] = row.get("sender_name") or name
                    row["chat_name"] = chat_name(chat) if chat.get("is_group") else name
                    rows.append(row)
        if not found:
            raise missing_match(chats)
        rows.sort(key=lambda row: (row.get("created_at") or "", row.get("id") or 0), reverse=True)
        return [message_summary(row) for row in rows[page * limit:end]]

    if chat_id is not None:
        if query is not None:
            raise ValueError("For Apple Messages, use chat_id for history or query to search all chats.")
        rows = read("history", *history_args(chat_id, after, before, limit))
    else:
        if not query or not query.strip():
            raise ValueError("Enter search text, a person, or a chat_id from list_chats(type='imessage').")
        if after is not None or before is not None:
            raise ValueError("Use chat_id or person with after or before to read Apple Messages in a date range.")
        rows = read("search", "--query=" + query, "--limit", str(limit))
    return [message_summary(row) for row in rows]


def history_args(chat_id: int, after: str | None, before: str | None, limit: int) -> list[str]:
    args = ["--chat-id", str(chat_id), "--limit", str(limit)]
    if after is not None:
        args.extend(["--start", after])
    if before is not None:
        args.extend(["--end", before])
    return args


def contacts_for_whatsapp() -> dict[str, str]:
    if not available() or not (CONTACT_NAMES.is_file() and CONSENT.is_file()):
        return {}
    try:
        rows = chat_rows()
    except RuntimeError:
        return {}
    return {
        row["identifier"].removeprefix("+"): row["contact_name"]
        for row in rows
        if not row.get("is_group") and row.get("contact_name") and row.get("identifier")
    }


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
    if operation == "disable-contacts":
        CONTACT_NAMES.unlink(missing_ok=True)
        print("Local contact-name lookup disabled.")
    elif operation == "disable":
        CONSENT.unlink(missing_ok=True)
        CONTACT_NAMES.unlink(missing_ok=True)
        print("Apple Messages and contact-name lookup disabled.")
    elif operation == "status":
        print(setup_status())
    elif enable():
        print("Apple Messages and contact-name lookup enabled. " + PERMISSIONS)
    elif CONSENT.is_file():
        print("Apple Messages reading is still enabled. Local contact-name lookup remains disabled.")
    else:
        print("Apple Messages and contact-name lookup remain disabled.")


if __name__ == "__main__":
    main(sys.argv[1])
