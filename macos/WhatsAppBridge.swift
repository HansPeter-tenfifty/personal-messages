import AppKit
import Combine
import SwiftUI

@main
struct WhatsAppBridgeApp: App {
    var body: some Scene {
        WindowGroup("Personal Messages") {
            SetupView()
        }
        .windowResizability(.contentSize)
    }
}

private struct SetupView: View {
    @State private var status = "paused"
    @State private var qrCode: NSImage?
    @State private var error: String?
    @State private var pluginSourceAdded = false
    @State private var busy = true
    @State private var checking = false
    @State private var iMessageStatus = "disabled"
    private let updates = Timer.publish(every: 1.5, on: .main, in: .common).autoconnect()

    var body: some View {
        VStack(spacing: 16) {
            Image(systemName: status == "connected" ? "checkmark.circle.fill" : "message.fill")
                .font(.system(size: 34))
                .foregroundStyle(status == "connected" ? Color.green : Color.accentColor)
            Text("Personal Messages").font(.title2.bold())
            if status == "connected" {
                Text("Connected. Sync continues in the background when you close this window.")
            } else if status == "connecting" {
                Text("On your phone, open WhatsApp → Linked Devices → Link a Device.")
                    .fixedSize(horizontal: false, vertical: true)
                if let qrCode {
                    Image(nsImage: qrCode).interpolation(.none).resizable().scaledToFit()
                        .frame(width: 248, height: 248)
                        .accessibilityLabel("WhatsApp pairing QR code")
                } else {
                    ProgressView("Waiting for WhatsApp…").frame(height: 64)
                }
            } else {
                Text("Start sync to link your phone or reconnect an existing pairing.")
            }
            if let error {
                Text(error).font(.callout).foregroundStyle(.red)
                    .textSelection(.enabled)
            }
            if status == "paused" {
                Button("Start Sync") { changeService("start") }
                    .buttonStyle(.borderedProminent)
            } else {
                Button("Pause Sync") { changeService("stop") }
            }
            if #available(macOS 14, *) {
                Divider()
                HStack {
                    Label("Apple Messages", systemImage: "message")
                    Spacer()
                    if iMessageStatus != "enabled" {
                        Button(iMessageStatus == "disabled" ? "Set Up" : "Finish Setup") {
                            changeIMessage("setup-imessage")
                        }
                    }
                    if iMessageStatus != "disabled" {
                        Button("Turn Off") { changeIMessage("disable-imessage") }
                    }
                }
            }
            if status == "connected" || iMessageStatus != "disabled" {
                Divider()
                if pluginSourceAdded {
                    Text("Restart ChatGPT. In Work → Plugins, choose Personal Messages Local and install Personal Messages.")
                        .font(.callout)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    Button("Add to ChatGPT Work") { registerPluginSource() }
                }
            }
        }
        .multilineTextAlignment(.center)
        .padding(28)
        .frame(width: 370)
        .disabled(busy)
        .onAppear {
            busy = false
            refresh()
            refreshIMessage()
        }
        .onReceive(updates) { _ in refresh() }
    }

    private func refresh() {
        guard !busy, !checking else { return }
        checking = true
        runController(["state"]) { result in
            checking = false
            guard !busy, result.exitCode == 0 else { return }
            status = result.output
            qrCode = status == "connecting" ? readPairingCode() : nil
        }
    }

    private func changeService(_ command: String) {
        busy = true
        error = nil
        runController([command, "--background"]) { result in
            busy = false
            if result.exitCode != 0 {
                error = result.output.isEmpty ? "The background service could not be updated." : result.output
            }
            refresh()
        }
    }

    private func refreshIMessage() {
        runController(["imessage-status"]) { result in
            iMessageStatus = result.exitCode == 0 ? result.output : "disabled"
        }
    }

    private func changeIMessage(_ command: String) {
        busy = true
        error = nil
        runController([command]) { result in
            busy = false
            if result.exitCode != 0 { error = result.output }
            refreshIMessage()
        }
    }

    private func registerPluginSource() {
        busy = true
        error = nil
        runController(["register-chatgpt"]) { result in
            busy = false
            pluginSourceAdded = result.exitCode == 0
            if !pluginSourceAdded {
                error = result.output.isEmpty ? "The ChatGPT Work plugin source could not be added." : result.output
            }
        }
    }
}

private func readPairingCode() -> NSImage? {
    let file = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Library/Application Support/WhatsApp Bridge/store/pairing-qr.png")
    guard let modification = try? file.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate,
          Date().timeIntervalSince(modification) < 60 else { return nil }
    return NSImage(contentsOf: file)
}

private func runController(
    _ args: [String], completion: @escaping ((exitCode: Int32, output: String)) -> Void
) {
    let script = Bundle.main.resourceURL!.appendingPathComponent("Start WhatsApp.command")
    DispatchQueue.global(qos: .userInitiated).async {
        let process = Process()
        let output = Pipe()
        process.executableURL = URL(fileURLWithPath: "/bin/bash")
        process.arguments = [script.path] + args
        process.standardOutput = output
        process.standardError = output
        do {
            try process.run()
            let data = output.fileHandleForReading.readDataToEndOfFile()
            process.waitUntilExit()
            let message = String(decoding: data, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            let exitCode = process.terminationStatus
            DispatchQueue.main.async { completion((exitCode, message)) }
        } catch {
            let message = error.localizedDescription
            DispatchQueue.main.async { completion((1, message)) }
        }
    }
}
