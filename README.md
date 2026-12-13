# WhatsApp MCP Server

## Set up on a Mac

### Homebrew

```bash
brew install HP2706/whatsapp/whatsapp-bridge
whatsapp-bridge setup-chatgpt
```

Scan the QR code in WhatsApp under **Linked Devices → Link a Device**. After pairing, quit and reopen ChatGPT desktop, then choose **Work → Plugins → WhatsApp Local → WhatsApp Bridge → Install**. The Homebrew formula includes the compiled bridge and its Python runtime for Apple Silicon. Use `whatsapp-bridge stop` before uninstalling it.

Run `whatsapp-bridge update` to upgrade through Homebrew and reload sync if
it is running. The linked device session and WhatsApp history live in
`~/Library/Application Support/WhatsApp Bridge` and carry over to the upgrade.

To package the command-line release, build the app and then run `./macos/build-cli.sh '/path/to/WhatsApp Bridge.app' /path/to/WhatsApp-Bridge-macOS-Apple-Silicon-cli.tar.gz`.

### Packaged app

1. Download the Apple Silicon ZIP from [GitHub Releases](https://github.com/HansPeter-tenfifty/whatsapp-mcp/releases), extract it, and move **WhatsApp Bridge.app** to Applications.
2. Open the app and click **Start Sync**, or run the setup command below in Terminal. Scan the QR code from WhatsApp’s **Linked Devices → Link a Device** menu.
3. If you used the app, click **Add to ChatGPT Work** after pairing. Quit and reopen ChatGPT desktop, then choose **Work → Plugins → WhatsApp Local → WhatsApp Bridge → Install**.

```bash
/bin/bash '/Applications/WhatsApp Bridge.app/Contents/Resources/Start WhatsApp.command' setup-chatgpt
```

The packaged app bundles the bridge, Python, and the MCP dependencies. It requires an Apple Silicon Mac with macOS 13 or later. Close the window after connecting, or use **Pause Sync** to stop the background job until you start it again.

To build the app and ZIP from this checkout, run `./macos/build-app.sh` on a Mac with Go, Apple’s build tools, `uv`, and a `uv`-managed Python 3.11 (`uv python install 3.11`). The build matches the build Mac’s architecture. The script extracts the ZIP and verifies the app’s signature before writing the release files. To build for direct distribution, set `WHATSAPP_MAC_SIGN_IDENTITY` to the Developer ID Application identity and `WHATSAPP_MAC_NOTARY_PROFILE` to a configured `notarytool` keychain profile. The script signs, notarizes, and checks the extracted app with Gatekeeper. Without those settings it produces a locally signed preview.

### Apple Messages on macOS 14 or later

In the Mac app, choose **Set Up** next to **Apple Messages**. With Homebrew, run
`whatsapp-bridge setup-imessage`. Approve **Allow Reading** in the Mac dialog
to let the local plugin read iMessage and SMS. Use `list_chats(type="imessage")`
for recent chats and `list_messages(type="imessage")` with a `chat_id` for
history or a `query` to search message text. The same tools use WhatsApp by
default. Their responses are returned to the assistant you use.

Use `list_chats(query="Johanne", type="imessage")` to find conversations by
name. Use `list_messages(person="Johanne", type="imessage")` for her latest
incoming messages. Both filters also work with `type="whatsapp"`. Use
`list_chats(limit=50)` to list the most recently active conversations.

If a Mac shows numbers or unknown contacts, run
`whatsapp-bridge setup-contact-names` and approve use of the local address
book. Your contacts must be synced to that Mac. To turn this feature off,
run `whatsapp-bridge disable-contact-names`.

If the desktop app can't read Messages, open **System Settings → Privacy &
Security → Full Disk Access** and grant access to the app that runs the plugin.
Choose access to Messages only if your version of macOS offers that option.
Quit and reopen the desktop app after changing its permissions.

For a new Homebrew installation that only uses Apple Messages, run
`whatsapp-bridge register-chatgpt` after setup and install the plugin in
**Work → Plugins → WhatsApp Local**. To stop Apple Messages reading, choose
**Turn Off** in the app or run `whatsapp-bridge disable-imessage`.

### Run from source

1. Open **Start WhatsApp.command** from this folder. The source checkout needs Go, the Xcode Command Line Tools, and `uv` for the first build.
2. On your phone, open **WhatsApp → Linked Devices → Link a Device** and scan the QR code. The window updates the code as WhatsApp rotates it.
3. When you see **WhatsApp is connected**, close the setup window. The macOS background job starts again after you sign in following a reboot.

From Terminal, the same setup is `./"Start WhatsApp.command"`. Open **Stop WhatsApp.command** to pause sync and keep it paused across restarts. Open **Start WhatsApp.command** again to resume with the existing pairing. Sync pauses while the Mac sleeps or is off. WhatsApp may catch up after reconnecting, but coverage during a gap is not guaranteed.

### ChatGPT Work on desktop

In the packaged app, pair WhatsApp and click **Add to ChatGPT Work**. Quit and reopen ChatGPT desktop, open **Work → Plugins**, select **WhatsApp Local**, then install **WhatsApp Bridge**. The plugin runs locally on the paired Mac. For a build from source, setup registers the **WhatsApp Local** marketplace if the Codex CLI is installed.

The tools include `list_chats`, `list_messages`, `search_contacts`, `get_message_context`, `download_media`, and sending tools. Keep the checkout in place so the background job and plugin can find it.

## Set up on Windows

Extract **WhatsApp-Bridge-Windows-x64.zip** to a folder you plan to keep. Open **WhatsApp Bridge.exe**, click **Start Sync**, and scan the code from WhatsApp’s **Linked Devices → Link a Device** menu. Keep the whole extracted folder together. The ZIP includes the bridge and its Python runtime.

After setup, Windows Task Scheduler starts the bridge when you sign in. Use **Pause Sync** in the app to stop it and disable startup until you resume. Closing the window keeps the task running. Chats and the paired session are stored in `%LOCALAPPDATA%\WhatsApp Bridge`.

## Connect Claude Desktop on Mac or Windows

Start the bridge app and pair WhatsApp first. In Claude Desktop, open **Settings → Desktop app → Extensions → Manage**. Under **Advanced settings**, choose **Install Extension** and select `WhatsApp-Bridge.mcpb`. Then look for **WhatsApp Bridge** under **+ → Connectors** in a chat. Existing workspace policies may control which desktop extensions can be installed.

The extension connects to the same bridge and database as the standalone app. If you also use ChatGPT, pair your WhatsApp account only once.

Build the Windows ZIP with `./windows/build-app.sh` and build the Claude extension with `./claude/build-extension.sh`. These commands are for release builders. Recipients use the generated ZIP or `.mcpb` and do not need the build tools.

This is a Model Context Protocol (MCP) server for WhatsApp.

With this you can search and read your personal Whatsapp messages (including images, videos, documents, and audio messages), search your contacts and send messages to either individuals or groups. You can also send media files including images, videos, documents, and audio messages.

It connects to your **personal WhatsApp account** directly via the Whatsapp web multidevice API (using the [whatsmeow](https://github.com/tulir/whatsmeow) library). All your messages are stored locally in a SQLite database and only sent to an LLM (such as Claude) when the agent accesses them through tools (which you control).

Here's an example of what you can do when it's connected to Claude.

![WhatsApp MCP](./example-use.png)

> To get updates on this and other projects I work on [enter your email here](https://docs.google.com/forms/d/1rTF9wMBTN0vPfzWuQa2BjfGKdKIpTbyeKxhPMcEzgyI/preview)

> *Caution:* as with many MCP servers, the WhatsApp MCP is subject to [the lethal trifecta](https://simonwillison.net/2025/Jun/16/the-lethal-trifecta/). This means that project injection could lead to private data exfiltration.

## Installation

### Prerequisites

- Go
- Python 3.6+
- Anthropic Claude Desktop app (or Cursor)
- UV (Python package manager), install with `curl -LsSf https://astral.sh/uv/install.sh | sh`
- FFmpeg (_optional_) - Only needed for audio messages. If you want to send audio files as playable WhatsApp voice messages, they must be in `.ogg` Opus format. With FFmpeg installed, the MCP server will automatically convert non-Opus audio files. Without FFmpeg, you can still send raw audio files using the `send_file` tool.

### Steps

1. **Clone this repository**

   ```bash
   git clone https://github.com/lharries/whatsapp-mcp.git
   cd whatsapp-mcp
   ```

2. **Run the WhatsApp bridge**

   Navigate to the whatsapp-bridge directory and run the Go application:

   ```bash
   cd whatsapp-bridge
   go run main.go
   ```

   The first time you run it, you will be prompted to scan a QR code. Scan the QR code with your WhatsApp mobile app to authenticate.

   After approximately 20 days, you will might need to re-authenticate.

3. **Connect to the MCP server**

   Copy the below json with the appropriate {{PATH}} values:

   ```json
   {
     "mcpServers": {
       "whatsapp": {
         "command": "{{PATH_TO_UV}}", // Run `which uv` and place the output here
         "args": [
           "--directory",
           "{{PATH_TO_SRC}}/whatsapp-mcp/whatsapp-mcp-server", // cd into the repo, run `pwd` and enter the output here + "/whatsapp-mcp-server"
           "run",
           "main.py"
         ]
       }
     }
   }
   ```

   For **Claude**, save this as `claude_desktop_config.json` in your Claude Desktop configuration directory at:

   ```
   ~/Library/Application Support/Claude/claude_desktop_config.json
   ```

   For **Cursor**, save this as `mcp.json` in your Cursor configuration directory at:

   ```
   ~/.cursor/mcp.json
   ```

4. **Restart Claude Desktop / Cursor**

   Open Claude Desktop and you should now see WhatsApp as an available integration.

   Or restart Cursor.

### Windows Compatibility

If you're running this project on Windows, be aware that `go-sqlite3` requires **CGO to be enabled** in order to compile and work properly. By default, **CGO is disabled on Windows**, so you need to explicitly enable it and have a C compiler installed.

#### Steps to get it working:

1. **Install a C compiler**  
   We recommend using [MSYS2](https://www.msys2.org/) to install a C compiler for Windows. After installing MSYS2, make sure to add the `ucrt64\bin` folder to your `PATH`.  
   → A step-by-step guide is available [here](https://code.visualstudio.com/docs/cpp/config-mingw).

2. **Enable CGO and run the app**

   ```bash
   cd whatsapp-bridge
   go env -w CGO_ENABLED=1
   go run main.go
   ```

Without this setup, you'll likely run into errors like:

> `Binary was compiled with 'CGO_ENABLED=0', go-sqlite3 requires cgo to work.`

## Architecture Overview

This application consists of two main components:

1. **Go WhatsApp Bridge** (`whatsapp-bridge/`): A Go application that connects to WhatsApp's web API, handles authentication via QR code, and stores message history in SQLite. It serves as the bridge between WhatsApp and the MCP server.

2. **Python MCP Server** (`whatsapp-mcp-server/`): A Python server implementing the Model Context Protocol (MCP), which provides standardized tools for Claude to interact with WhatsApp data and send/receive messages.

### Data Storage

- All message history is stored in a SQLite database within the `whatsapp-bridge/store/` directory
- The database maintains tables for chats and messages
- Messages are indexed for efficient searching and retrieval

## Usage

Once connected, you can interact with your WhatsApp contacts through Claude, leveraging Claude's AI capabilities in your WhatsApp conversations.

### MCP Tools

Claude can access the following tools to interact with WhatsApp:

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

### Media Handling Features

The MCP server supports both sending and receiving various media types:

#### Media Sending

You can send various media types to your WhatsApp contacts:

- **Images, Videos, Documents**: Use the `send_file` tool to share any supported media type.
- **Voice Messages**: Use the `send_audio_message` tool to send audio files as playable WhatsApp voice messages.
  - For optimal compatibility, audio files should be in `.ogg` Opus format.
  - With FFmpeg installed, the system will automatically convert other audio formats (MP3, WAV, etc.) to the required format.
  - Without FFmpeg, you can still send raw audio files using the `send_file` tool, but they won't appear as playable voice messages.

#### Media Downloading

By default, just the metadata of the media is stored in the local database. The message will indicate that media was sent. To access this media you need to use the download_media tool which takes the `message_id` and `chat_jid` (which are shown when printing messages containing the meda), this downloads the media and then returns the file path which can be then opened or passed to another tool.

## Technical Details

1. Claude sends requests to the Python MCP server
2. The MCP server queries the Go bridge for WhatsApp data or directly to the SQLite database
3. The Go accesses the WhatsApp API and keeps the SQLite database up to date
4. Data flows back through the chain to Claude
5. When sending messages, the request flows from Claude through the MCP server to the Go bridge and to WhatsApp

## Troubleshooting

- If you encounter permission issues when running uv, you may need to add it to your PATH or use the full path to the executable.
- Make sure both the Go application and the Python server are running for the integration to work properly.

### Authentication Issues

- **QR Code Not Displaying**: If the QR code doesn't appear, try restarting the authentication script. If issues persist, check if your terminal supports displaying QR codes.
- **WhatsApp Already Logged In**: If your session is already active, the Go bridge will automatically reconnect without showing a QR code.
- **Device Limit Reached**: WhatsApp limits the number of linked devices. If you reach this limit, you'll need to remove an existing device from WhatsApp on your phone (Settings > Linked Devices).
- **No Messages Loading**: After initial authentication, it can take several minutes for your message history to load, especially if you have many chats.
- **WhatsApp Out of Sync**: If your WhatsApp messages get out of sync with the bridge, delete both database files (`whatsapp-bridge/store/messages.db` and `whatsapp-bridge/store/whatsapp.db`) and restart the bridge to re-authenticate.

For additional Claude Desktop integration troubleshooting, see the [MCP documentation](https://modelcontextprotocol.io/quickstart/server#claude-for-desktop-integration-issues). The documentation includes helpful tips for checking logs and resolving common issues.
