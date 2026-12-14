# Personal Messages

Search your WhatsApp chats and send messages from **ChatGPT**, **Claude Desktop**, or both. You can also read iMessage and SMS on your Mac.

## Set up on a Mac

Use an Apple Silicon Mac (M1 or newer) and install [ChatGPT for Mac](https://chatgpt.com/download/) with access to Work, [Claude Desktop](https://claude.ai/download), or both. You only need to pair WhatsApp once.

### 1. Install Homebrew

Press **Command + Space**, type **Terminal**, and press **Return**. If you already use Homebrew, skip to step 2.

Paste the [Homebrew installer](https://brew.sh/) into Terminal and press **Return**.

```bash
/bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)"
```

Follow the prompts. When the installer finishes, run the commands it prints under **Next steps** to add Homebrew to your shell. Run the command below. You should see a version number.

```bash
brew --version
```

### 2. Install Personal Messages

In the same Terminal window, run these commands.

```bash
brew tap hanspeter-tenfifty/personal-messages
brew trust --formula hanspeter-tenfifty/personal-messages/personal-messages
brew install hanspeter-tenfifty/personal-messages/personal-messages
```

### 3. Start the bridge and pair your phone

```bash
personal-messages start
```

On your phone, open **WhatsApp → Linked Devices → Link a Device**. Scan the QR code in Terminal, click the **Open QR image** path, or run the displayed `open` command in another terminal tab. Each refresh replaces the PNG at the same path. If the code expires while the image is open, close it and run the command again. Wait for **WhatsApp is connected**. If you already paired this Mac, it reconnects automatically.

### 4. Connect your desktop app

Follow the instructions for the app you use. If you use both, complete both sections.

#### ChatGPT

1. Run the following command in Terminal.

   ```bash
   personal-messages register-chatgpt
   ```

2. Quit ChatGPT with **Command + Q** and reopen it.
3. Go to **Work → Plugins → Personal Messages Local → Personal Messages → Install**.

#### Claude Desktop

1. [Download the Personal Messages extension](https://github.com/HansPeter-tenfifty/personal-messages/releases/latest/download/Personal-Messages.mcpb). Leave the file as `Personal-Messages.mcpb`.
2. Open **Claude → Settings → Desktop app** and click **Manage** beside **Extensions**.
3. Open **Advanced settings → Install Extension**, select the downloaded file, and follow the prompts.
4. Open a new chat and check **+ → Connectors** for **Personal Messages**.

The extension uses your current Homebrew installation. [Claude’s extension guide](https://support.claude.com/en/articles/10949351-getting-started-with-local-mcp-servers-on-claude-desktop) covers older settings layouts and workspace restrictions.

### 5. Check that it works

Try this in a new ChatGPT Work chat or Claude Desktop chat.

> What were my five most recent WhatsApp chats?

You can close Terminal. WhatsApp sync continues in the background.

## Add iMessage and SMS (optional)

On macOS 14 or later, run this in Terminal and choose **Allow Reading**. If macOS asks to access Contacts, allow it to resolve sender names.

```bash
personal-messages setup-imessage
```

Open a new chat in ChatGPT or Claude and allow Contacts if macOS asks again. macOS can grant Contacts access separately to each app. You can still read Messages if you decline Contacts access.

> What did Alex send me on WhatsApp and iMessage? Show each app separately.

If a conversation has no name, the bridge can match it by phone number across apps. If several people match, use a full name or phone number including the country code.

**Only using Apple Messages in ChatGPT?** Complete steps 1 and 2, run `personal-messages setup-imessage`, then follow the ChatGPT instructions in step 4. You can skip pairing.

## Update an existing installation

If you installed from the previous `hp2706/whatsapp` tap, switch to the new tap once. Stop the service and unlink the old formula before installing the new one. Your pairing and history stay in the original data folder.

```bash
whatsapp-bridge stop
brew unlink whatsapp-bridge
brew tap hanspeter-tenfifty/personal-messages
brew trust --formula hanspeter-tenfifty/personal-messages/personal-messages
brew install hanspeter-tenfifty/personal-messages/personal-messages
personal-messages start
```

The commands `messages-bridge` and `whatsapp-bridge` also work with the new installation.

To refresh the desktop labels, run `personal-messages register-chatgpt` and restart ChatGPT, or install the updated Claude extension from step 4.

For future updates, run the following command.

```bash
brew update && personal-messages update
```

Open a new chat in the app you use. If you approved Messages before contact names were included, run `personal-messages setup-imessage` once more.

## Troubleshooting

| Problem | What to do |
| --- | --- |
| Personal Messages Local is missing | Run `personal-messages register-chatgpt`, then quit and reopen ChatGPT. |
| No WhatsApp messages yet | Run `personal-messages status`. If stopped, run `personal-messages start`. The first sync can take a few minutes. |
| macOS blocks Messages | In **System Settings → Privacy & Security → Full Disk Access**, allow the app running the plugin. Quit and reopen that app. |
| Names are missing | Check `personal-messages imessage-status`. If it says `needs-contact-approval`, run `personal-messages setup-imessage`. Check that Contacts are synced to this Mac. |

## Privacy and controls

WhatsApp sync runs in the background. The paired session and synced history stay in `~/Library/Application Support/WhatsApp Bridge`. The assistant receives the results of tool calls, which can include private messages and attachments. Review requests to send messages or share files.

Run `personal-messages stop` to pause WhatsApp sync or before uninstalling. Run `personal-messages disable-imessage` to turn off Apple Messages access. Apple Messages is read-only.

<details>
<summary>Other clients and developer setup</summary>

The [latest release](https://github.com/HansPeter-tenfifty/personal-messages/releases/latest) ships the Homebrew package for Apple Silicon. The package requires macOS 13 or later. [Homebrew](https://brew.sh/) recommends a supported macOS version for a fresh installation.

### Windows

Extract **Personal-Messages-Windows-x64.zip** to a folder you plan to keep. Open **Personal Messages.exe**, click **Start Sync**, and scan the code from WhatsApp’s **Linked Devices → Link a Device** menu. Keep the whole extracted folder together. The ZIP includes the bridge and its Python runtime.

After setup, Windows Task Scheduler starts the bridge when you sign in. Use **Pause Sync** in the app to stop it and disable startup until you resume. Closing the window keeps the task running. Chats and the paired session are stored in `%LOCALAPPDATA%\WhatsApp Bridge`.

### Connect Claude Desktop on Windows

Start the bridge app and pair WhatsApp first. In Claude Desktop, open **Settings → Desktop app → Extensions → Manage**. Under **Advanced settings**, choose **Install Extension** and select `Personal-Messages.mcpb`. Then look for **Personal Messages** under **+ → Connectors** in a chat. Existing workspace policies may control which desktop extensions can be installed.

The extension connects to the same bridge and database as the standalone app. If you also use ChatGPT, pair your WhatsApp account only once.

Build the Windows ZIP with `./windows/build-app.sh` and build the Claude extension with `./claude/build-extension.sh`. These commands are for release builders. Recipients use the generated ZIP or `.mcpb` and do not need the build tools.

### Run from source on macOS

Install Go, Xcode Command Line Tools, and `uv`. Open **Start WhatsApp.command** from this checkout and scan the QR code. Keep the checkout in place. Open **Stop WhatsApp.command** to pause sync. Apple Messages requires a packaged build.

### Build for macOS

Install Python with `uv python install 3.11`. Run `./macos/build-app.sh` to build the app and ZIP for the current architecture. For a notarized build, set `WHATSAPP_MAC_SIGN_IDENTITY` and `WHATSAPP_MAC_NOTARY_PROFILE`. Otherwise the build is locally signed.

```bash
./macos/build-cli.sh 'dist/Personal Messages.app' dist/Personal-Messages-macOS-Apple-Silicon-cli.tar.gz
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
