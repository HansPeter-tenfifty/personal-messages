import asyncio
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from typing import Any
from unittest.mock import patch

import imessage
import main
import whatsapp


class LookupTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.db = self.root / "messages.db"
        self.enterContext(patch.object(whatsapp, "MESSAGES_DB_PATH", str(self.db)))
        self.enterContext(patch.object(imessage, "CONTACT_NAMES", self.root / "approval"))
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                CREATE TABLE chats(jid, name, last_message_time);
                CREATE TABLE messages(id, chat_jid, sender, content, timestamp, is_from_me, media_type);
                INSERT INTO chats VALUES ('4512345678@s.whatsapp.net','4512345678',NULL);
                INSERT INTO messages VALUES
                    ('a','4512345678@s.whatsapp.net','4512345678','hello','2026-12-01',0,NULL),
                    ('b','4512345678@s.whatsapp.net','4512345678','reply','2026-12-02',1,NULL);
            """)
        with closing(sqlite3.connect(self.root / "whatsapp.db")) as db:
            db.executescript("""
                CREATE TABLE whatsmeow_contacts(their_jid,our_jid,full_name,first_name,business_name,push_name);
                INSERT INTO whatsmeow_contacts VALUES
                    ('4512345678@s.whatsapp.net','me','Johanne Lyngsøe',NULL,NULL,NULL);
            """)
        self.chats: list[dict[str, Any]] = [
            {"id": 1, "identifier": "+4512345678", "display_name": ""},
            {"id": 2, "is_group": True, "display_name": "Family", "participants": ["4512345678", "+4599999999"]},
        ]
        self.enterContext(patch.object(imessage, "read", side_effect=self.read))

    def read(self, command: str, *args: str) -> list[dict[str, Any]]:
        if command == "chats":
            return self.chats
        self.assertEqual(command, "history")
        chat = int(args[args.index("--chat-id") + 1])
        self.assertEqual(args[args.index("--participants") + 1], "+4512345678" if chat == 1 else "4512345678")
        return [
            {"chat_id": chat, "sender": "+4512345678", "text": "received", "created_at": f"2026-12-0{chat}"},
            {"sender": "+4599999999", "text": "someone else"},
            {"sender": "+4512345678", "is_from_me": True, "text": "reply"},
        ]

    def test_cross_service_text_only(self) -> None:
        jid = "4512345678@s.whatsapp.net"
        self.assertEqual(main.search_contacts("Johanne")[0]["phone_number"], "4512345678")
        self.assertEqual(main.list_chats(query="Johanne", include_last_message=False)[0].chat_jid, jid)
        messages = main.list_messages(type="whatsapp", person="Johanne")
        self.assertEqual([(m["id"], m["chat_jid"], m["content"]) for m in messages], [("a", jid, "hello")])
        self.assertEqual(main.list_chats(type="imessage", query="Johanne")[0]["name"], "Johanne Lyngsøe")
        apple = main.list_messages(type="imessage", person="Johanne")
        self.assertEqual([(m["chat_id"], m["sender"]) for m in apple], [(2, "Johanne Lyngsøe"), (1, "Johanne Lyngsøe")])

    def test_phone_without_whatsapp(self) -> None:
        with patch.object(whatsapp, "MESSAGES_DB_PATH", str(self.root / "absent.db")):
            phone = "+45 12 34 56 78"
            self.assertEqual(main.list_chats(type="imessage", query=phone)[0]["chat_id"], 1)
            self.assertEqual(main.list_messages(type="imessage", person=phone, limit=1, page=1)[0]["chat_id"], 1)
            self.chats.pop(0)
            self.assertEqual(main.list_messages(type="imessage", sender_phone_number=phone)[0]["chat_id"], 2)
            with self.assertRaises(ValueError):
                main.list_messages(type="imessage", person="Johanne", sender_phone_number=phone)

    def test_ambiguity_before_reading_history(self) -> None:
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("INSERT INTO chats VALUES ('4599999999@s.whatsapp.net','Johanne Jensen',NULL);")
        for service in ("whatsapp", "imessage"):
            with self.assertRaisesRegex(ValueError, "Multiple"):
                main.list_messages(type=service, person="Johanne", limit=1)
            self.assertTrue(main.list_messages(type=service, person="Johanne Lyngsøe"))

    def test_approval_and_unresolved_names(self) -> None:
        with self.assertRaisesRegex(ValueError, "disabled"):
            main.list_messages(type="imessage", person="Missing")
        imessage.CONTACT_NAMES.touch()
        with self.assertRaisesRegex(ValueError, "returned no direct contact names"):
            main.list_chats(type="imessage", query="Missing")

    def test_linked_id_needs_verified_mapping(self) -> None:
        with closing(sqlite3.connect(self.db)) as db:
            db.executescript("""
                INSERT INTO chats VALUES ('8812345678@lid','Johanne Lyngsøe',NULL);
                INSERT INTO messages VALUES
                    ('c','8812345678@lid','8812345678','linked','2026-12-03',0,NULL);
            """)
        contacts = main.search_contacts("Johanne")
        self.assertEqual(len(contacts), 2)
        self.assertIsNone(next(c for c in contacts if c["jid"].endswith("@lid"))["phone_number"])
        for service in ("whatsapp", "imessage"):
            with self.assertRaisesRegex(ValueError, "Multiple"):
                main.list_messages(type=service, person="Johanne")
        with closing(sqlite3.connect(self.root / "whatsapp.db")) as db:
            db.executescript("""
                CREATE TABLE whatsmeow_lid_map(lid TEXT, pn TEXT);
                INSERT INTO whatsmeow_lid_map VALUES ('8812345678','4512345678');
            """)
        self.assertEqual(len(main.search_contacts("Johanne")), 1)
        self.assertEqual([m["id"] for m in main.list_messages(person="Johanne")], ["c", "a"])
        self.assertEqual([m["id"] for m in main.list_messages(person="+45 12345678")], ["c", "a"])
        self.assertTrue(main.list_messages(type="imessage", person="Johanne"))

    def test_native_apple_name_and_cross_service_conflict(self) -> None:
        self.chats.append({"id": 3, "identifier": "+4599999999", "contact_name": "Johanne Jensen"})
        with self.assertRaisesRegex(ValueError, "Multiple"):
            main.list_messages(type="imessage", person="Johanne")
        with patch.object(whatsapp, "MESSAGES_DB_PATH", str(self.root / "absent.db")):
            self.assertEqual(main.list_chats(type="imessage", query="Johanne")[0]["chat_id"], 3)

    def test_mcp_empty_pages_have_visible_content(self) -> None:
        cases: list[tuple[str, dict[str, Any], str]] = [
            ("search_contacts", {"query": "missing"}, "contacts"),
            ("list_chats", {"query": "missing"}, "chats"),
            ("get_contact_chats", {"jid": "missing"}, "chats"),
            ("list_messages", {"person": "Johanne", "page": 10}, "messages"),
            ("list_messages", {"type": "imessage", "person": "Johanne", "page": 10}, "messages"),
            ("list_chats", {"type": "imessage", "query": "Johanne", "page": 10}, "chats"),
            ("list_messages", {"query": "missing"}, "messages"),
            ("list_messages", {"query": "hello", "include_context": False}, "hello"),
        ]
        for tool, params, expected in cases:
            with self.subTest(tool=tool, params=params):
                result = asyncio.run(main.mcp.call_tool(tool, params))
                blocks = result[0] if isinstance(result, tuple) else result
                self.assertIn(expected, blocks[0].text)
                if isinstance(result, tuple) and isinstance(result[1]["result"], list):
                    self.assertEqual(result[1]["result"], [])
