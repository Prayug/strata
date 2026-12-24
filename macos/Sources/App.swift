// The application: its menus, opening and closing, and what happens when its owner quits.
import AppKit

final class AppDelegate: NSObject, NSApplicationDelegate, NSMenuDelegate, NSMenuItemValidation {
    private(set) var main: MainWindow!
    private(set) var closing = false
    private var reopenAfterClosing = false   // opened again while it was closing: it starts again instead
    private var quiet = false            // closing without questions: a signal, or the application replacing itself
    private var keepEngineOnce = false   // closing to be rebuilt: the engine stays for the new application
    private var stopCollectionToo = false
    private var signals: [DispatchSourceSignal] = []
    private var quitStopItem: NSMenuItem?

    func applicationDidFinishLaunching(_ notification: Notification) {
        let limit = Proc.raiseFileLimit()
        Log.say("==== \(Config.appName) \(Config.version) (\(Config.build)) opened, process \(getpid()); open files allowed: \(limit); copy of Strata: \(Config.checkout)"
                + (Config.carried == nil ? "" : " (its Python environment and data only; the code is carried by this application)"))
        NSApp.appearance = NSAppearance(named: .darkAqua)
        buildMenus()
        main = MainWindow()
        main.overlay.onAction = { [weak self] name in self?.overlayAction(name) }
        main.banner.onLogs = { LogWindow.shared.show() }
        main.banner.onRestart = { [weak self] in self?.restartStrata(nil) }
        Engine.shared.onChange = { [weak self] s in
            self?.main.engineChanged(s)
            #if STRATA_TEST
            TestChannel.writeState()
            #endif
        }

        // a second copy of this application that was started says so and leaves: this one comes to the front
        DistributedNotificationCenter.default().addObserver(forName: Config.showNotification, object: nil, queue: nil) { [weak self] _ in
            onMain {
                guard let self = self else { return }
                if self.closing {
                    Log.say("another copy of the application was opened while this one was closing")
                    self.reopenAfterClosing = true
                } else {
                    Log.say("another copy of the application was opened: this one comes to the front")
                    self.main.show()
                }
            }
        }
        showRebuildNote()
        NSWorkspace.shared.notificationCenter.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: nil) { _ in
            Engine.shared.wokeUp()
        }
        // asked to end by a signal: the same orderly closing as Quit, without questions
        for sig in [SIGTERM, SIGINT] {
            signal(sig, SIG_IGN)
            let src = DispatchSource.makeSignalSource(signal: sig, queue: .global())
            src.setEventHandler { [weak self] in
                Log.say("asked to end by signal \(sig)")
                onMain {
                    self?.quiet = true
                    NSApp.terminate(nil)
                }
            }
            src.resume()
            signals.append(src)
        }
        #if STRATA_TEST
        TestChannel.start(self)
        #endif
        main.show()
        Engine.shared.bringUp("the application was opened")
    }

    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if closing {
            // opened again (the Dock, Spotlight) while the engine was still being stopped: that is not lost
            Log.say("the application was opened again while it was closing")
            reopenAfterClosing = true
        }
        main.show()
        return false
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool { false }
    func applicationSupportsSecureRestorableState(_ app: NSApplication) -> Bool { true }

    func applicationDidBecomeActive(_ notification: Notification) {
        Engine.shared.refreshDesktop()
    }

    // MARK: quitting

    /// Quit. The engine this application started is stopped in an orderly way (or left running, when its owner chose to
    /// keep collecting); an engine started elsewhere is never touched. Nothing is asked when the Mac is logging out.
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if closing {
            stopCollectionToo = false  // asked again while it closes: the closing that is under way goes on as it was begun
            return .terminateLater
        }
        let s = Engine.shared.shown
        // 'why?' is set on the quit event when the system is logging out, restarting or shutting down
        let logout = NSAppleEventManager.shared().currentAppleEvent?.attributeDescriptor(forKeyword: 0x7768_793F) != nil
        let silent = quiet || logout
        defer { stopCollectionToo = false }

        if Engine.shared.isUpdating && !silent {
            Ask.tell("quit_updating", title: "Strata is being updated", text: "Quit when the update has finished. It takes about a minute.")
            return .terminateCancel
        }
        var keep = keepEngineOnce
        if s.owned, s.phase == .running, !keepEngineOnce {
            let d = Engine.shared.desktopNow(timeout: 1.5)
            let when = d?["when_closed"] as? [String: Any]
            var value = when?["value"] as? String ?? (s.keepWhenClosed ? "keep" : "stop")
            if !silent, !stopCollectionToo, let ask = when?["ask"] as? [String: Any] {
                // asked once: the data collector is on and its owner has not said what closing should mean
                let n = Ask.choose("when_closed", title: ask["title"] as? String ?? "Keep collecting data after you quit?", text: ask["text"] as? String ?? "",
                                   buttons: [ask["stop"] as? String ?? "Stop When I Quit", ask["keep"] as? String ?? "Keep Collecting", "Cancel"])
                if n == 2 { return .terminateCancel }
                value = n == 1 ? "keep" : "stop"
                Engine.shared.saveWhenClosed(value)
            }
            keep = value == "keep" && !stopCollectionToo && !logout
            if !keep, !silent, let a = d?["activity"] as? [String: Any], a["busy"] as? Bool == true {
                let n = Ask.choose("quit_busy", title: "Strata is still working",
                                   text: "\(a["sentence"] as? String ?? "") Quitting stops it, and it has to be started again.",
                                   buttons: ["Quit Anyway", "Cancel"], style: .warning)
                if n != 0 { return .terminateCancel }
            }
        } else if s.owned, !keepEngineOnce {
            // this application's engine cannot be asked right now (it is starting, restarting or waiting for its data
            // folder): what its owner chose when it was last asked holds. One that has failed to answer is stopped.
            if case .failed = s.phase { keep = false } else { keep = s.keepWhenClosed && !stopCollectionToo && !logout }
        }
        closing = true
        reopenAfterClosing = false
        let mayReopen = !silent && !keepEngineOnce  // its owner quit it, and may open it again before it has closed
        Log.say("quitting" + (logout ? " (the Mac is logging out)" : "") + (s.owned ? (keep ? "; the engine stays" : "; the engine is stopped") : ""))
        let stops = s.owned && !keep
        main.showClosing(stops)
        if stops { main.blankPage() }
        Engine.shared.shutDown(keep: keep, budget: logout ? 8 : 20, patient: !logout) {
            if self.reopenAfterClosing && mayReopen {
                // closing is called off: everything that was to be stopped has stopped, and Strata starts as if just opened
                Log.say("opened again while closing: Strata starts again instead of closing")
                self.closing = false
                self.reopenAfterClosing = false
                NSApp.reply(toApplicationShouldTerminate: false)
                Helper.reopen()
                Engine.shared.reopen()
                self.main.show()
                Engine.shared.bringUp("the application was opened again while it was closing")
                return
            }
            Log.say("closed")
            NSApp.reply(toApplicationShouldTerminate: true)
        }
        return .terminateLater
    }

    /// The application is about to be replaced by a new build: it closes without questions and leaves the engine running.
    func quitKeepingEngine() {
        quiet = true
        keepEngineOnce = true
        NSApp.terminate(nil)
    }

    // MARK: what the buttons of the start-up and error view do

    private func overlayAction(_ name: String) {
        switch name {
        case "retry": startAgain("Try Again")
        case "logs": LogWindow.shared.show()
        case "copy": copyDiagnostics(nil)
        case "quit": NSApp.terminate(nil)
        default:
            switch Offer(rawValue: name) {
            case .locate: locate()
            case .finish: UpdatesWindow.shared.finish()
            case .setup: setUpInTerminal(anew: false)
            case .setupAnew: setUpInTerminal(anew: true)
            case .data: chooseDataFolder(nil)
            case .usual: useUsualDataFolder(nil)
            case .empty: makeAndStart("new-folder", said: "an empty library is started in", failed: "The folder could not be made")
            case .without: makeAndStart("new-database", said: "an empty database is made in", failed: "The database could not be made")
            case nil: break
            }
        }
    }

    // MARK: the data folder

    /// Its owner names the folder the library is in, or an empty one for a new library. The helper looks at it first; it is
    /// remembered for this application (commands in a terminal go on using the folder named in .env) and Strata starts on it.
    @objc func chooseDataFolder(_ sender: Any?) {
        #if STRATA_TEST
        let chosen: String? = TestChannel.preset("data_folder")
        #else
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.message = "Choose the folder that holds your Strata library, or an empty folder for a new one."
        panel.prompt = "Use This Folder"
        let now = Config.dataFolder ?? Engine.shared.shown.dataDir
        if !now.isEmpty { panel.directoryURL = URL(fileURLWithPath: now).deletingLastPathComponent() }
        let chosen: String? = panel.runModal() == .OK ? panel.url?.path : nil
        #endif
        guard let path = chosen else { return }
        DispatchQueue.global().async {
            let r = Helper.run(["folder", path], seconds: 60)
            onMain {
                guard case .success(let reply) = r, let kind = reply.json["kind"] as? String, let at = reply.json["path"] as? String else {
                    var why = ""
                    if case .failure(let w) = r { why = w }
                    if case .success(let reply) = r { why = reply.json["error"] as? String ?? "" }
                    Ask.tell("data_unread", title: "That folder could not be looked at", text: why)
                    return
                }
                let said = reply.json["sentence"] as? String ?? ""
                if kind == "other" {
                    Ask.tell("data_other", title: "That folder cannot be used", text: said)
                    return
                }
                if Engine.shared.shown.phase == .running, at == Engine.shared.shown.dataDir {
                    Ask.tell("data_same", title: "That is the folder Strata is using", text: said)
                    return
                }
                if kind == "empty", Ask.choose("data_empty", title: "Start with an empty library there?", text: said, buttons: ["Start with an Empty Library", "Cancel"]) != 0 { return }
                self.useDataFolder(at)
            }
        }
    }

    @objc func useUsualDataFolder(_ sender: Any?) {
        if Config.dataFolder != nil { useDataFolder(nil) }
    }

    /// nil: the usual one again.
    private func useDataFolder(_ path: String?) {
        if closing || Engine.shared.isUpdating { NSSound.beep(); return }
        let s = Engine.shared.shown
        if s.phase == .running, s.owned, let a = Engine.shared.desktopNow(timeout: 1.5)?["activity"] as? [String: Any], a["busy"] as? Bool == true {
            let n = Ask.choose("data_busy", title: "Strata is still working",
                               text: "\(a["sentence"] as? String ?? "") Changing the data folder stops it, and it has to be started again.",
                               buttons: ["Change Anyway", "Cancel"], style: .warning)
            if n != 0 { return }
        }
        Config.dataFolder = path
        Log.say(path.map { "another data folder was chosen: \($0)" } ?? "the usual data folder is used again")
        main.show()
        main.forgetPage()  // a place remembered from the library before means nothing in this one
        Engine.shared.restart()
    }

    /// The usual data folder is not there, or the library's database is not, and its owner said to start with an empty one: only then is it made.
    private func makeAndStart(_ command: String, said: String, failed: String) {
        DispatchQueue.global().async {
            let r = Helper.run([command], seconds: 60)
            onMain {
                if case .success(let reply) = r, reply.json["ok"] as? Bool == true {
                    Log.say("\(said) \(reply.json["data_dir"] as? String ?? ""), as its owner chose")
                    Engine.shared.bringUp("its owner chose an empty library")
                    return
                }
                var why = ""
                if case .failure(let w) = r { why = w }
                if case .success(let reply) = r { why = reply.json["error"] as? String ?? "" }
                Ask.tell("empty_failed", title: failed, text: why)
            }
        }
    }

    /// What Strata runs on is not there or does not work. Setting it up is the one step that needs a terminal: the command is
    /// copied and Terminal opened, and its owner runs it.
    private func setUpInTerminal(anew: Bool) {
        #if STRATA_TEST
        TestChannel.note("setup", Config.setupCommand(anew: anew))
        #else
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(Config.setupCommand(anew: anew), forType: .string)
        NSWorkspace.shared.openApplication(at: URL(fileURLWithPath: "/System/Applications/Utilities/Terminal.app"), configuration: NSWorkspace.OpenConfiguration())
        #endif
        Log.say("the command that sets up Strata's Python environment was copied and Terminal opened")
    }

    /// From the error view or the menu, when Strata is not running. An engine of this application's that is being waited
    /// for (it has been starting, or silent, for a while) is stopped and a new one started. One that was given up on is
    /// looked at once more first, and stopped only if it still does not answer. Otherwise Strata is looked for and started
    /// as at the opening.
    private func startAgain(_ why: String) {
        let s = Engine.shared.shown
        switch s.phase {
        case .slow: Engine.shared.restart()
        case .failed where s.owned: Engine.shared.restart(onlyIfSilent: true)
        default: Engine.shared.bringUp(why)
        }
    }

    private func locate() {
        #if STRATA_TEST
        let chosen: String? = TestChannel.preset("locate")
        #else
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.message = "Choose the folder that holds Strata (the one with backend and frontend inside)."
        panel.prompt = "Use This Folder"
        let chosen: String? = panel.runModal() == .OK ? panel.url?.path : nil
        #endif
        guard let path = chosen else { return }
        if FileManager.default.fileExists(atPath: path + "/backend/strata/desktop.py") {
            Config.checkout = path
            main.forgetPage()
            Log.say("another folder was chosen for Strata: \(path)")
            Engine.shared.bringUp("another folder was chosen")
        } else {
            Ask.tell("locate_wrong", title: "That folder does not hold Strata", text: "\(Config.tilde(path)) has no backend/strata inside. Choose the folder you downloaded or cloned Strata into.")
        }
    }

    // MARK: the menus

    @objc func about(_ sender: Any?) {
        let s = Engine.shared.shown
        var lines = [Config.carried == nil ? "Opens and looks after the copy of Strata in \(Config.tilde(Config.checkout))."
                     : "Carries its own Strata\(Config.string("StrataCommit").map { " (\($0))" } ?? ""). Uses the Python environment and the library of the Strata installed in \(Config.tilde(Config.checkout)), and does not change that Strata."]
        if s.phase == .running { lines.append("Engine \(s.version), " + (s.owned ? "started by this application." : "started outside this application.")) }
        if !s.dataDir.isEmpty { lines.append("Your library: \(Config.tilde(s.dataDir))" + (Config.dataFolder == nil ? "" : " (chosen in the menu)")) }
        if let copy = Config.firstBackups[s.dataDir], FileManager.default.fileExists(atPath: copy) {
            lines.append("As it was before \(Config.appName) first opened it: \(Config.tilde(copy))")
        }
        let credits = NSAttributedString(string: lines.joined(separator: "\n"),
                                         attributes: [.font: NSFont.systemFont(ofSize: 11), .foregroundColor: NSColor.labelColor])
        #if STRATA_TEST
        TestChannel.note("about", lines.joined(separator: "\n"))
        #endif
        if Config.testHidden { return }
        NSApp.orderFrontStandardAboutPanel(options: [.credits: credits, .applicationName: Config.appName])
        NSApp.activate(ignoringOtherApps: true)
    }

    @objc func openStrata(_ sender: Any?) { main.show() }

    /// A Rebuild whose swap failed opened this (earlier) build again and left the reason in a note (build.sh --swap --note,
    /// V13 macos-app-3): it is said once, then removed.
    private func showRebuildNote() {
        let path = Config.rebuildNote
        guard let text = try? String(contentsOfFile: path, encoding: .utf8) else { return }
        try? FileManager.default.removeItem(atPath: path)
        let said = text.trimmingCharacters(in: .whitespacesAndNewlines)
        if said.isEmpty { return }
        Log.say("FAILED: rebuilding the application: \(said)")
        DispatchQueue.main.async { Ask.tell("rebuild_swap_failed", title: "The application could not be replaced", text: said) }
    }

    @objc func restartStrata(_ sender: Any?) {
        if closing { NSSound.beep(); return }
        let s = Engine.shared.shown
        main.show()
        var waits = false  // the engine runs and waits for its data folder: what it says then may be to restart it
        if case .working(_, _, let offers) = s.phase { waits = !offers.isEmpty }
        switch s.phase {
        case .working where waits && s.owned:
            Engine.shared.restart()
        case .working where !waits:
            NSSound.beep()  // it is starting already
        case .failed, .slow:
            startAgain("Restart Strata")
        case .running where !s.owned, .working:
            Ask.tell("restart_external", title: "Strata was started outside this application",
                     text: "Its engine was started from a terminal, so this application does not stop it. Stop it there (Control-C in that terminal window); "
                         + "this application then starts its own within a few seconds.")
        case .running:
            if let a = Engine.shared.desktopNow(timeout: 1.5)?["activity"] as? [String: Any], a["busy"] as? Bool == true {
                let n = Ask.choose("restart_busy", title: "Strata is still working",
                                   text: "\(a["sentence"] as? String ?? "") Restarting stops it, and it has to be started again.",
                                   buttons: ["Restart Anyway", "Cancel"], style: .warning)
                if n != 0 { return }
            }
            main.blankPage()
            Engine.shared.restart()
        }
    }

    @objc func checkConnections(_ sender: Any?) { main.go("/status#connections") }
    @objc func checkData(_ sender: Any?) { main.go("/status#data") }
    @objc func viewLogs(_ sender: Any?) { LogWindow.shared.show() }
    @objc func checkUpdates(_ sender: Any?) { UpdatesWindow.shared.show() }
    @objc func openSettings(_ sender: Any?) { main.go("/settings") }

    @objc func copyDiagnostics(_ sender: Any?) {
        Diagnostics.copy { _, full in
            Ask.tell("copied", title: full ? "Diagnostics copied" : "Diagnostics copied (short form)",
                     text: full ? "Paste them where you are asking for help. Credentials, e-mail addresses and your name have been removed."
                                : "The full report could not be produced, so this is the application's own state and log only. "
                                  + "What looks like a credential, an e-mail address or your name has been removed: read it before you pass it on.")
        }
    }

    @objc func quitAndStop(_ sender: Any?) {
        stopCollectionToo = true
        NSApp.terminate(nil)
    }

    @objc func reloadPage(_ sender: Any?) { if !closing { main.reload() } }
    @objc func goBack(_ sender: Any?) { if !closing { main.step(-1) } }
    @objc func goForward(_ sender: Any?) { if !closing { main.step(1) } }
    @objc func zoomIn(_ sender: Any?) { main.zoom(by: 0.1) }
    @objc func zoomOut(_ sender: Any?) { main.zoom(by: -0.1) }
    @objc func zoomReset(_ sender: Any?) { main.zoom(by: nil) }
    @objc func openInBrowser(_ sender: Any?) { main.openInBrowser() }

    @objc func openGitHub(_ sender: Any?) {
        var text = Config.remote
        if text.hasPrefix("git@github.com:") { text = "https://github.com/" + text.dropFirst("git@github.com:".count) }
        if text.hasSuffix(".git") { text = String(text.dropLast(4)) }
        // only the page's address goes to the browser: a name or token written into the remote, a query and a fragment do not
        guard text.hasPrefix("https://"), var parts = URLComponents(string: text) else { return }
        parts.user = nil
        parts.password = nil
        parts.query = nil
        parts.fragment = nil
        if let url = parts.url { NSWorkspace.shared.open(url) }
    }

    func validateMenuItem(_ item: NSMenuItem) -> Bool {
        let s = Engine.shared.shown
        if closing {  // while it closes, nothing that asks the engine for a page or for another start
            switch item.action {
            case #selector(openStrata(_:)), #selector(viewLogs(_:)), #selector(copyDiagnostics(_:)), #selector(about(_:)), #selector(openGitHub(_:)): break
            default: return item.action == #selector(NSApplication.terminate(_:))
            }
        }
        switch item.action {
        case #selector(reloadPage(_:)), #selector(openInBrowser(_:)), #selector(zoomIn(_:)), #selector(zoomOut(_:)), #selector(zoomReset(_:)):
            return s.phase == .running
        case #selector(goBack(_:)): return s.phase == .running && main.canStep(-1)
        case #selector(goForward(_:)): return s.phase == .running && main.canStep(1)
        case #selector(openGitHub(_:)): return Config.remote.contains("github.com")
        case #selector(chooseDataFolder(_:)): return !Engine.shared.isUpdating
        case #selector(useUsualDataFolder(_:)): return Config.dataFolder != nil && !Engine.shared.isUpdating
        default: return true
        }
    }

    /// "Quit and Stop Background Collection" is offered only while quitting would leave the engine collecting.
    func menuWillOpen(_ menu: NSMenu) {
        let s = Engine.shared.shown
        quitStopItem?.isHidden = !(s.owned && s.keepWhenClosed && s.phase == .running)
        Engine.shared.refreshDesktop { [weak self] _ in
            let s = Engine.shared.shown
            self?.quitStopItem?.isHidden = !(s.owned && s.keepWhenClosed && s.phase == .running)
        }
    }

    func applicationDockMenu(_ sender: NSApplication) -> NSMenu? {
        let m = NSMenu()
        m.addItem(item("Open \(Config.appName)", #selector(openStrata(_:))))
        m.addItem(item("Restart \(Config.appName)", #selector(restartStrata(_:))))
        m.addItem(item("View Diagnostic Logs…", #selector(viewLogs(_:))))
        return m
    }

    private func item(_ title: String, _ action: Selector?, _ key: String = "", _ mods: NSEvent.ModifierFlags = [.command], mine: Bool = true) -> NSMenuItem {
        let i = NSMenuItem(title: title, action: action, keyEquivalent: key)
        i.keyEquivalentModifierMask = mods
        if mine { i.target = self }
        return i
    }

    private func buildMenus() {
        let bar = NSMenu()
        func menu(_ title: String) -> NSMenu {
            let top = NSMenuItem()
            let m = NSMenu(title: title)
            top.submenu = m
            bar.addItem(top)
            return m
        }
        // the keys used here are ones a browser keeps for itself too, so the page loses none of its own shortcuts
        let name = Config.appName
        let app = menu(name)
        app.delegate = self
        app.addItem(item("About \(name)", #selector(about(_:))))
        app.addItem(.separator())
        app.addItem(item("Open \(name)", #selector(openStrata(_:)), "o"))
        app.addItem(item("Restart \(name)", #selector(restartStrata(_:))))
        app.addItem(.separator())
        app.addItem(item("Check Connection Status…", #selector(checkConnections(_:))))
        app.addItem(item("Check Historical Data Status…", #selector(checkData(_:))))
        app.addItem(item("View Diagnostic Logs…", #selector(viewLogs(_:))))
        app.addItem(item("Check for Updates…", #selector(checkUpdates(_:))))
        app.addItem(.separator())
        app.addItem(item("Settings…", #selector(openSettings(_:)), ","))
        app.addItem(item("Choose Data Folder…", #selector(chooseDataFolder(_:))))
        app.addItem(item("Use the Usual Data Folder", #selector(useUsualDataFolder(_:))))
        app.addItem(.separator())
        app.addItem(item("Hide \(name)", #selector(NSApplication.hide(_:)), "h", mine: false))
        app.addItem(item("Hide Others", #selector(NSApplication.hideOtherApplications(_:)), "h", [.command, .option], mine: false))
        app.addItem(item("Show All", #selector(NSApplication.unhideAllApplications(_:)), mine: false))
        app.addItem(.separator())
        let stop = item("Quit and Stop Background Collection", #selector(quitAndStop(_:)))
        stop.isHidden = true
        quitStopItem = stop
        app.addItem(stop)
        app.addItem(item("Quit \(name)", #selector(NSApplication.terminate(_:)), "q", mine: false))

        let file = menu("File")
        file.addItem(item("Close Window", #selector(NSWindow.performClose(_:)), "w", mine: false))

        let edit = menu("Edit")
        edit.addItem(item("Undo", Selector(("undo:")), "z", mine: false))
        edit.addItem(item("Redo", Selector(("redo:")), "z", [.command, .shift], mine: false))
        edit.addItem(.separator())
        edit.addItem(item("Cut", #selector(NSText.cut(_:)), "x", mine: false))
        edit.addItem(item("Copy", #selector(NSText.copy(_:)), "c", mine: false))
        edit.addItem(item("Paste", #selector(NSText.paste(_:)), "v", mine: false))
        edit.addItem(item("Select All", #selector(NSText.selectAll(_:)), "a", mine: false))

        let view = menu("View")
        view.addItem(item("Reload", #selector(reloadPage(_:)), "r"))
        view.addItem(item("Back", #selector(goBack(_:)), "["))
        view.addItem(item("Forward", #selector(goForward(_:)), "]"))
        view.addItem(.separator())
        view.addItem(item("Actual Size", #selector(zoomReset(_:)), "0"))
        view.addItem(item("Zoom In", #selector(zoomIn(_:)), "+"))
        view.addItem(item("Zoom Out", #selector(zoomOut(_:)), "-"))
        view.addItem(.separator())
        view.addItem(item("Open in Browser", #selector(openInBrowser(_:))))
        view.addItem(item("Enter Full Screen", #selector(NSWindow.toggleFullScreen(_:)), "f", [.command, .control], mine: false))

        let window = menu("Window")
        window.addItem(item("Minimize", #selector(NSWindow.performMiniaturize(_:)), "m", mine: false))
        window.addItem(item("Zoom", #selector(NSWindow.performZoom(_:)), mine: false))
        window.addItem(.separator())
        window.addItem(item("Bring All to Front", #selector(NSApplication.arrangeInFront(_:)), mine: false))
        NSApp.windowsMenu = window

        let help = menu("Help")
        help.addItem(item("View Diagnostic Logs…", #selector(viewLogs(_:))))
        help.addItem(item("Copy Diagnostics", #selector(copyDiagnostics(_:))))
        help.addItem(.separator())
        help.addItem(item("Strata on GitHub", #selector(openGitHub(_:))))
        NSApp.helpMenu = help

        NSApp.mainMenu = bar
    }
}
