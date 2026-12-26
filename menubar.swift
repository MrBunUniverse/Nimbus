// The Nimbus.app: starts the server if needed, opens the page, and shows renders in the menu bar.
// A .blend dropped on the menu bar icon is uploaded and queued as a full render.
// Built by make-app.sh. `Nimbus --status` prints what the menu would show, `Nimbus --render file.blend` does
// what a drop does (and uses units). NIMBUS_URL picks another server.
import AppKit

let page = URL(string: ProcessInfo.processInfo.environment["NIMBUS_URL"] ?? "http://127.0.0.1:8420")!

struct State: Decodable {
    struct GPU: Decodable { let state: String; let type: String? }
    struct Account: Decodable { let units: Double? }
    struct Settings: Decodable { let gpu: String }
    struct Job: Decodable { let settings: Settings?; let name, status, note: String; let frames_done, frames_total: Int; let eta_s: Double? }
    let gpu: GPU; let account: Account; let jobs: [Job]; let queue_running: Bool
}

struct Reply: Decodable {
    struct Scene: Decodable { let engine: String? }
    let error: String?; let file_id: String?; let scene: Scene?; let warnings: [String]?
}
struct Failed: LocalizedError { let errorDescription: String? }

/// POSTs a file or a JSON body and hands back the server's answer on the main thread.
func post(_ path: String, file: URL? = nil, json: [String: Any] = [:], done: @escaping (Result<Reply, Error>) -> Void) {
    var request = URLRequest(url: URL(string: page.absoluteString + path)!, timeoutInterval: 900)      // Blender reads the scene first
    request.httpMethod = "POST"
    let finish = { (data: Data?, _: URLResponse?, error: Error?) in
        let reply = data.flatMap { try? JSONDecoder().decode(Reply.self, from: $0) }
        DispatchQueue.main.async {
            if let reply, reply.error == nil { done(.success(reply)) }
            else { done(.failure(Failed(errorDescription: reply?.error ?? error?.localizedDescription ?? "The server did not answer."))) }
        }
    }
    if let file { URLSession.shared.uploadTask(with: request, fromFile: file, completionHandler: finish).resume() }
    else { request.httpBody = try? JSONSerialization.data(withJSONObject: json); URLSession.shared.dataTask(with: request, completionHandler: finish).resume() }
}

/// Upload, then a full render with what the file says, on the GPU used last. `confirm` is asked only when the file has warnings.
func render(_ file: URL, confirm: @escaping ([String]) -> Bool, done: @escaping (Error?) -> Void) {
    let name = file.lastPathComponent.addingPercentEncoding(withAllowedCharacters: .alphanumerics)!
    post("/api/files?name=" + name, file: file) { result in
        switch result {
        case .failure(let error): done(error)
        case .success(let added):
            if let warnings = added.warnings, !warnings.isEmpty, !confirm(warnings) { return done(nil) }
            fetch { state in DispatchQueue.main.async {
                let settings = ["gpu": state?.jobs.last?.settings?.gpu ?? "L4", "engine": added.scene?.engine ?? "CYCLES"]
                post("/api/jobs", json: ["file_id": added.file_id ?? "", "kind": "full", "settings": settings]) {
                    if case .failure(let error) = $0 { done(error) } else { done(nil) }
                }
            } }
        }
    }
}

/// The text beside the icon, and the lines at the top of the menu.
func summary(_ s: State?) -> (title: String, lines: [String]) {
    guard let s else { return ("", ["Server is not running"]) }
    var title = "", lines: [String] = []
    let queued = s.jobs.filter { $0.status == "queued" }.count
    if let j = s.jobs.first(where: { ["preparing", "rendering", "finishing"].contains($0.status) }) {
        let percent = j.frames_total > 0 ? 100 * j.frames_done / j.frames_total : 0
        title = j.status == "rendering" ? "\(percent)%" : "…"
        lines = [j.name, "\(j.note.isEmpty ? j.status.capitalized : j.note) · \(j.frames_done) of \(j.frames_total) frames"]
        if let eta = j.eta_s { lines.append("About \(max(1, Int(eta / 60))) min left") }
    } else {
        lines = ["Nothing rendering"]
    }
    if queued > 0 { lines.append("\(queued) queued" + (s.queue_running ? "" : " (queue paused)")) }
    lines.append("GPU \(s.gpu.state)" + (s.gpu.type.map { " (\($0))" } ?? ""))
    if let units = s.account.units { lines.append(String(format: "%.1f Colab units left", units)) }
    return (title, lines)
}

func fetch(_ done: @escaping (State?) -> Void) {
    let request = URLRequest(url: page.appendingPathComponent("api/state"), cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 2)
    URLSession.shared.dataTask(with: request) { data, _, _ in
        done(data.flatMap { try? JSONDecoder().decode(State.self, from: $0) })
    }.resume()
}

/// launchd keeps the server running; kickstart covers a job that is loaded but stopped.
func startServer() {
    guard let python = Bundle.main.object(forInfoDictionaryKey: "NimbusPython") as? String,
          let folder = Bundle.main.object(forInfoDictionaryKey: "NimbusFolder") as? String else { return }
    let script = #"launchctl submit -l local.renderfarm.web -o /tmp/renderfarm-web.log -e /tmp/renderfarm-web.err -- "$1" "$2" || launchctl kickstart gui/$(id -u)/local.renderfarm.web"#
    _ = try? Process.run(URL(fileURLWithPath: "/bin/sh"), arguments: ["-c", script, "sh", python, folder + "/run.py"])
}

class App: NSObject, NSApplicationDelegate, NSWindowDelegate, NSDraggingDestination {
    let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    let menu = NSMenu()
    var info: [NSMenuItem] = []
    var drops: [URL] = []          // waiting to upload, one at a time: the server reads one file at a time
    let dock = NSMenuItem(title: "Show in Dock", action: #selector(toggleDock), keyEquivalent: "")
    var inDock: Bool { UserDefaults.standard.object(forKey: "inDock") as? Bool ?? true }

    func applicationDidFinishLaunching(_: Notification) {
        let icon = Bundle.main.image(forResource: "logo") ?? NSImage(systemSymbolName: "cloud", accessibilityDescription: nil)!
        icon.size = NSSize(width: 18, height: 18); icon.isTemplate = true; icon.accessibilityDescription = "Nimbus"
        item.button?.image = icon; item.button?.imagePosition = .imageLeading

        menu.addItem(.separator())
        menu.addItem(withTitle: "Open Nimbus", action: #selector(open), keyEquivalent: "o").target = self
        dock.target = self; menu.addItem(dock)
        menu.addItem(.separator())
        menu.addItem(withTitle: "Quit (renders keep going)", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        item.menu = menu
        item.button?.window?.registerForDraggedTypes([.fileURL])
        item.button?.window?.delegate = self
        showDock()
        show(nil); info[0].title = "Checking…"

        fetch { state in DispatchQueue.main.async {
            if state != nil { self.open(); self.show(state) } else { startServer(); self.waitThenOpen(50) }
        } }
        let timer = Timer(timeInterval: 3, repeats: true) { _ in fetch { s in DispatchQueue.main.async { self.show(s) } } }
        RunLoop.main.add(timer, forMode: .common)      // also while the menu is open
    }

    func waitThenOpen(_ tries: Int) {
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.2) {
            fetch { state in DispatchQueue.main.async {
                if state != nil { self.open(); self.show(state) }
                else if tries > 0 { self.waitThenOpen(tries - 1) }
                else {
                    _ = self.ask("Nimbus did not start", "See /tmp/renderfarm-web.err", "OK")
                }
            } }
        }
    }

    func show(_ state: State?) {
        let now = summary(state)
        let title = drops.isEmpty ? now.title : "↑"
        item.button?.title = title.isEmpty ? "" : " " + title
        while info.count < now.lines.count { let line = NSMenuItem(); line.isEnabled = false; menu.insertItem(line, at: info.count); info.append(line) }
        while info.count > now.lines.count { menu.removeItem(info.removeLast()) }
        for (line, text) in zip(info, now.lines) { line.title = text }
    }

    func blends(_ drag: NSDraggingInfo) -> [URL] {
        let urls = drag.draggingPasteboard.readObjects(forClasses: [NSURL.self], options: [.urlReadingFileURLsOnly: true]) as? [URL] ?? []
        return urls.filter { $0.pathExtension.lowercased() == "blend" }
    }
    func draggingEntered(_ drag: NSDraggingInfo) -> NSDragOperation { blends(drag).isEmpty ? [] : .copy }
    func performDragOperation(_ drag: NSDraggingInfo) -> Bool {
        let files = blends(drag), idle = drops.isEmpty
        drops += files
        if idle { nextDrop() }
        return !files.isEmpty
    }
    func nextDrop() {
        guard let file = drops.first else { return }
        item.button?.title = " ↑"
        render(file, confirm: { self.ask("Render \(file.lastPathComponent) anyway?", $0.joined(separator: "\n"), "Render", "Cancel") }) { error in
            if let error { _ = self.ask("Could not render \(file.lastPathComponent)", error.localizedDescription, "OK") }
            self.drops.removeFirst(); self.nextDrop()
            fetch { s in DispatchQueue.main.async { self.show(s) } }
        }
    }
    /// True when the first button is pressed.
    func ask(_ title: String, _ text: String, _ buttons: String...) -> Bool {
        NSApp.activate(ignoringOtherApps: true)
        let alert = NSAlert(); alert.messageText = title; alert.informativeText = text
        buttons.forEach { alert.addButton(withTitle: $0) }
        return alert.runModal() == .alertFirstButtonReturn
    }

    func showDock() { NSApp.setActivationPolicy(inDock ? .regular : .accessory); dock.state = inDock ? .on : .off }
    @objc func toggleDock() { UserDefaults.standard.set(!inDock, forKey: "inDock"); showDock() }
    @objc func open() { NSWorkspace.shared.open(page) }
    // a click on the Dock icon, or opening the app again
    func applicationShouldHandleReopen(_: NSApplication, hasVisibleWindows _: Bool) -> Bool { open(); return false }
}

if CommandLine.arguments.contains("--status") {
    let wait = DispatchSemaphore(value: 0)
    fetch { s in let now = summary(s); print(([now.title] + now.lines).joined(separator: "\n")); wait.signal() }
    wait.wait()
} else if let i = CommandLine.arguments.firstIndex(of: "--render"), i + 1 < CommandLine.arguments.count {
    render(URL(fileURLWithPath: CommandLine.arguments[i + 1]), confirm: { print("warnings:", $0); return true }) { error in
        print(error?.localizedDescription ?? "queued"); exit(error == nil ? 0 : 1)
    }
    RunLoop.main.run()
} else {
    let delegate = App()
    NSApplication.shared.delegate = delegate
    NSApp.run()
}
