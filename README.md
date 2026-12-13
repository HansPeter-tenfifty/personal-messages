# WhatsApp Bridge

Search WhatsApp from ChatGPT on your Mac. You can also read iMessage and SMS, search both apps by name, and send WhatsApp messages.

## Set up on a Mac

You need an Apple Silicon Mac (M1 or newer), macOS 13 or later, [Homebrew](https://brew.sh/), and the ChatGPT desktop app with Work.

**1. Open Terminal and paste both lines.**

```bash
brew install HP2706/whatsapp/whatsapp-bridge
whatsapp-bridge setup-chatgpt
```

**2. Scan the QR code.** On your phone, open WhatsApp → Linked Devices → Link a Device. Scan the code in Terminal and wait for setup to finish. If WhatsApp is already paired, it reconnects automatically.

**3. Install the plugin.** Quit and reopen ChatGPT. Go to **Work → Plugins → WhatsApp Local → WhatsApp Bridge → Install**.

Open a new Work chat and try asking:

> What were my five most recent WhatsApp chats?

## Add iMessage and SMS (optional)

On macOS 14 or later, run this in Terminal and choose **Allow Reading** to enable Messages and contact names.

```bash
whatsapp-bridge setup-imessage
```

Open a new Work chat and try asking:

> What did Alex send me on WhatsApp and iMessage? Show each app separately.

If a conversation has no name, the bridge can match it by phone number across apps. If several people match, use a full name or phone number including the country code.

**Only using Apple Messages?** Run the Homebrew install command, then `whatsapp-bridge setup-imessage` and `whatsapp-bridge register-chatgpt`. Follow step 3 above. You can skip the QR code.

## Update an existing installation

```bash
brew update && whatsapp-bridge update
```

Open a new Work chat. Your pairing and synced history carry over. If you approved Messages before contact names were included, run `whatsapp-bridge setup-imessage` once more.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| WhatsApp Local is missing | Run `whatsapp-bridge register-chatgpt`, then quit and reopen ChatGPT. |
| No WhatsApp messages yet | Run `whatsapp-bridge status`. If stopped, run `whatsapp-bridge start`. The first sync can take a few minutes. |
| macOS blocks Messages | In **System Settings → Privacy & Security → Full Disk Access**, allow the app running the plugin. Quit and reopen that app. |
| Names are missing | Check `whatsapp-bridge imessage-status`. If it says `needs-contact-approval`, run `whatsapp-bridge setup-imessage`. Check that Contacts are synced to this Mac. |

## Privacy and controls

WhatsApp sync runs in the background. The paired session and synced history stay in `~/Library/Application Support/WhatsApp Bridge`. The assistant receives the results of tool calls, which can include private messages and attachments. Review requests to send messages or share files.

Run `whatsapp-bridge stop` to pause WhatsApp sync or before uninstalling. Run `whatsapp-bridge disable-imessage` to turn off Apple Messages access. Apple Messages is read-only.

<details>
<summary>Other clients and developer setup</summary>

The [latest release](https://github.com/HansPeter-tenfifty/whatsapp-mcp/releases/latest) ships the Homebrew package for Apple Silicon. The options below require separate builds.

### Windows

Extract **WhatsApp-Bridge-Windows-x64.zip** to a folder you plan to keep. Open **WhatsApp Bridge.exe**, click **Start Sync**, and scan the code from WhatsApp’s **Linked Devices → Link a Device** menu. Keep the whole extracted folder together. The ZIP includes the bridge and its Python runtime.

After setup, Windows Task Scheduler starts the bridge when you sign in. Use **Pause Sync** in the app to stop it and disable startup until you resume. Closing the window keeps the task running. Chats and the paired session are stored in `%LOCALAPPDATA%\WhatsApp Bridge`.

### Connect Claude Desktop on Mac or Windows

Start the bridge app and pair WhatsApp first. In Claude Desktop, open **Settings → Desktop app → Extensions → Manage**. Under **Advanced settings**, choose **Install Extension** and select `WhatsApp-Bridge.mcpb`. Then look for **WhatsApp Bridge** under **+ → Connectors** in a chat. Existing workspace policies may control which desktop extensions can be installed.

The extension connects to the same bridge and database as the standalone app. If you also use ChatGPT, pair your WhatsApp account only once.

Build the Windows ZIP with `./windows/build-app.sh` and build the Claude extension with `./claude/build-extension.sh`. These commands are for release builders. Recipients use the generated ZIP or `.mcpb` and do not need the build tools.

### Run from source on macOS

Install Go, Xcode Command Line Tools, and `uv`. Open **Start WhatsApp.command** from this checkout and scan the QR code. Keep the checkout in place. Open **Stop WhatsApp.command** to pause sync. Apple Messages requires a packaged build.

### Build for macOS

Install Python with `uv python install 3.11`. Run `./macos/build-app.sh` to build the app and ZIP for the current architecture. For a notarized build, set `WHATSAPP_MAC_SIGN_IDENTITY` and `WHATSAPP_MAC_NOTARY_PROFILE`. Otherwise the build is locally signed.

```bash
./macos/build-cli.sh 'dist/WhatsApp Bridge.app' dist/WhatsApp-Bridge-macOS-Apple-Silicon-cli.tar.gz
```

### MCP Tools

Use `list_chats` and `list_messages` with `type="whatsapp"` (default) or `type="imessage"`. The other tools are for WhatsApp.

- **search_contacts**: Search for contacts by name or phone number
- **list_messages**: Retrieve messages with optional filters and context
- **list_chats**: List available chats with metadata
- **get_chat**: Get information about a specific chat
- **get_direct_chat_by_contact**: Find a direct chat with a specific contact
- **get_contact_chats**: List all chats involving a specific contact
- **get_last_interaction**: Get the most recent message with a contact
- **get_message_context**: Retrieve context around a specific message
- **send_message**: Send a WhatsApp message to a specified phone number or group JID
- **send_file**: Send a file (image, video, raw audio, document) to a specified recipient
- **send_audio_message**: Send an audio file as a WhatsApp voice message (requires the file to be an .ogg opus file or ffmpeg must be installed)
- **download_media**: Download media from a WhatsApp message and get the local file path

For incoming messages, use `list_messages(person="Alex", type="imessage")` or change the service to `"whatsapp"`. Both accept a full phone number as `person`. Apple Messages also accepts `sender_phone_number`. WhatsApp sender results include `id` and `chat_jid` for text and media. Use both identifiers with `download_media` for attachments.

</details>
