import logging
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from datetime import datetime
from dataclasses import dataclass
from typing import Optional, List, Tuple
import os.path
from pydantic import BaseModel
import requests
import audio

MESSAGES_DB_PATH = os.environ.get("WHATSAPP_MESSAGES_DB") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), '..', 'whatsapp-bridge', 'store', 'messages.db'
)
WHATSAPP_API_BASE_URL = "http://127.0.0.1:8080/api"

@dataclass
class Message:
    timestamp: datetime
    sender: str
    content: str
    is_from_me: bool
    chat_jid: str
    id: str
    chat_name: Optional[str] = None
    media_type: Optional[str] = None

@dataclass
class Chat:
    jid: str
    name: Optional[str]
    last_message_time: Optional[datetime]
    last_message: Optional[str] = None
    last_sender: Optional[str] = None
    last_is_from_me: Optional[bool] = None

    @property
    def is_group(self) -> bool:
        """Determine if chat is a group based on JID pattern."""
        return self.jid.endswith("@g.us")

class Contact(BaseModel):
    phone_number: str | None
    name: Optional[str]
    jid: str

@dataclass
class MessageContext:
    message: Message
    before: List[Message]
    after: List[Message]

def get_sender_name(sender_jid: str) -> str:
    try:
        conn = sqlite3.connect(MESSAGES_DB_PATH)
        cursor = conn.cursor()
        
        # First try matching by exact JID
        cursor.execute("""
            SELECT name
            FROM chats
            WHERE jid = ?
            LIMIT 1
        """, (sender_jid,))
        
        result = cursor.fetchone()
        
        # If no result, try looking for the number within JIDs
        if not result:
            # Extract the phone number part if it's a JID
            if '@' in sender_jid:
                phone_part = sender_jid.split('@')[0]
            else:
                phone_part = sender_jid
                
            cursor.execute("""
                SELECT name
                FROM chats
                WHERE jid LIKE ?
                LIMIT 1
            """, (f"%{phone_part}%",))
            
            result = cursor.fetchone()
        
        if result and result[0]:
            return result[0]
        else:
            return sender_jid
        
    except sqlite3.Error as e:
        print(f"Database error while getting sender name: {e}")
        return sender_jid
    finally:
        if 'conn' in locals():
            conn.close()

def format_message(message: Message, show_chat_info: bool = True) -> None:
    """Print a single message with consistent formatting."""
    output = ""
    
    if show_chat_info and message.chat_name:
        output += f"[{message.timestamp:%Y-%m-%d %H:%M:%S}] Chat: {message.chat_name} "
    else:
        output += f"[{message.timestamp:%Y-%m-%d %H:%M:%S}] "
        
    content_prefix = ""
    if hasattr(message, 'media_type') and message.media_type:
        content_prefix = f"[{message.media_type} - Message ID: {message.id} - Chat JID: {message.chat_jid}] "
    
    try:
        sender_name = get_sender_name(message.sender) if not message.is_from_me else "Me"
        output += f"From: {sender_name}: {content_prefix}{message.content}\n"
    except Exception as e:
        print(f"Error formatting message: {e}")
    return output

def format_messages_list(messages: List[Message], show_chat_info: bool = True) -> None:
    output = ""
    if not messages:
        output += "No messages to display."
        return output
    
    for message in messages:
        output += format_message(message, show_chat_info)
    return output

def list_messages(
    after: Optional[str] = None,
    before: Optional[str] = None,
    sender_phone_number: Optional[str] = None,
    chat_jid: Optional[str] = None,
    query: Optional[str] = None,
    limit: int = 20,
    page: int = 0,
    include_context: bool = True,
    context_before: int = 1,
    context_after: int = 1,
    person: str | None = None,
    address_names: dict[str, str] | None = None,
) -> str | list[dict[str, object]]:
    """Get messages matching the specified criteria with optional context."""
    try:
        conn = sqlite3.connect(MESSAGES_DB_PATH)
        cursor = conn.cursor()
        
        # Build base query
        query_parts = ["SELECT messages.timestamp, messages.sender, chats.name, messages.content, messages.is_from_me, chats.jid, messages.id, messages.media_type FROM messages"]
        query_parts.append("JOIN chats ON messages.chat_jid = chats.jid")
        where_clauses = []
        params = []
        
        # Add filters
        if after:
            try:
                after = datetime.fromisoformat(after)
            except ValueError:
                raise ValueError(f"Invalid date format for 'after': {after}. Please use ISO-8601 format.")
            
            where_clauses.append("messages.timestamp > ?")
            params.append(after)

        if before:
            try:
                before = datetime.fromisoformat(before)
            except ValueError:
                raise ValueError(f"Invalid date format for 'before': {before}. Please use ISO-8601 format.")
            
            where_clauses.append("messages.timestamp < ?")
            params.append(before)

        if sender_phone_number:
            where_clauses.append("messages.sender = ?")
            params.append(sender_phone_number)
            
        if chat_jid:
            where_clauses.append("messages.chat_jid = ?")
            params.append(chat_jid)
        sender_names: dict[str, str] = {}
        if person:
            senders = {
                sender for (sender,) in conn.execute(
                    "SELECT DISTINCT sender FROM messages WHERE is_from_me = 0 AND sender IS NOT NULL"
                )
            }
            keys = contact_keys(senders)
            if number := phone_number(person):
                names = {number: person}
            else:
                contacts = search_contacts(person, address_names)
                names = {
                    contact.phone_number or contact.jid: contact.name
                    for contact in contacts if contact.name
                }
                # Group senders may have no direct chat.
                for sender, name in matching_names(senders, person, address_names).items():
                    names.setdefault(keys[sender], name)
            if len(names) > 1:
                raise ValueError("Multiple WhatsApp contacts match. Use a full name or phone number.")
            sender_names = {sender: names[key] for sender, key in keys.items() if key in names}
            if not sender_names:
                raise ValueError("No matching incoming WhatsApp sender. Try a full name or phone number.")
            placeholders = ", ".join("?" for _ in sender_names)
            where_clauses.append(f"messages.is_from_me = 0 AND messages.sender IN ({placeholders})")
            params.extend(sender_names)
            
        if query:
            where_clauses.append("LOWER(messages.content) LIKE LOWER(?)")
            params.append(f"%{query}%")
            
        if where_clauses:
            query_parts.append("WHERE " + " AND ".join(where_clauses))
            
        # Add pagination
        offset = page * limit
        query_parts.append("ORDER BY messages.timestamp DESC, messages.chat_jid, messages.id DESC")
        query_parts.append("LIMIT ? OFFSET ?")
        params.extend([limit, offset])
        
        cursor.execute(" ".join(query_parts), tuple(params))
        messages = cursor.fetchall()
        
        result = []
        for msg in messages:
            message = Message(
                timestamp=datetime.fromisoformat(msg[0]),
                sender=msg[1],
                chat_name=msg[2],
                content=msg[3],
                is_from_me=msg[4],
                chat_jid=msg[5],
                id=msg[6],
                media_type=msg[7]
            )
            result.append(message)
            
        if person:
            display_names = chat_display_names({msg.chat_jid for msg in result}, address_names)
            return [
                {
                    "timestamp": msg.timestamp,
                    "sender": sender_names[msg.sender],
                    "chat_name": readable_chat_name(msg.chat_name) or display_names.get(msg.chat_jid)
                                 or ("Unnamed group" if msg.chat_jid.endswith("@g.us") else "Unknown contact"),
                    "content": msg.content,
                    "is_from_me": False,
                    "media_type": msg.media_type,
                    "id": msg.id,
                    "chat_jid": msg.chat_jid,
                }
                for msg in result
            ]

        if include_context and result:
            # Add context for each message
            messages_with_context = []
            for msg in result:
                context = get_message_context(msg.id, context_before, context_after)
                messages_with_context.extend(context.before)
                messages_with_context.append(context.message)
                messages_with_context.extend(context.after)
            
            return format_messages_list(messages_with_context, show_chat_info=True)
            
        # Format and display messages without context
        return format_messages_list(result, show_chat_info=True)    
        
    finally:
        if 'conn' in locals():
            conn.close()


def get_message_context(
    message_id: str,
    before: int = 5,
    after: int = 5
) -> MessageContext:
    """Get context around a specific message."""
    try:
        conn = sqlite3.connect(MESSAGES_DB_PATH)
        cursor = conn.cursor()
        
        # Get the target message first
        cursor.execute("""
            SELECT messages.timestamp, messages.sender, chats.name, messages.content, messages.is_from_me, chats.jid, messages.id, messages.chat_jid, messages.media_type
            FROM messages
            JOIN chats ON messages.chat_jid = chats.jid
            WHERE messages.id = ?
        """, (message_id,))
        msg_data = cursor.fetchone()
        
        if not msg_data:
            raise ValueError(f"Message with ID {message_id} not found")
            
        target_message = Message(
            timestamp=datetime.fromisoformat(msg_data[0]),
            sender=msg_data[1],
            chat_name=msg_data[2],
            content=msg_data[3],
            is_from_me=msg_data[4],
            chat_jid=msg_data[5],
            id=msg_data[6],
            media_type=msg_data[8]
        )
        
        # Get messages before
        cursor.execute("""
            SELECT messages.timestamp, messages.sender, chats.name, messages.content, messages.is_from_me, chats.jid, messages.id, messages.media_type
            FROM messages
            JOIN chats ON messages.chat_jid = chats.jid
            WHERE messages.chat_jid = ? AND messages.timestamp < ?
            ORDER BY messages.timestamp DESC
            LIMIT ?
        """, (msg_data[7], msg_data[0], before))
        
        before_messages = []
        for msg in cursor.fetchall():
            before_messages.append(Message(
                timestamp=datetime.fromisoformat(msg[0]),
                sender=msg[1],
                chat_name=msg[2],
                content=msg[3],
                is_from_me=msg[4],
                chat_jid=msg[5],
                id=msg[6],
                media_type=msg[7]
            ))
        
        # Get messages after
        cursor.execute("""
            SELECT messages.timestamp, messages.sender, chats.name, messages.content, messages.is_from_me, chats.jid, messages.id, messages.media_type
            FROM messages
            JOIN chats ON messages.chat_jid = chats.jid
            WHERE messages.chat_jid = ? AND messages.timestamp > ?
            ORDER BY messages.timestamp ASC
            LIMIT ?
        """, (msg_data[7], msg_data[0], after))
        
        after_messages = []
        for msg in cursor.fetchall():
            after_messages.append(Message(
                timestamp=datetime.fromisoformat(msg[0]),
                sender=msg[1],
                chat_name=msg[2],
                content=msg[3],
                is_from_me=msg[4],
                chat_jid=msg[5],
                id=msg[6],
                media_type=msg[7]
            ))
        
        return MessageContext(
            message=target_message,
            before=before_messages,
            after=after_messages
        )
        
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        raise
    finally:
        if 'conn' in locals():
            conn.close()


def list_chats(
    query: Optional[str] = None,
    limit: int = 20,
    page: int = 0,
    include_last_message: bool = True,
    sort_by: str = "last_active",
    address_names: dict[str, str] | None = None,
    *,
    chat_jid: str | None = None,
    contact_jid: str | None = None,
) -> List[Chat]:
    """Get chats matching the specified criteria."""
    preview_columns = (
        "m.content AS last_message, m.sender AS last_sender, m.is_from_me AS last_is_from_me"
        if include_last_message else
        "NULL AS last_message, NULL AS last_sender, NULL AS last_is_from_me"
    )
    query_parts = [
        f"SELECT chats.jid, chats.name, chats.last_message_time, {preview_columns} FROM chats"
    ]
    if include_last_message:
        query_parts.append("""
            LEFT JOIN messages AS m
                ON m.chat_jid = chats.jid
               AND m.id = (
                   SELECT candidate.id
                   FROM messages AS candidate
                   WHERE candidate.chat_jid = chats.jid
                     AND candidate.timestamp = chats.last_message_time
                   ORDER BY candidate.id DESC
                   LIMIT 1
               )
        """)

    params: list[str | int] = []
    if chat_jid is not None:
        query_parts.append("WHERE chats.jid = ?")
        params.append(chat_jid)
    elif contact_jid is not None:
        query_parts.append("""
            WHERE chats.jid = ? OR EXISTS (
                SELECT 1 FROM messages AS membership
                WHERE membership.chat_jid = chats.jid AND membership.sender IN (?, ?)
            )
        """)
        params.extend([contact_jid, contact_jid, contact_jid.split("@", 1)[0]])
    elif query:
        with closing(sqlite3.connect(MESSAGES_DB_PATH)) as conn:
            identities = {jid for (jid,) in conn.execute("SELECT jid FROM chats")}
        matches = matching_names(identities, query, address_names)
        where = "WHERE LOWER(chats.name) LIKE LOWER(?) OR chats.jid LIKE ?"
        params.extend([f"%{query}%", f"%{query}%"])
        if matches:
            placeholders = ", ".join("?" for _ in matches)
            where += f" OR chats.jid IN ({placeholders})"
            params.extend(matches)
        query_parts.append(where)

    order_by = "chats.last_message_time DESC" if sort_by == "last_active" else "chats.name"
    query_parts.append(f"ORDER BY {order_by}, chats.jid LIMIT ? OFFSET ?")
    params.extend([limit, page * limit])

    with closing(sqlite3.connect(MESSAGES_DB_PATH)) as conn:
        return [
            Chat(
                jid=jid,
                name=name,
                last_message_time=datetime.fromisoformat(timestamp) if timestamp else None,
                last_message=message,
                last_sender=sender,
                last_is_from_me=bool(from_me) if from_me is not None else None,
            )
            for jid, name, timestamp, message, sender, from_me in conn.execute(
                " ".join(query_parts), params
            )
        ]


def readable_chat_name(name: str | None) -> str | None:
    """Discard the bridge's phone number, JID, and group ID placeholders."""
    name = (name or "").strip()
    if not name or name.endswith(("@s.whatsapp.net", "@g.us", "@lid", "@broadcast")):
        return None
    if re.fullmatch(r"(?:Group )?\+?[0-9][0-9 ().:\-]*", name):
        return None
    return name


def matching_names(
    identities: set[str], query: str, address_names: dict[str, str] | None = None
) -> dict[str, str]:
    terms = query.casefold().split()
    return {
        identity: name for identity, name in chat_display_names(identities, address_names).items()
        if all(term in name.casefold() for term in terms)
    }


def chat_display_names(
    identities: set[str], address_names: dict[str, str] | None = None
) -> dict[str, str]:
    """Look up names already synced to the bridge for the requested identities."""
    candidates = {
        identity: (
            (identity,) if "@" in identity else
            (identity + "@s.whatsapp.net", identity + "@lid")
        )
        for identity in identities if identity
    }
    jids = sorted({jid for options in candidates.values() for jid in options})
    if not jids:
        return {}

    placeholders = ", ".join("?" for _ in jids)
    names: dict[str, str] = {}
    with closing(sqlite3.connect(MESSAGES_DB_PATH)) as conn:
        for jid, name in conn.execute(
            f"SELECT jid, name FROM chats WHERE jid IN ({placeholders})", jids
        ):
            if readable := readable_chat_name(name):
                names[jid] = readable

    def apply_address_names(jids: list[str]) -> None:
        for jid in jids:
            number, _, domain = jid.partition("@")
            if domain == "s.whatsapp.net" and address_names and (name := address_names.get(number)):
                names.setdefault(jid, name)

    apply_address_names(jids)

    # Only read contact names from the linked-device store. Older exports can
    # contain just messages.db, in which case saved chat names still work.
    contact_db = Path(MESSAGES_DB_PATH).resolve().with_name("whatsapp.db")
    unresolved = [jid for jid in jids if jid not in names and not jid.endswith("@g.us")]
    if unresolved and contact_db.is_file():
        with closing(sqlite3.connect(contact_db.as_uri() + "?mode=ro", uri=True)) as conn:
            tables = {
                name for (name,) in conn.execute(
                    "SELECT name FROM sqlite_master WHERE type = 'table' "
                    "AND name IN ('whatsmeow_contacts', 'whatsmeow_lid_map')"
                )
            }
            if "whatsmeow_contacts" in tables:
                aliases = contact_jid_aliases(conn, unresolved) if "whatsmeow_lid_map" in tables else {}
                lookup_jids = sorted(set(unresolved) | set(aliases.values()))
                placeholders = ", ".join("?" for _ in lookup_jids)
                for jid, full, first, business, push in conn.execute(
                    "SELECT their_jid, full_name, first_name, business_name, push_name "
                    f"FROM whatsmeow_contacts WHERE their_jid IN ({placeholders}) "
                    "ORDER BY their_jid, our_jid", lookup_jids
                ):
                    for name in (full, first, business, push):
                        if readable := readable_chat_name(name):
                            names.setdefault(jid, readable)
                            break
                apply_address_names(list(aliases.values()))
                for jid, alias in aliases.items():
                    if alias in names:
                        names.setdefault(jid, names[alias])

    return {
        identity: next(names[jid] for jid in options if jid in names)
        for identity, options in candidates.items() if any(jid in names for jid in options)
    }


def contact_jid_aliases(conn: sqlite3.Connection, jids: list[str]) -> dict[str, str]:
    """Find the alternate phone or linked ID for the requested contacts."""
    users = sorted({jid.split("@", 1)[0] for jid in jids})
    placeholders = ", ".join("?" for _ in users)
    aliases: dict[str, str] = {}
    for lid, phone in conn.execute(
        f"SELECT lid, pn FROM whatsmeow_lid_map WHERE lid IN ({placeholders}) OR pn IN ({placeholders})",
        users + users,
    ):
        lid_jid = lid + "@lid"
        phone_jid = phone + "@s.whatsapp.net"
        aliases[lid_jid] = phone_jid
        aliases[phone_jid] = lid_jid
    return {jid: aliases[jid] for jid in jids if jid in aliases}


def phone_number(value: str) -> str | None:
    """Compare complete phone handles without guessing a country code."""
    compact = re.sub(r"[ ().-]", "", value)
    return compact.lstrip("+") if re.fullmatch(r"\+?[0-9]+", compact) else None


def contact_keys(identities: set[str]) -> dict[str, str]:
    """Resolve linked IDs only with a verified mapping, never as phone numbers."""
    db = Path(MESSAGES_DB_PATH).resolve().with_name("whatsapp.db")
    lids = [
        jid if "@" in jid else jid + "@lid"
        for jid in identities if jid.endswith("@lid") or "@" not in jid
    ]
    aliases: dict[str, str] = {}
    if lids and db.is_file():
        with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
            if conn.execute("SELECT 1 FROM sqlite_master WHERE name='whatsmeow_lid_map'").fetchone():
                aliases = contact_jid_aliases(conn, lids)
    # The Go bridge also stores bare sender IDs. Keep known unmapped
    # linked IDs distinct from phones even when they consist of digits.
    bare_lids = {jid for jid in lids if jid not in aliases and jid[:-4] in identities}
    if bare_lids:
        with closing(sqlite3.connect(MESSAGES_DB_PATH)) as conn:
            for (jid,) in conn.execute("SELECT jid FROM chats WHERE jid LIKE '%@lid'"):
                if jid in bare_lids:
                    aliases[jid] = jid
    keys: dict[str, str] = {}
    for identity in identities:
        jid = identity if "@" in identity else identity + "@lid"
        resolved = aliases.get(jid, identity)
        keys[identity] = resolved.removesuffix("@s.whatsapp.net").removeprefix("+")
    return keys


def search_contacts(query: str, address_names: dict[str, str] | None = None) -> list[Contact]:
    """Resolve direct chats using the same display names as chat search."""
    db = Path(MESSAGES_DB_PATH).resolve()
    if not db.is_file():
        return []
    with closing(sqlite3.connect(db.as_uri() + "?mode=ro", uri=True)) as conn:
        if not conn.execute("SELECT 1 FROM sqlite_master WHERE name='chats'").fetchone():
            return []
        jids = {jid for (jid,) in conn.execute(
            "SELECT jid FROM chats WHERE jid LIKE '%@s.whatsapp.net' OR jid LIKE '%@lid'"
        )}
    names = chat_display_names(jids, address_names)
    keys = contact_keys(jids)
    number = phone_number(query)
    terms = query.casefold().split()
    contacts: dict[str, Contact] = {}
    for jid in sorted(jids, key=lambda value: value.endswith("@lid")):
        key = keys[jid]
        name = names.get(jid)
        if (number and number in key and key.isdigit()) or query in jid or (
            name and all(term in name.casefold() for term in terms)
        ):
            if key not in contacts or not contacts[key].name:
                contacts[key] = Contact(phone_number=key if key.isdigit() else None, name=name, jid=jid)
    return sorted(contacts.values(), key=lambda contact: (contact.name or "", contact.jid))


def get_contact_chats(jid: str, limit: int = 20, page: int = 0) -> List[Chat]:
    """Get one row per chat involving the contact."""
    return list_chats(limit=limit, page=page, contact_jid=jid)


def get_last_interaction(jid: str) -> str:
    """Get most recent message involving the contact."""
    try:
        conn = sqlite3.connect(MESSAGES_DB_PATH)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT 
                m.timestamp,
                m.sender,
                c.name,
                m.content,
                m.is_from_me,
                c.jid,
                m.id,
                m.media_type
            FROM messages m
            JOIN chats c ON m.chat_jid = c.jid
            WHERE m.sender = ? OR c.jid = ?
            ORDER BY m.timestamp DESC
            LIMIT 1
        """, (jid, jid))
        
        msg_data = cursor.fetchone()
        
        if not msg_data:
            return None
            
        message = Message(
            timestamp=datetime.fromisoformat(msg_data[0]),
            sender=msg_data[1],
            chat_name=msg_data[2],
            content=msg_data[3],
            is_from_me=msg_data[4],
            chat_jid=msg_data[5],
            id=msg_data[6],
            media_type=msg_data[7]
        )
        
        return format_message(message)
        
    except sqlite3.Error as e:
        print(f"Database error: {e}")
        return None
    finally:
        if 'conn' in locals():
            conn.close()


def get_chat(chat_jid: str, include_last_message: bool = True) -> Optional[Chat]:
    """Get chat metadata by exact JID."""
    chats = list_chats(limit=1, include_last_message=include_last_message, chat_jid=chat_jid)
    return chats[0] if chats else None


def get_direct_chat_by_contact(sender_phone_number: str) -> Optional[Chat]:
    """Get the direct chat for an exact phone number or a verified linked ID."""
    number = phone_number(sender_phone_number)
    if number is None:
        return None

    if chat := get_chat(f"{number}@s.whatsapp.net"):
        return chat

    for contact in search_contacts(number):
        if contact.phone_number == number:
            return get_chat(contact.jid)
    return None

def bridge_post(
    endpoint: str,
    payload: dict[str, str],
    attachment: Path | None = None,
) -> requests.Response:
    token_path = Path(MESSAGES_DB_PATH).parent / "bridge-auth" / "token"
    try:
        token = token_path.read_text(encoding="ascii")
    except (OSError, UnicodeError) as exc:
        raise RuntimeError("Start or update the WhatsApp bridge to enable authenticated requests.") from exc
    if not re.fullmatch(r"[a-f0-9]{64}", token):
        raise RuntimeError("The bridge authentication file is invalid. Restart the WhatsApp bridge.")

    with requests.Session() as session:
        session.trust_env = False
        session.headers["Authorization"] = f"Bearer {token}"
        url = f"{WHATSAPP_API_BASE_URL}/{endpoint}"
        if attachment is None:
            return session.post(url, json=payload, timeout=(3, 120), allow_redirects=False)
        with attachment.open("rb") as file:
            limit = 100 * 1024 * 1024
            contents = file.read(limit + 1)
        if len(contents) > limit:
            raise ValueError("Attachment exceeds the bridge upload limit.")
        return session.post(
            url,
            data=payload,
            files={"attachment": (attachment.name, contents)},
            timeout=(3, 120),
            allow_redirects=False,
        )


def send_to_bridge(
    recipient: str,
    message: str = "",
    attachment: Path | None = None,
) -> Tuple[bool, str]:
    try:
        response = bridge_post("send", {"recipient": recipient, "message": message}, attachment)
        if response.status_code == 401:
            return False, "The WhatsApp bridge rejected authentication. Restart the bridge and try again."
        if response.status_code == 200 or response.headers.get("Content-Type") == "application/json":
            result = response.json()
            return result.get("success", False), result.get("message", "Unknown response")
        return False, f"Error: HTTP {response.status_code} - {response.text}"
    except (OSError, RuntimeError, ValueError, requests.RequestException) as exc:
        return False, str(exc)


def send_message(recipient: str, message: str) -> Tuple[bool, str]:
    if not recipient:
        return False, "Recipient must be provided"
    return send_to_bridge(recipient, message)


def send_file(recipient: str, media_path: str) -> Tuple[bool, str]:
    if not recipient:
        return False, "Recipient must be provided"
    if not media_path:
        return False, "Media path must be provided"
    attachment = Path(media_path)
    if not attachment.is_file():
        return False, f"Media file not found: {media_path}"
    return send_to_bridge(recipient, attachment=attachment)


def send_audio_message(recipient: str, media_path: str) -> Tuple[bool, str]:
    if not recipient:
        return False, "Recipient must be provided"
    if not media_path:
        return False, "Media path must be provided"
    attachment = Path(media_path)
    if not attachment.is_file():
        return False, f"Media file not found: {media_path}"
    if media_path.endswith(".ogg"):
        return send_to_bridge(recipient, attachment=attachment)
    try:
        converted = Path(audio.convert_to_opus_ogg_temp(media_path))
    except (OSError, RuntimeError) as exc:
        return False, f"Error converting file to opus ogg: {exc}"
    try:
        return send_to_bridge(recipient, attachment=converted)
    finally:
        converted.unlink(missing_ok=True)


def download_media(message_id: str, chat_jid: str) -> Optional[str]:
    """Download a WhatsApp attachment and return its local path."""
    try:
        response = bridge_post("download", {"message_id": message_id, "chat_jid": chat_jid})
        if response.status_code == 200:
            result = response.json()
            if result.get("success", False):
                return result.get("path")
        else:
            logging.getLogger(__name__).warning("WhatsApp download failed with HTTP %s", response.status_code)
    except (RuntimeError, ValueError, requests.RequestException) as exc:
        logging.getLogger(__name__).warning("WhatsApp download failed: %s", exc)
    return None
