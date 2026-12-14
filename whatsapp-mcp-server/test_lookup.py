import asyncio
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

from mcp.server.fastmcp.exceptions import ToolError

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

    def test_get_chat_with_and_without_message_preview(self) -> None:
        jid = "4512345678@s.whatsapp.net"
        with sqlite3.connect(self.db) as db:
            db.execute("UPDATE chats SET last_message_time = '2026-12-02' WHERE jid = ?", (jid,))

        async def read_chat(include_last_message: bool) -> dict[str, Any]:
            result = await main.mcp.call_tool(
                "get_chat", {"chat_jid": jid, "include_last_message": include_last_message},
            )
            blocks = result[0] if isinstance(result, tuple) else result
            return json.loads(blocks[0].text)

        metadata = asyncio.run(read_chat(False))
        self.assertEqual(metadata["jid"], jid)
        self.assertIsNone(metadata["last_message"])
        self.assertIsNone(metadata["last_sender"])
        self.assertIsNone(metadata["last_is_from_me"])
        self.assertEqual(asyncio.run(read_chat(True))["last_message"], "reply")
        self.assertIsNone(whatsapp.get_chat("4512345678", include_last_message=False))

    def test_contact_chats_page_by_chat_and_include_bare_group_sender(self) -> None:
        jid = "4512345678@s.whatsapp.net"
        with sqlite3.connect(self.db) as db:
            db.executescript("""
                INSERT INTO chats VALUES ('group@g.us', 'Test group', '2026-12-03');
                INSERT INTO messages VALUES
                    ('c', 'group@g.us', '4512345678', 'incoming', '2026-12-02', 0, NULL),
                    ('d', 'group@g.us', 'someone-else', 'latest', '2026-12-03', 0, NULL);
            """)

        first, second = [whatsapp.get_contact_chats(jid, limit=1, page=page) for page in (0, 1)]
        self.assertEqual([(chat.jid, chat.last_message) for chat in first], [("group@g.us", "latest")])
        self.assertEqual([chat.jid for chat in second], [jid])
        self.assertEqual(whatsapp.get_contact_chats(jid, limit=1, page=2), [])

    def test_direct_chat_requires_exact_phone_or_verified_linked_id(self) -> None:
        jid = "4512345678@s.whatsapp.net"
        self.assertEqual(whatsapp.get_direct_chat_by_contact("+45 12 34 56 78").jid, jid)
        for unknown in ("", "123", "nonnumeric"):
            with self.subTest(phone=unknown):
                self.assertIsNone(whatsapp.get_direct_chat_by_contact(unknown))

        with sqlite3.connect(self.db) as db:
            db.execute("INSERT INTO chats VALUES ('9990000@lid', 'Test contact', NULL)")
        self.assertIsNone(whatsapp.get_direct_chat_by_contact("9990000"))
        with sqlite3.connect(self.root / "whatsapp.db") as db:
            db.executescript("""
                CREATE TABLE whatsmeow_lid_map(lid TEXT, pn TEXT);
                INSERT INTO whatsmeow_lid_map VALUES ('9990000', '4522222222');
            """)
        self.assertEqual(whatsapp.get_direct_chat_by_contact("+45 22 22 22 22").jid, "9990000@lid")

    def test_tool_input_bounds(self) -> None:
        for tool, args, field in (
            ("list_chats", {"sort_by": "reverse"}, "sort_by"),
            ("list_chats", {"limit": -1}, "limit"),
            ("list_messages", {"page": 2**63}, "page"),
            ("list_messages", {"context_before": -1}, "context_before"),
            ("get_contact_chats", {"jid": "test", "limit": 0}, "limit"),
            ("get_message_context", {"message_id": "a", "after": -1}, "after"),
        ):
            with self.subTest(tool=tool, field=field):
                with self.assertRaisesRegex(ToolError, field):
                    asyncio.run(main.mcp.call_tool(tool, args))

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


class IMessageContactsTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        self.enterContext(patch.object(imessage, "CONSENT", root / "imessage-enabled"))
        self.enterContext(patch.object(imessage, "CONTACT_NAMES", root / "contact-names-enabled"))
        self.enterContext(patch.object(imessage, "available", return_value=True))
        imessage.CONSENT.touch()
        imessage.request_native_contacts.cache_clear()
        self.addCleanup(imessage.request_native_contacts.cache_clear)

    def test_setup_requests_native_access_after_previous_bridge_consent(self) -> None:
        imessage.CONTACT_NAMES.touch()
        with (
            patch.object(imessage.platform, "mac_ver", return_value=("26.0", ("", "", ""), "")),
            patch.object(imessage, "request_native_contacts", return_value=False) as request,
            redirect_stdout(io.StringIO()) as output,
        ):
            imessage.main("enable")
        request.assert_called_once_with()
        self.assertIn("Native Contacts access was not confirmed", output.getvalue())
        self.assertTrue(imessage.CONSENT.is_file())

    @unittest.skipUnless(sys.platform == "darwin", "Native Contacts requires macOS")
    def test_native_probe_uses_tty_without_addressbook_fallback(self) -> None:
        def helper(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            self.assertEqual(args[1:3], ["nickname", "--local"])
            self.assertTrue(os.isatty(kwargs["stdin"].fileno()))
            self.assertNotIn("IMSG_CONTACTS_SOURCE", kwargs["env"])
            return subprocess.CompletedProcess(args, 0, '{"contacts_unavailable": false, "found": false}', "")

        with (
            patch.dict(os.environ, {"IMSG_CONTACTS_SOURCE": "addressbook"}, clear=True),
            patch.object(imessage.subprocess, "run", side_effect=helper) as run,
        ):
            self.assertTrue(imessage.request_native_contacts())
            self.assertTrue(imessage.request_native_contacts())
        self.assertEqual(run.call_count, 1)

    def test_desktop_request_is_optional_and_reads_continue_if_access_is_unavailable(self) -> None:
        with (
            patch.object(imessage, "request_native_contacts", return_value=False) as request,
            patch.object(imessage, "read", return_value=[{"id": 100}]) as read,
        ):
            self.assertEqual(imessage.list_chats(1)[0]["chat_id"], 100)
            request.assert_not_called()
            imessage.CONTACT_NAMES.touch()
            self.assertEqual(imessage.list_chats(1)[0]["chat_id"], 100)
        request.assert_called_once_with()
        self.assertEqual(read.call_count, 2)

    def test_disabled_names_stay_out_of_results_after_native_access(self) -> None:
        response = '{"id": 100, "sender_name": "Example", "contact_name": "Example", "text": "test"}'
        with patch.object(
            imessage.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, response, ""),
        ) as run:
            imessage.read("history", "--chat-id", "100")
            self.assertIn("--no-contacts", run.call_args.args[0])
            self.assertEqual(run.call_args.kwargs["stdin"], subprocess.DEVNULL)
            rows = imessage.read("search", "--query=test")
            self.assertEqual(rows, [{"id": 100, "text": "test"}])

    def test_danish_national_number_resolves_chat_and_incoming_sender(self) -> None:
        self.assertIn("12 34 56 78", imessage.danish_contact_candidates("+45 12 34 56 78"))
        self.assertEqual(imessage.danish_contact_candidates("+1 45 12 34 56 78"), ())
        self.assertEqual(imessage.danish_contact_candidates("12 34 56 78"), ())
        self.assertEqual(
            imessage.danish_contact_candidates("004512345678"),
            imessage.danish_contact_candidates("+4512345678"),
        )
        self.assertEqual(imessage.danish_contact_candidates("+4700000000"), ())
        imessage.CONTACT_NAMES.touch()

        def helper(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            self.assertEqual(args[1:3], ["nickname", "--local"])
            name = "Test contact" if "--address=12 34 56 78" in args else ""
            return subprocess.CompletedProcess(
                args, 0, json.dumps({"local_contact_name": name, "contacts_unavailable": False}), "",
            )

        chats = [{"id": 42, "identifier": "+4512345678", "is_group": False}]
        messages = [{"chat_id": 42, "sender": "+4512345678", "is_from_me": False, "text": "test"}]
        with (
            patch.object(imessage, "request_native_contacts", return_value=True),
            patch.object(imessage, "read", side_effect=[chats, messages]),
            patch.object(imessage.subprocess, "run", side_effect=helper),
        ):
            self.assertEqual(imessage.list_chats(1)[0]["name"], "Test contact")
            self.assertEqual(
                imessage.list_messages(query=None, chat_id=42, after=None, before=None, limit=1)[0]["sender"],
                "Test contact",
            )

    def test_sms_labels_survive_without_contact_names(self) -> None:
        for label in ("MM Sports", "ninito.com", "WorkOS"):
            row = {"identifier": label, "sender": label, "chat_identifier": label}
            self.assertEqual(imessage.chat_name(row), label)
            self.assertEqual(imessage.message_summary(row)["sender"], label)
            self.assertEqual(imessage.chat_name({**row, "contact_name": "Saved"}), "Saved")
            self.assertEqual(imessage.chat_name({**row, "is_group": True}), "Unnamed group")
            self.assertEqual(imessage.message_summary({**row, "is_from_me": True})["sender"], "You")
        for handle in ("+4512345678", "12345", "a@b.dk", "a\nb", ""):
            self.assertEqual(imessage.chat_name({"identifier": handle}), "Unknown contact")
            self.assertEqual(imessage.message_summary({"sender": handle})["sender"], "Unknown sender")

    def test_incomplete_lookup_does_not_hide_other_contacts(self) -> None:
        imessage.CONTACT_NAMES.touch()
        rows = [{"identifier": number} for number in ("+4512345678", "+4587654321", "+4587654321")]

        def helper(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            if args[3] == "--address=12345678":
                raise subprocess.TimeoutExpired(args[0], 1)
            name = {"--address=12 34 56 78": "Partial", "--address=87 65 43 21": "Complete"}.get(args[3])
            return subprocess.CompletedProcess(args, 0, json.dumps({"local_contact_name": name}), "")

        with patch.object(imessage.subprocess, "run", side_effect=helper) as run:
            imessage.fill_danish_contact_names(rows)
        self.assertEqual([imessage.chat_name(row) for row in rows], ["Unknown contact", "Complete", "Complete"])
        self.assertEqual(run.call_count, 2 + len(imessage.danish_contact_candidates("+4587654321")))

    def test_danish_variants_do_not_guess_between_contacts_or_replace_names(self) -> None:
        imessage.CONTACT_NAMES.touch()
        rows = [
            {"id": 42, "identifier": "+4512345678"},
            {"id": 43, "identifier": "+4587654321", "contact_name": "Already matched"},
            {"id": 44, "identifier": "+4512345678", "is_group": True},
            {"id": 45, "identifier": "+4712345678"},
        ]
        names = {"--address=12 34 56 78": "First", "--address=12345678": "Second"}

        def helper(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
            data = {"local_contact_name": names.get(args[3], ""), "contacts_unavailable": False}
            return subprocess.CompletedProcess(args, 0, json.dumps(data), "")

        with patch.object(imessage.subprocess, "run", side_effect=helper) as run:
            imessage.fill_danish_contact_names(rows)
        self.assertEqual(run.call_count, 2)
        self.assertEqual([imessage.chat_name(row) for row in rows], [
            "Unknown contact", "Already matched", "Unnamed group", "Unknown contact",
        ])

        imessage.CONTACT_NAMES.unlink()
        with patch.object(imessage.subprocess, "run") as run:
            imessage.fill_danish_contact_names(rows)
        run.assert_not_called()
