// The two small windows of the application: the diagnostic log, and what "Check for Updates" found.
import AppKit

enum Diagnostics {
    /// Where "Copy Diagnostics" puts its text. A test copy leaves its owner's clipboard alone.
    static var pasteboard: NSPasteboard {
        #if STRATA_TEST
        return NSPasteboard(name: NSPasteboard.Name("strata-lifecycle-test"))
        #else
        return NSPasteboard.general
        #endif
    }

    static let cleanedFull = "Credentials, e-mail addresses and your name are removed from this text. The log files themselves are not cleaned."
    static let cleanedShort = "Short form: the full report could not be produced. What looks like a credential, an e-mail address or your name is removed; read it before you pass it on."

    /// The report: what is installed and running, and the ends of both logs, with credentials, e-mail addresses and the
    /// user's name removed. The engine's own code does the removing (it knows the stored keys), so the engine's log is only
    /// ever shown through it; when that code cannot be run, the report is the application's own state and log alone, with
    /// what looks like a credential removed by shape (Scrub). `done` gets the text and whether it is the full report.
    static func gather(_ done: @escaping (String, Bool) -> Void) {
        let notes = Engine.shared.describe()
        DispatchQueue.global().async {
            var args = ["diagnostics", "--launcher-log=\(Config.launcherLog)", "--engine-log=\(Config.engineLog)"]
            for n in notes { args.append("--note=\(n)") }
            var text = ""
            var why = ""
            switch Helper.run(args, seconds: 45) {
            case .success(let r):
                text = r.json["ok"] as? Bool == true ? r.json["text"] as? String ?? "" : ""
                why = r.json["error"] as? String ?? ""
            case .failure(let w):
                why = w
            }
            let full = !text.isEmpty
            if !full {
                let own = Log.tail(Config.launcherLog, lines: 80).map(Scrub.clean)
                text = (["Strata diagnostics (short form)", "",
                         "The full report could not be produced: \(Scrub.clean(why))",
                         "The engine's log is left out here: it is only shown after its lines have been checked against the stored keys, which needs the engine's own code.",
                         "What follows was cleaned by shape only: what looks like a credential, an e-mail address or your name is removed.",
                         "", "The application"] + notes.map { "  " + Scrub.clean($0) } + ["", "The application's log, last lines"] + own.map { "  " + $0 })
                    .joined(separator: "\n")
            }
            onMain { done(text, full) }
        }
    }

    static func copy(then done: ((String, Bool) -> Void)? = nil) {
        gather { text, full in
            let pb = pasteboard
            pb.clearContents()
            pb.setString(text, forType: .string)
            Log.say("diagnostics copied (\(text.count) characters, \(full ? "the full report" : "the short form"))")
            done?(text, full)
        }
    }
}

final class LogWindow: NSObject {
    static let shared = LogWindow()
    private var window: NSWindow?
    private var view: NSTextView?
    private let status = NSTextField(labelWithString: "")
    private var copyButton: NSButton?
    private var refreshButton: NSButton?
    private var reading = false
    private(set) var textNow = ""

    private func build() {
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 860, height: 580), styleMask: [.titled, .closable, .resizable, .miniaturizable],
                         backing: .buffered, defer: false)
        w.title = "Strata Diagnostic Logs"
        w.isReleasedWhenClosed = false
        w.minSize = NSSize(width: 560, height: 320)
        w.center()
        w.setFrameAutosaveName("StrataLogs")

        let scroll = NSTextView.scrollableTextView()
        scroll.translatesAutoresizingMaskIntoConstraints = false
        let tv = scroll.documentView as? NSTextView
        tv?.isEditable = false
        tv?.isRichText = false
        tv?.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        tv?.textContainerInset = NSSize(width: 8, height: 8)
        view = tv

        let copy = NSButton(title: "Copy Diagnostics", target: self, action: #selector(copyPressed))
        copy.keyEquivalent = "\r"
        copy.isEnabled = false  // until there is a report to copy
        let reveal = NSButton(title: "Show Log Files in Finder", target: self, action: #selector(revealPressed))
        let refresh = NSButton(title: "Refresh", target: self, action: #selector(refreshPressed))
        copyButton = copy
        refreshButton = refresh
        status.font = .systemFont(ofSize: 11)
        status.textColor = .secondaryLabelColor
        status.lineBreakMode = .byTruncatingTail
        status.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let row = NSStackView(views: [status, refresh, reveal, copy])
        row.orientation = .horizontal
        row.spacing = 10
        row.translatesAutoresizingMaskIntoConstraints = false

        let content = NSView()
        content.addSubview(scroll)
        content.addSubview(row)
        NSLayoutConstraint.activate([
            scroll.topAnchor.constraint(equalTo: content.topAnchor),
            scroll.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            scroll.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            scroll.bottomAnchor.constraint(equalTo: row.topAnchor, constant: -10),
            row.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 14),
            row.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -14),
            row.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -12),
        ])
        w.contentView = content
        window = w
    }

    func show() {
        if window == nil { build() }
        if !Config.testHidden {
            window?.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
        refresh()
    }

    /// One reading at a time: a second request while one runs is answered by that one. Nothing can be copied until a
    /// report is there, and never a report older than the one on screen.
    private func refresh() {
        if reading { return }
        reading = true
        status.stringValue = "Reading the logs…"
        copyButton?.isEnabled = false
        refreshButton?.isEnabled = false
        Diagnostics.gather { text, full in
            self.reading = false
            self.textNow = text
            self.view?.string = text
            self.view?.scrollToEndOfDocument(nil)
            self.status.stringValue = full ? Diagnostics.cleanedFull : Diagnostics.cleanedShort
            self.copyButton?.isEnabled = !text.isEmpty
            self.refreshButton?.isEnabled = true
        }
    }

    @objc private func refreshPressed() { refresh() }

    @objc private func copyPressed() {
        if reading || textNow.isEmpty { return }
        let pb = Diagnostics.pasteboard
        pb.clearContents()
        pb.setString(textNow, forType: .string)
        status.stringValue = "Copied."
    }

    @objc private func revealPressed() {
        let files = [Config.launcherLog, Config.engineLog].filter { FileManager.default.fileExists(atPath: $0) }.map { URL(fileURLWithPath: $0) }
        if files.isEmpty {
            NSWorkspace.shared.open(URL(fileURLWithPath: Config.logDir))
        } else {
            NSWorkspace.shared.activateFileViewerSelecting(files)
        }
    }
}

final class UpdatesWindow: NSObject {
    static let shared = UpdatesWindow()
    private var window: NSWindow?
    private let rows = NSStackView()
    private var actions: [String: String] = [:]
    private var busy = false     // a comparison or a build of the application is running
    private var acting = false   // an update was started from here and has not reported back
    private(set) var last: [String: Any]?

    private let titles = ["copy": "This copy of Strata", "engine": "The engine", "interface": "The interface", "app": "The application",
                          "tools": "Claude Code's research tools"]
    private let labels = ["update": "Update Strata…", "restart": "Restart Strata", "rebuild": "Rebuild the Application…",
                          "retry_interface": "Try Building Again", "install_tools": "Install the Research Tools"]

    private func build() {
        let w = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 600, height: 380), styleMask: [.titled, .closable], backing: .buffered, defer: false)
        w.title = "Updates"
        w.isReleasedWhenClosed = false
        w.center()
        rows.orientation = .vertical
        rows.alignment = .leading
        rows.spacing = 16
        rows.translatesAutoresizingMaskIntoConstraints = false
        let content = NSView()
        content.addSubview(rows)
        NSLayoutConstraint.activate([
            rows.topAnchor.constraint(equalTo: content.topAnchor, constant: 20),
            rows.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 22),
            rows.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -22),
            rows.bottomAnchor.constraint(lessThanOrEqualTo: content.bottomAnchor, constant: -18),
        ])
        w.contentView = content
        window = w
    }

    private func label(_ text: String, bold: Bool = false, secondary: Bool = false) -> NSTextField {
        let f = NSTextField(wrappingLabelWithString: text)
        f.font = bold ? .systemFont(ofSize: 13, weight: .semibold) : .systemFont(ofSize: 12)
        f.textColor = secondary ? .secondaryLabelColor : .labelColor
        f.isSelectable = true
        f.preferredMaxLayoutWidth = 556
        return f
    }

    private func clear() {
        for v in rows.arrangedSubviews {
            rows.removeArrangedSubview(v)
            v.removeFromSuperview()
        }
        actions = [:]
    }

    private func waiting(_ text: String) {
        clear()
        let spin = NSProgressIndicator()
        spin.style = .spinning
        spin.controlSize = .small
        spin.startAnimation(nil)
        let row = NSStackView(views: [spin, label(text, secondary: true)])
        row.orientation = .horizontal
        row.spacing = 8
        rows.addArrangedSubview(row)
    }

    func show() {
        if window == nil { build() }
        if !Config.testHidden {
            window?.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        }
        check()
    }

    /// Compare this copy with GitHub, the running engine with the code, the interface and the application with their sources.
    func check(then done: (() -> Void)? = nil) {
        if busy { return }
        if acting || Engine.shared.isUpdating {
            // an update is rewriting this copy: nothing is compared (the comparison fetches from GitHub too) or offered meanwhile
            clear()
            rows.addArrangedSubview(label("Strata is being updated. Check again when it has finished."))
            last = ["ok": false, "error": "updating", "updating": true]
            done?()
            return
        }
        busy = true
        waiting("Comparing this copy of Strata with GitHub…")
        let s = Engine.shared.shown
        var args = ["updates", "--app-stamp=\(Config.sourceStamp)"]
        if s.phase == .running {
            args.append("--engine-started=\(s.started)")
            if !s.owned { args.append("--external") }
        }
        if !Config.remote.isEmpty { args.append("--expect-remote=\(Config.remote)") }
        DispatchQueue.global().async {
            let r = Helper.run(args, seconds: 75, ssh: true)
            onMain {
                self.busy = false
                self.fill(r)
                done?()
            }
        }
    }

    private func fill(_ r: Outcome<Helper.Reply>) {
        clear()
        guard case .success(let reply) = r, reply.json["ok"] as? Bool == true, let items = reply.json["items"] as? [[String: Any]] else {
            var why = "The comparison could not be made."
            if case .failure(let w) = r { why += " " + w }
            if case .success(let reply) = r, let e = reply.json["error"] as? String { why += " " + e }
            last = ["ok": false, "error": why]
            rows.addArrangedSubview(label(why))
            return
        }
        last = reply.json
        // an update of this copy is running somewhere else (a terminal): its state is shown, and nothing is offered
        let elsewhere = reply.json["updating"] as? Bool == true
        if elsewhere { rows.addArrangedSubview(label("An update of this copy of Strata is running now. What follows may change when it has finished.", bold: true)) }
        for it in items {
            let key = it["key"] as? String ?? ""
            let box = NSStackView()
            box.orientation = .vertical
            box.alignment = .leading
            box.spacing = 4
            box.addArrangedSubview(label(titles[key] ?? key, bold: true))
            box.addArrangedSubview(label(it["sentence"] as? String ?? "", secondary: true))
            if !elsewhere, let action = it["action"] as? String, let title = it["state"] as? String == "unfinished" ? "Finish the Update" : labels[action] {
                let b = NSButton(title: title, target: self, action: #selector(pressed(_:)))
                b.bezelStyle = .rounded
                b.identifier = NSUserInterfaceItemIdentifier(key)
                actions[key] = action
                box.addArrangedSubview(b)
            }
            rows.addArrangedSubview(box)
        }
    }

    /// What the window shows, for a test: [key, sentence, action].
    var rowsNow: [[String]] {
        ((last?["items"] as? [[String: Any]]) ?? []).map { [$0["key"] as? String ?? "", $0["sentence"] as? String ?? "", actions[$0["key"] as? String ?? ""] ?? ""] }
    }

    @objc private func pressed(_ sender: NSButton) {
        if let key = sender.identifier?.rawValue, let action = actions[key] { act(action) }
    }

    func act(_ action: String) {
        guard let app = NSApp.delegate as? AppDelegate else { return }
        if busy || acting || Engine.shared.isUpdating || app.closing {  // one thing at a time, and nothing new while closing
            NSSound.beep()
            return
        }
        switch action {
        case "restart":
            window?.orderOut(nil)
            app.restartStrata(nil)
        case "update": update(app)
        case "rebuild": rebuild(app)
        case "retry_interface":
            helperStep(["interface", "--retry"], waitingFor: "Building the interface…", seconds: 1500) { json in
                let state = json["state"] as? String ?? ""
                if state == "built" || state == "current" {
                    if Engine.shared.shown.phase == .running { app.main.reload() }
                    return ("The interface is built.", "")
                }
                return ("The interface could not be built.", json["detail"] as? String ?? json["error"] as? String ?? "")
            }
        case "install_tools":
            helperStep(["install-tools"], waitingFor: "Installing the research tools…", seconds: 1800) { json in
                (json["ok"] as? Bool == true ? "The research tools are installed." : "The research tools could not be installed.",
                 json["sentence"] as? String ?? json["error"] as? String ?? "")
            }
        default: break
        }
    }

    /// One helper command run from this window (V13: Try Building Again, Install the Research Tools), its answer told in words.
    private func helperStep(_ args: [String], waitingFor text: String, seconds: Double, said: @escaping ([String: Any]) -> (String, String)) {
        busy = true
        waiting(text)
        DispatchQueue.global().async {
            let r = Helper.run(args, seconds: seconds)
            onMain {
                self.busy = false
                var title = "That could not be done.", detail = ""
                switch r {
                case .success(let reply): (title, detail) = said(reply.json)
                case .failure(let why): detail = why
                }
                Log.say("\(args.joined(separator: " ")): \(title) \(detail)")
                Ask.tell("helper_step", title: title, text: detail)
                self.check()
            }
        }
    }

    /// From the view that says an update was cut off: it is finished without another question.
    func finish() {
        guard let app = NSApp.delegate as? AppDelegate, !busy, !acting, !Engine.shared.isUpdating, !app.closing else { NSSound.beep(); return }
        if window == nil { build() }
        update(app, ask: false)
    }

    private func update(_ app: AppDelegate, ask: Bool = true) {
        let s = Engine.shared.shown
        if s.phase == .running && !s.owned {
            Ask.tell("update_external", title: "Strata was started outside this application",
                     text: "Its engine is running from a terminal. Stop it there first (Control-C); then this application can update this copy.")
            return
        }
        if s.phase == .running, let a = Engine.shared.desktopNow(timeout: 1.5)?["activity"] as? [String: Any], a["busy"] as? Bool == true {
            Ask.tell("update_busy", title: "Strata is still working", text: "\(a["sentence"] as? String ?? "") Update when it has finished.")
            return
        }
        if ask, Ask.choose("update", title: "Update Strata?",
                           text: "Strata's engine is stopped, the new version is fetched from GitHub and put in place, and Strata starts again. This takes about a minute. Your data is not touched.",
                           buttons: ["Update", "Cancel"]) != 0 { return }
        window?.orderOut(nil)
        app.main.show()
        app.main.blankPage()
        acting = true
        Engine.shared.stopThen("Updating Strata…") {
            var args = ["update"]
            if !Config.remote.isEmpty { args.append("--expect-remote=\(Config.remote)") }
            let r = Helper.run(args, seconds: 1800, ssh: true, protected: true)
            onMain {
                self.acting = false
                if app.closing { return }  // the application is closing: the log has how the update ended
                var sentence = "The update could not be run."
                var rebuild = false
                var failedSteps = ""
                switch r {
                case .success(let reply):
                    sentence = reply.json["sentence"] as? String ?? reply.json["error"] as? String ?? sentence
                    rebuild = reply.json["rebuild_app"] as? Bool == true
                    self.last = reply.json
                    for step in reply.json["steps"] as? [Any] ?? [] { Log.say("update: \(step)") }
                    // every step that failed, with what it said, is shown (it used to reach launcher.log only: macos-app-2, -6)
                    failedSteps = (reply.json["steps"] as? [[String: Any]] ?? []).filter { $0["ok"] as? Bool == false }
                        .map { "\($0["name"] as? String ?? "A step") failed: \(($0["detail"] as? String ?? "").isEmpty ? "no reason was given" : $0["detail"] as! String)" }
                        .joined(separator: "\n")
                case .failure(let why):
                    sentence += " " + why
                }
                Log.say("update: \(sentence)")
                if rebuild {
                    let n = Ask.choose("update_rebuild", title: sentence,
                                       text: "The application itself has changed too. It can be rebuilt now: it closes and opens again by itself.",
                                       buttons: ["Rebuild the Application", "Later"])
                    if n == 0 { self.rebuild(app, ask: false) }
                } else {
                    Ask.tell("update_done", title: failedSteps.isEmpty ? sentence : "A step of the update failed", text: failedSteps.isEmpty ? "" : sentence + "\n\n" + failedSteps)
                }
            }
        }
    }

    private func rebuild(_ app: AppDelegate, ask: Bool = true) {
        if busy || Config.carried != nil { return }  // the installed copy's sources would build another application than this one
        let script = Config.checkout + "/macos/build.sh"
        guard FileManager.default.fileExists(atPath: script) else {
            Ask.tell("rebuild_missing", title: "The application's sources were not found", text: "\(Config.tilde(script)) is not there.")
            return
        }
        if ask {
            let go = Ask.choose("rebuild", title: "Rebuild the Strata application?",
                                text: "The application is built again from this copy's sources (about half a minute), then closes and opens again by itself. Strata's engine keeps running meanwhile.",
                                buttons: ["Rebuild", "Cancel"])
            if go != 0 { return }
        }
        busy = true
        if window == nil { build() }
        waiting("Building the application…")
        let dest = Bundle.main.bundlePath
        DispatchQueue.global().async {
            let code = Helper.script(script, ["--stage"], seconds: 900)
            onMain {
                self.busy = false
                if app.closing {  // quit while it was being built: the build was ended with the rest, and nothing is replaced
                    Log.say("the application is closing: the new build is not put in place")
                    return
                }
                if code != 0 {
                    Log.say("rebuilding the application failed with code \(code)")
                    Ask.tell("rebuild_failed", title: "The application could not be rebuilt",
                             text: "The build ended with code \(code); the diagnostic log has what it said. The application you are using is unchanged.")
                    self.check()
                    return
                }
                // the new build takes this one's place once this one has closed, and is opened then
                // when the swap fails, build.sh opens this build again and leaves the reason in the note it shows (macos-app-3)
                let swap = Proc.start("/bin/bash", [script, "--swap", dest, "--after-pid", "\(getpid())", "--open", "--note", Config.rebuildNote], env: Config.childEnv(),
                                      cwd: Config.checkout, output: .appendTo(Config.launcherLog))
                if case .failure(let why) = swap {
                    Ask.tell("rebuild_failed", title: "The application could not be replaced", text: why)
                    return
                }
                Log.say("the application was rebuilt: closing so that the new one can take its place")
                app.quitKeepingEngine()
            }
        }
    }
}
