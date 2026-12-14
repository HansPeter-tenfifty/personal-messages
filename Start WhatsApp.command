#!/bin/bash
set -euo pipefail
umask 077

root="${WHATSAPP_INSTALL_ROOT:-$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)}"
bridge="$root/whatsapp-bridge"
server="$root/whatsapp-mcp-server"
data_dir="$HOME/Library/Application Support/WhatsApp Bridge"
working_dir="$bridge"
if [[ -x "$root/python/bin/python3" ]]; then
    working_dir="$data_dir"
fi
label=com.tenfifty.whatsapp-mcp.bridge
domain="gui/$(id -u)"
job="$domain/$label"
plist="$HOME/Library/LaunchAgents/$label.plist"
export PATH="$HOME/.local/bin:/opt/homebrew/bin:/opt/homebrew/opt/go@1.24/bin:/usr/local/bin:$PATH"

is_loaded() {
    launchctl print "$job" >/dev/null 2>&1
}

is_connected() {
    /usr/bin/curl -fsS --max-time 1 http://127.0.0.1:8080/api/status >/dev/null 2>&1
}

unload_service() {
    if ! is_loaded; then
        return
    fi
    launchctl bootout "$job"
    for ((attempt=0; attempt<40; attempt++)); do
        if ! is_loaded; then
            return
        fi
        sleep 0.25
    done
    echo 'The WhatsApp background job did not stop in time.' >&2
    return 1
}

install_runtime() {
    mkdir -p "$working_dir/store" "$data_dir" "$(dirname "$plist")"
    chmod 700 "$working_dir/store" "$data_dir"
    if [[ "$working_dir" == "$data_dir" ]]; then
        printf '#!/bin/bash\nexport WHATSAPP_MESSAGES_DB=%q\nexec %q -B %q\n' \
            "$data_dir/store/messages.db" "$root/python/bin/python3" "$server/main.py" > "$data_dir/mcp"
        chmod 700 "$data_dir/mcp"
        return
    fi
    for dependency in go uv; do
        if ! command -v "$dependency" >/dev/null; then
            echo "Install $dependency first, then reopen Start WhatsApp.command." >&2
            exit 1
        fi
    done
    (cd "$bridge" && GOMAXPROCS=2 go build -p 2 -o whatsapp-bridge.updated .)
    mv -f "$bridge/whatsapp-bridge.updated" "$bridge/whatsapp-bridge"
    (cd "$server" && uv sync --locked)
    printf '#!/bin/bash\ncd %q && exec .venv/bin/python main.py\n' "$server" > "$data_dir/mcp"
    chmod 700 "$data_dir/mcp"
    if command -v codex >/dev/null; then
        if ! codex plugin marketplace add "$root" >/dev/null; then
            echo 'Bridge installed. To add the optional desktop plugin, register this folder as a local marketplace.' >&2
        fi
    fi
}

install_service() {
    local next_plist
    next_plist="$plist.new"
    /usr/bin/plutil -create xml1 "$next_plist"
    /usr/bin/plutil -insert Label -string "$label" "$next_plist"
    /usr/bin/plutil -insert ProgramArguments -json '[]' "$next_plist"
    /usr/bin/plutil -insert ProgramArguments.0 -string "$bridge/whatsapp-bridge" "$next_plist"
    /usr/bin/plutil -insert WorkingDirectory -string "$working_dir" "$next_plist"
    /usr/bin/plutil -insert RunAtLoad -bool YES "$next_plist"
    /usr/bin/plutil -insert KeepAlive -bool YES "$next_plist"
    /usr/bin/plutil -insert ThrottleInterval -integer 30 "$next_plist"
    /usr/bin/plutil -insert Umask -integer 63 "$next_plist"
    /usr/bin/plutil -insert StandardOutPath -string /dev/null "$next_plist"
    /usr/bin/plutil -insert StandardErrorPath -string /dev/null "$next_plist"
    /usr/bin/plutil -lint -s "$next_plist"
    unload_service
    mv -f "$next_plist" "$plist"
}

show_pairing_image_path() {
    local LC_ALL=C path="$1" uri='file://' byte value escaped index
    if [[ -t 1 ]]; then
        for ((index=0; index<${#path}; index++)); do
            byte="${path:index:1}"
            case "$byte" in
                [a-zA-Z0-9._~/-]) uri+="$byte" ;;
                *)
                    printf -v value '%d' "'$byte"
                    printf -v escaped '%%%02X' "$((value & 255))"
                    uri+="$escaped"
                    ;;
            esac
        done
        printf 'Open QR image: \033]8;;%s\033\\%s\033]8;;\033\\\n' "$uri" "$path"
    else
        printf 'Open QR image: %s\n' "$path"
    fi
    printf 'Run in another terminal tab:\n'
    if [[ "$path" == "$data_dir/store/pairing-qr.png" ]]; then
        printf '%s\n' 'open "$HOME/Library/Application Support/WhatsApp Bridge/store/pairing-qr.png"'
    else
        printf 'open %q\n' "$path"
    fi
}

show_pairing() {
    local qr_display="$working_dir/store/pairing-display.txt"
    local qr_image="$working_dir/store/pairing-qr.png"
    local last_revision='' revision
    for ((attempt=0; attempt<150; attempt++)); do
        if is_connected; then
            printf '\033[2J\033[HWhatsApp is connected. You can close this window.\n'
            return
        fi
        if [[ -s "$qr_display" ]]; then
            revision=$(/usr/bin/stat -f '%i' "$qr_display" 2>/dev/null || true)
            if [[ "$revision" != "$last_revision" ]]; then
                printf '\033[2J\033[HOn your phone, open WhatsApp → Linked Devices → Link a Device.\nScan the current QR code. It refreshes automatically.\n\n'
                cat "$qr_display" 2>/dev/null || true
                if [[ -s "$qr_image" ]]; then
                    printf '\n'
                    show_pairing_image_path "$qr_image"
                fi
                last_revision="$revision"
            fi
        elif [[ -n "$last_revision" ]]; then
            printf '\033[2J\033[HWaiting for a fresh WhatsApp QR code…\n'
            last_revision=''
        fi
        sleep 1
    done
    echo 'Still waiting for WhatsApp. Reopen Start WhatsApp.command to check again.' >&2
    return 1
}

register_chatgpt() {
    local source="$root" python="$root/python/bin/python3"
    if [[ -x "$python" ]]; then
        install_runtime
        source="$data_dir/marketplace"
        mkdir -p "$source/.agents/plugins" "$source/plugins/whatsapp-bridge"
        cp "$root/.agents/plugins/marketplace.json" "$source/.agents/plugins/"
        cp "$root/plugins/whatsapp-bridge/"{plugin.json,mcp.json,start-mcp.sh} "$source/plugins/whatsapp-bridge/"
    elif [[ ! -x "$data_dir/mcp" ]]; then
        echo 'Run setup before adding the ChatGPT Work plugin.' >&2
        return 1
    fi

    local chatgpt_app chatgpt_cli current marketplaces
    for chatgpt_app in /Applications/ChatGPT.app "$HOME/Applications/ChatGPT.app"; do
        chatgpt_cli="$chatgpt_app/Contents/Resources/codex-cli/bin/codex"
        if [[ ! -x "$chatgpt_cli" ]]; then
            continue
        fi
        if [[ -x "$python" ]]; then
            marketplaces=$("$chatgpt_cli" plugin marketplace list --json)
            current=$(printf '%s' "$marketplaces" | "$python" -B -c '
import json, sys
for marketplace in json.load(sys.stdin)["marketplaces"]:
    if marketplace["name"] == "whatsapp-local":
        print(marketplace["root"])
        break
')
            source=$(cd "$source" && pwd -P)
            if [[ "$current" == "$source" ]]; then
                return
            fi
            if [[ -n "$current" ]]; then
                "$chatgpt_cli" plugin marketplace remove whatsapp-local
            fi
            if ! "$chatgpt_cli" plugin marketplace add "$source"; then
                if [[ -n "$current" && -d "$current" ]]; then
                    "$chatgpt_cli" plugin marketplace add "$current" || true
                fi
                return 1
            fi
        else
            "$chatgpt_cli" plugin marketplace add "$source"
        fi
        return
    done
    echo 'Install or update the ChatGPT desktop app in Applications, then try again.' >&2
    return 1
}

update_homebrew() {
    local formula=hanspeter-tenfifty/personal-messages/personal-messages prefix
    prefix=$(brew --prefix "$formula" 2>/dev/null || true)
    if [[ -z "$prefix" || "$root" != "$prefix/libexec" ]]; then
        echo 'Use the Homebrew installation to run an in-place update.' >&2
        return 1
    fi

    HOMEBREW_NO_INSTALL_CLEANUP=1 brew upgrade "$formula"
    if is_loaded; then
        unload_service
        launchctl bootstrap "$domain" "$plist"
    fi
    echo 'Update complete. Open a new desktop chat to load the updated tools.'
}

case "${1:-start}" in
    start|install|setup-chatgpt)
        installed_program=$(/usr/bin/plutil -extract ProgramArguments.0 raw -o - "$plist" 2>/dev/null || true)
        if [[ "${1:-}" == install || "$installed_program" != "$bridge/whatsapp-bridge" || ! -x "$data_dir/mcp" ]]; then
            install_runtime
            install_service
        fi
        launchctl enable "$job"
        if ! is_loaded; then
            launchctl bootstrap "$domain" "$plist"
        fi
        if [[ "${2:-}" != --background ]]; then
            echo 'Connecting to WhatsApp…'
            show_pairing
        fi
        if [[ "${1:-}" == setup-chatgpt ]]; then
            register_chatgpt
            echo 'Quit and reopen ChatGPT desktop. Open Work → Plugins → Personal Messages Local, then install Personal Messages.'
        fi
        ;;
    stop)
        launchctl disable "$job"
        unload_service
        echo 'WhatsApp sync stopped. Open Start WhatsApp.command to resume.'
        ;;
    status)
        if ! is_loaded; then
            echo 'WhatsApp sync is stopped.'
        elif is_connected; then
            echo 'WhatsApp sync is connected and running in the background.'
        else
            echo 'WhatsApp sync is running and waiting for a connection.'
        fi
        ;;
    state)
        installed_program=$(/usr/bin/plutil -extract ProgramArguments.0 raw -o - "$plist" 2>/dev/null || true)
        if [[ "$installed_program" != "$bridge/whatsapp-bridge" ]] || ! is_loaded; then
            echo paused
        elif is_connected; then
            echo connected
        else
            echo connecting
        fi
        ;;
    setup-imessage|disable-imessage|imessage-status|setup-contact-names|disable-contact-names)
        if [[ ! -x "$root/python/bin/python3" ]]; then
            echo 'Install the packaged macOS bridge to use Apple Messages.' >&2
            exit 1
        fi
        operation=enable
        case "$1" in
            disable-imessage) operation=disable ;;
            imessage-status) operation=status ;;
            disable-contact-names) operation=disable-contacts ;;
        esac
        "$root/python/bin/python3" -B "$server/imessage.py" "$operation"
        ;;
    update)
        update_homebrew
        ;;
    register-chatgpt)
        register_chatgpt
        ;;
    *)
        echo 'Usage: Start WhatsApp.command [start|install|stop|status|setup-chatgpt|register-chatgpt|setup-imessage|disable-imessage|imessage-status|update]' >&2
        exit 2
        ;;
esac
