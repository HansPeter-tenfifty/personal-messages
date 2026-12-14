from datetime import datetime
from typing import Annotated, List, Dict, Any, Literal, Optional
from mcp.server.fastmcp import FastMCP
from mcp.types import TextContent
from pydantic import BaseModel, Field
import imessage
from whatsapp import (
    chat_display_names,
    phone_number,
    readable_chat_name,
    search_contacts as whatsapp_search_contacts,
    list_messages as whatsapp_list_messages,
    list_chats as whatsapp_list_chats,
    get_chat as whatsapp_get_chat,
    get_direct_chat_by_contact as whatsapp_get_direct_chat_by_contact,
    get_contact_chats as whatsapp_get_contact_chats,
    get_last_interaction as whatsapp_get_last_interaction,
    get_message_context as whatsapp_get_message_context,
    send_message as whatsapp_send_message,
    send_file as whatsapp_send_file,
    send_audio_message as whatsapp_audio_voice_message,
    download_media as whatsapp_download_media
)


class BridgeServer(FastMCP):
    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        """Always give text-only clients a visible result for an empty page."""
        result = await super().call_tool(name, arguments)
        # Packaged FastMCP returns blocks. Newer versions also return structured data.
        blocks = result[0] if isinstance(result, tuple) else result
        if blocks == []:
            label = {
                "search_contacts": "contacts",
                "list_chats": "chats",
                "get_contact_chats": "chats",
                "list_messages": "messages",
            }.get(name, "results")
            fallback = [TextContent(type="text", text=f"No {label} found for this request.")]
            return (fallback, result[1]) if isinstance(result, tuple) else fallback
        return result


mcp = BridgeServer("personal-messages")

MessageType = Literal["whatsapp", "imessage"]
MAX_PAGE_SIZE = 100
# SQLite requires a signed 64-bit offset. Apple Messages also uses (page + 1) * limit.
MAX_PAGE = (2**63 - 1) // MAX_PAGE_SIZE - 1
PageSize = Annotated[int, Field(ge=1, le=MAX_PAGE_SIZE)]
PageIndex = Annotated[int, Field(ge=0, le=MAX_PAGE)]
ContextSize = Annotated[int, Field(ge=0, le=MAX_PAGE_SIZE)]

@mcp.tool()
def search_contacts(query: str) -> List[Dict[str, Any]]:
    """Search WhatsApp contacts by name or phone number.
    
    Args:
        query: Search term to match against contact names or phone numbers
    """
    contacts = whatsapp_search_contacts(query, imessage.contacts_for_whatsapp())
    return [contact.model_dump() for contact in contacts[:50]]

@mcp.tool()
def list_messages(
    after: Optional[str] = None,
    before: Optional[str] = None,
    sender_phone_number: Optional[str] = None,
    chat_jid: Optional[str] = None,
    query: Optional[str] = None,
    limit: PageSize = 20,
    page: PageIndex = 0,
    include_context: bool = True,
    context_before: ContextSize = 1,
    context_after: ContextSize = 1,
    type: MessageType = "whatsapp",
    chat_id: int | None = None,
    person: str | None = None,
) -> str | List[Dict[str, Any]]:
    """Search message text or read chat history from WhatsApp or Apple Messages.
    
    Args:
        after: ISO-8601 lower bound. For iMessage, use a timezone and chat_id
        before: ISO-8601 upper bound. For iMessage, use a timezone and chat_id
        sender_phone_number: Sender phone number including country code for either service
        chat_jid: WhatsApp-only chat filter
        query: Search message text. For iMessage, searches all chats and is used without chat_id
        limit: Number of messages to return, from 1 to 100 (default 20)
        page: Page number for WhatsApp or an Apple Messages person lookup (default 0)
        include_context: WhatsApp-only option to include nearby messages (default True)
        context_before: WhatsApp-only context before each match, from 0 to 100 messages (default 1)
        context_after: WhatsApp-only context after each match, from 0 to 100 messages (default 1)
        type: Use "whatsapp" (default) or "imessage" (includes SMS on this Mac)
        chat_id: Apple Messages chat ID from list_chats(type="imessage"). Use this, query, or person
        person: Sender name or full phone number. Returns incoming messages from one person
    """
    if person is not None and not person.strip():
        raise ValueError("Enter a person’s name.")
    if type == "imessage":
        if chat_jid is not None:
            raise ValueError("Use chat_id for Apple Messages.")
        if sender_phone_number is not None:
            if person is not None or not phone_number(sender_phone_number):
                raise ValueError("Use a full sender_phone_number without person.")
            person = sender_phone_number
        if page < 0 or (page and not person):
            raise ValueError("Apple Messages pagination requires person and a nonnegative page.")
        return imessage.list_messages(
            query=query, chat_id=chat_id, after=after, before=before, limit=max(1, min(limit, 100)), person=person, page=page,
        )
    if chat_id is not None:
        raise ValueError("Use chat_jid for WhatsApp or type='imessage' with chat_id.")
    messages = whatsapp_list_messages(
        after=after,
        before=before,
        sender_phone_number=sender_phone_number,
        chat_jid=chat_jid,
        query=query,
        limit=limit,
        page=page,
        include_context=include_context,
        context_before=context_before,
        context_after=context_after,
        person=person,
        address_names=imessage.contacts_for_whatsapp() if person else None,
    )
    return messages

class ChatSummary(BaseModel):
    chat_jid: str
    name: str
    is_group: bool
    last_message_time: datetime | None
    last_message: str | None
    last_sender: str | None
    last_is_from_me: bool | None


@mcp.tool()
def list_chats(
    query: Optional[str] = None,
    limit: PageSize = 20,
    page: PageIndex = 0,
    include_last_message: bool = True,
    sort_by: Literal["last_active", "name"] = "last_active",
    type: MessageType = "whatsapp",
) -> list[ChatSummary] | list[dict[str, Any]]:
    """List chats from WhatsApp or Apple Messages. Present chats and senders by name.
    
    Args:
        query: Search chats by contact name, phone number or group name. Also accepts a WhatsApp JID
        limit: Number of chats to return, from 1 to 100 (default 20)
        page: Page number (default 0)
        include_last_message: WhatsApp-only last message preview (default True)
        sort_by: Sort by "last_active" (default) or, for WhatsApp, "name"
        type: Use "whatsapp" (default) or "imessage" (includes SMS on this Mac)
    """
    if type == "imessage":
        if sort_by != "last_active":
            raise ValueError("Apple Messages sorts by recent activity.")
        return imessage.list_chats(max(1, min(limit, 100)), query, max(0, page))
    address_names = imessage.contacts_for_whatsapp()
    chats = whatsapp_list_chats(
        query=query,
        limit=limit,
        page=page,
        include_last_message=include_last_message,
        sort_by=sort_by,
        address_names=address_names,
    )
    identities: set[str] = set()
    for chat in chats:
        if not chat.is_group and not readable_chat_name(chat.name):
            identities.add(chat.jid)
        if chat.last_sender and not chat.last_is_from_me:
            identities.add(chat.last_sender)
    names = chat_display_names(identities, address_names)

    summaries = []
    for chat in chats:
        name = readable_chat_name(chat.name) or names.get(chat.jid)
        sender = None
        if chat.last_is_from_me:
            sender = "You"
        elif chat.last_sender:
            sender = names.get(chat.last_sender) or readable_chat_name(chat.last_sender)
            if not sender and chat.last_sender.split("@", 1)[0] == chat.jid.split("@", 1)[0]:
                sender = name
            sender = sender or "Unknown sender"
        summaries.append(ChatSummary(
            chat_jid=chat.jid,
            name=name or ("Unnamed group" if chat.is_group else "Unknown contact"),
            is_group=chat.is_group,
            last_message_time=chat.last_message_time,
            last_message=chat.last_message,
            last_sender=sender,
            last_is_from_me=chat.last_is_from_me,
        ))
    return summaries

@mcp.tool()
def get_chat(chat_jid: str, include_last_message: bool = True) -> Dict[str, Any]:
    """Get WhatsApp chat metadata by JID.
    
    Args:
        chat_jid: The JID of the chat to retrieve
        include_last_message: Whether to include the last message (default True)
    """
    chat = whatsapp_get_chat(chat_jid, include_last_message)
    return chat

@mcp.tool()
def get_direct_chat_by_contact(sender_phone_number: str) -> Dict[str, Any]:
    """Get WhatsApp chat metadata by sender phone number.
    
    Args:
        sender_phone_number: The phone number to search for
    """
    chat = whatsapp_get_direct_chat_by_contact(sender_phone_number)
    return chat

@mcp.tool()
def get_contact_chats(jid: str, limit: PageSize = 20, page: PageIndex = 0) -> List[Dict[str, Any]]:
    """Get all WhatsApp chats involving the contact.
    
    Args:
        jid: The contact's JID to search for
        limit: Number of chats to return, from 1 to 100 (default 20)
        page: Page number for pagination (default 0)
    """
    chats = whatsapp_get_contact_chats(jid, limit, page)
    return chats

@mcp.tool()
def get_last_interaction(jid: str) -> str:
    """Get most recent WhatsApp message involving the contact.
    
    Args:
        jid: The JID of the contact to search for
    """
    message = whatsapp_get_last_interaction(jid)
    return message

@mcp.tool()
def get_message_context(
    message_id: str,
    before: ContextSize = 5,
    after: ContextSize = 5
) -> Dict[str, Any]:
    """Get context around a specific WhatsApp message.
    
    Args:
        message_id: The ID of the message to get context for
        before: Number of messages to include before the target message (default 5)
        after: Number of messages to include after the target message (default 5)
    """
    context = whatsapp_get_message_context(message_id, before, after)
    return context

@mcp.tool()
def send_message(
    recipient: str,
    message: str
) -> Dict[str, Any]:
    """Send a WhatsApp message to a person or group. For group chats use the JID.

    Args:
        recipient: The recipient - either a phone number with country code but no + or other symbols,
                 or a JID (e.g., "123456789@s.whatsapp.net" or a group JID like "123456789@g.us")
        message: The message text to send
    
    Returns:
        A dictionary containing success status and a status message
    """
    # Validate input
    if not recipient:
        return {
            "success": False,
            "message": "Recipient must be provided"
        }
    
    # Call the whatsapp_send_message function with the unified recipient parameter
    success, status_message = whatsapp_send_message(recipient, message)
    return {
        "success": success,
        "message": status_message
    }

@mcp.tool()
def send_file(recipient: str, media_path: str) -> Dict[str, Any]:
    """Send a file such as a picture, raw audio, video or document via WhatsApp to the specified recipient. For group messages use the JID.
    
    Args:
        recipient: The recipient - either a phone number with country code but no + or other symbols,
                 or a JID (e.g., "123456789@s.whatsapp.net" or a group JID like "123456789@g.us")
        media_path: The absolute path to the media file to send (image, video, document)
    
    Returns:
        A dictionary containing success status and a status message
    """
    
    # Call the whatsapp_send_file function
    success, status_message = whatsapp_send_file(recipient, media_path)
    return {
        "success": success,
        "message": status_message
    }

@mcp.tool()
def send_audio_message(recipient: str, media_path: str) -> Dict[str, Any]:
    """Send any audio file as a WhatsApp audio message to the specified recipient. For group messages use the JID. If it errors due to ffmpeg not being installed, use send_file instead.
    
    Args:
        recipient: The recipient - either a phone number with country code but no + or other symbols,
                 or a JID (e.g., "123456789@s.whatsapp.net" or a group JID like "123456789@g.us")
        media_path: The absolute path to the audio file to send (will be converted to Opus .ogg if it's not a .ogg file)
    
    Returns:
        A dictionary containing success status and a status message
    """
    success, status_message = whatsapp_audio_voice_message(recipient, media_path)
    return {
        "success": success,
        "message": status_message
    }

@mcp.tool()
def download_media(message_id: str, chat_jid: str) -> Dict[str, Any]:
    """Download media from a WhatsApp message and get the local file path.
    
    Args:
        message_id: The ID of the message containing the media
        chat_jid: The JID of the chat containing the message
    
    Returns:
        A dictionary containing success status, a status message, and the file path if successful
    """
    file_path = whatsapp_download_media(message_id, chat_jid)
    
    if file_path:
        return {
            "success": True,
            "message": "Media downloaded successfully",
            "file_path": file_path
        }
    else:
        return {
            "success": False,
            "message": "Failed to download media"
        }

if __name__ == "__main__":
    # Initialize and run the server
    mcp.run(transport='stdio')
