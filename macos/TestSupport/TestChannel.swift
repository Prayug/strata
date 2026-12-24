// Only in a test copy of the application (macos/build.sh --test): a way for the lifecycle tests to see and drive it.
//
// The installed application does not contain this file. A test copy has another name, another bundle id, its own
// folders for state and logs, and names its own data folder; it answers every question from a file instead of showing a
// dialog, and leaves the clipboard and the browser of the person at the Mac alone.
//
// The channel is a folder (StrataTestDir in the test copy's Info.plist):
//   command.json   {"id": "7", "cmd": "state", "arg": ...}   written by the test, taken by the application
//   result-7.json  the answer
//   state.json     rewritten whenever the engine's state changes
//   answers.json   {"quit_busy": 0, ...}  which button a question gets (default: the last one, usually Cancel)
//   asked.jsonl    every question that was asked
#if STRATA_TEST
import AppKit
import WebKit

enum TestChannel {
    private static var dir = ""
    private static var timer: Timer?
    private static weak var app: AppDelegate?
    private static var notes: [[String]] = []

    static func start(_ delegate: AppDelegate) {
        guard let d = Config.testDir else {
            Log.say("a test copy needs StrataTestDir: closing")
            exit(2)
        }
        guard Config.extraEnv["STRATA_DATA_DIR"] != nil || Config.info["StrataTestRealData"] as? Bool == true else {
            Log.say("a test copy names its own data folder (or is built with --real-data, on purpose): closing")
            exit(2)
        }
        dir = d
        app = delegate
        try? FileManager.default.createDirectory(atPath: d, withIntermediateDirectories: true)
        let t = Timer(timeInterval: 0.15, repeats: true) { _ in poll() }
        RunLoop.main.add(t, forMode: .common)
        timer = t
        writeState()
    }

    private static func write(_ name: String, _ obj: Any) {
        let safe = JSONSerialization.isValidJSONObject(obj) ? obj : ["unprintable": "\(obj)"]
        guard let data = try? JSONSerialization.data(withJSONObject: safe, options: [.sortedKeys]) else { return }
        let tmp = dir + "/." + name + ".tmp"
        FileManager.default.createFile(atPath: tmp, contents: data)
        _ = rename(tmp, dir + "/" + name)
    }

    private static func answers() -> [String: Any] {
        guard let d = FileManager.default.contents(atPath: dir + "/answers.json") else { return [:] }
        return (try? JSONSerialization.jsonObject(with: d)) as? [String: Any] ?? [:]
    }

    /// Which button a question gets. Without an answer on file: the last one.
    static func answer(_ key: String, title: String, text: String, buttons: [String]) -> Int {
        let n = min(max(answers()[key] as? Int ?? buttons.count - 1, 0), buttons.count - 1)
        let line: [String: Any] = ["key": key, "title": title, "text": text, "buttons": buttons, "answer": n]
        if let d = try? JSONSerialization.data(withJSONObject: line), let h = FileHandle(forWritingAtPath: dir + "/asked.jsonl") ?? {
            FileManager.default.createFile(atPath: dir + "/asked.jsonl", contents: nil)
            return FileHandle(forWritingAtPath: dir + "/asked.jsonl")
        }() {
            h.seekToEndOfFile()
            h.write(d + Data("\n".utf8))
            try? h.close()
        }
        return n
    }

    static func preset(_ key: String) -> String? { answers()[key] as? String }

    static func savePath(_ suggested: String) -> URL? {
        guard let folder = preset("save_folder") else { return nil }
        return URL(fileURLWithPath: folder).appendingPathComponent(suggested)
    }

    static func note(_ kind: String, _ what: String) {
        notes.append([kind, what])
        writeState()
    }

    static func state() -> [String: Any] {
        let s = Engine.shared.shown
        var phase = "running", title = "", detail = ""
        switch s.phase {
        case .running: break
        case .working(let t, let d, _): (phase, title, detail) = ("working", t, d)
        case .failed(let t, let d, _): (phase, title, detail) = ("failed", t, d)
        case .slow(let t, let d): (phase, title, detail) = ("slow", t, d)
        }
        var lim = rlimit()
        getrlimit(RLIMIT_NOFILE, &lim)
        var out: [String: Any] = [
            "app_pid": Int(getpid()), "phase": phase, "title": title, "detail": detail, "port": s.port, "owned": s.owned, "pid": Int(s.pid),
            "generation": s.generation, "notice": s.notice ?? "", "version": s.version, "started": s.started, "data_dir": s.dataDir,
            "keep": s.keepWhenClosed, "nofile": Int(lim.rlim_cur), "notes": notes, "updating": Engine.shared.isUpdating,
        ]
        if let m = app?.main {
            out["url"] = m.web.url?.absoluteString ?? ""
            out["page_ready"] = m.pageReady
            out["window_visible"] = m.window.isVisible
            out["overlay_visible"] = !m.overlay.isHidden
            out["overlay_title"] = m.overlay.titleText
            out["overlay_detail"] = m.overlay.detailText
            out["overlay_buttons"] = m.overlay.buttonNames
            out["banner"] = m.banner.isHidden ? "" : (m.banner.text ?? "")
            out["banner_restart"] = !m.banner.isHidden && m.banner.offersRestart
            out["zoom"] = Double(m.web.pageZoom)
        }
        return out
    }

    static func writeState() {
        if dir.isEmpty { return }
        write("state.json", state())
    }

    private static func poll() {
        let path = dir + "/command.json"
        guard let d = FileManager.default.contents(atPath: path) else { return }
        try? FileManager.default.removeItem(atPath: path)
        guard let c = (try? JSONSerialization.jsonObject(with: d)) as? [String: Any], let id = c["id"] as? String, let cmd = c["cmd"] as? String else { return }
        run(cmd, c["arg"]) { result in write("result-\(id).json", result) }
    }

    private static func png(_ image: NSImage?, _ file: String) -> Bool {
        guard let tiff = image?.tiffRepresentation, let rep = NSBitmapImageRep(data: tiff), let data = rep.representation(using: .png, properties: [:]) else { return false }
        return FileManager.default.createFile(atPath: file, contents: data)
    }

    private static func run(_ cmd: String, _ arg: Any?, _ done: @escaping ([String: Any]) -> Void) {
        guard let app = app, let m = app.main else { done(["error": "not ready"]); return }
        let text = arg as? String ?? ""
        switch cmd {
        case "state":
            done(state())
        case "eval":  // the body of an async function, run in the page; its return value comes back
            m.web.callAsyncJavaScript(text, arguments: [:], in: nil, in: .page) { r in
                switch r {
                case .success(let v): done(JSONSerialization.isValidJSONObject(["value": v]) ? ["value": v] : ["value": "\(v)"])
                case .failure(let e): done(["error": "\(e)"])
                }
            }
        case "history":  // the window's own list of pages: those behind, the one shown, those ahead
            let l = m.web.backForwardList
            done(["back": l.backList.map { $0.url.absoluteString }, "current": l.currentItem?.url.absoluteString ?? "",
                  "forward": l.forwardList.map { $0.url.absoluteString }])
        case "page_pid":  // the process that draws the page: a test ends it, as the system does to a page that takes too much memory
            let name = "_webProcessIdentifier"
            let pid = m.web.responds(to: Selector((name))) ? ((m.web.value(forKey: name) as? NSNumber)?.intValue ?? 0) : 0
            done(["pid": pid])
        case "page_png":
            m.web.takeSnapshot(with: nil) { image, err in done(["ok": png(image, text), "error": err.map { "\($0)" } ?? ""]) }
        case "window_png":  // the application's own drawing (the start-up and error view); the page area may come out empty
            guard let v = m.window.contentView, let rep = v.bitmapImageRepForCachingDisplay(in: v.bounds) else { done(["ok": false]); return }
            v.cacheDisplay(in: v.bounds, to: rep)
            let ok = rep.representation(using: .png, properties: [:]).map { FileManager.default.createFile(atPath: text, contents: $0) } ?? false
            done(["ok": ok])
        case "menu":
            let actions: [String: Selector] = [
                "open": #selector(AppDelegate.openStrata(_:)), "restart": #selector(AppDelegate.restartStrata(_:)),
                "connections": #selector(AppDelegate.checkConnections(_:)), "data": #selector(AppDelegate.checkData(_:)),
                "logs": #selector(AppDelegate.viewLogs(_:)), "updates": #selector(AppDelegate.checkUpdates(_:)),
                "settings": #selector(AppDelegate.openSettings(_:)), "copy": #selector(AppDelegate.copyDiagnostics(_:)),
                "reload": #selector(AppDelegate.reloadPage(_:)), "zoom_in": #selector(AppDelegate.zoomIn(_:)), "zoom_reset": #selector(AppDelegate.zoomReset(_:)),
                "browser": #selector(AppDelegate.openInBrowser(_:)), "about": #selector(AppDelegate.about(_:)),
                "back": #selector(AppDelegate.goBack(_:)), "forward": #selector(AppDelegate.goForward(_:)),
                "choose_data": #selector(AppDelegate.chooseDataFolder(_:)), "usual_data": #selector(AppDelegate.useUsualDataFolder(_:)),
            ]
            guard let sel = actions[text] else { done(["error": "no such menu item"]); return }
            let item = NSMenuItem(title: text, action: sel, keyEquivalent: "")
            let enabled = app.validateMenuItem(item)
            if enabled { app.perform(sel, with: nil) }
            done(["ok": true, "enabled": enabled])
        case "menu_titles":
            app.menuWillOpen(NSMenu())
            onMain(after: 0.8) {
                let items = NSApp.mainMenu?.items.first?.submenu?.items ?? []
                var all: [[String]] = []
                for top in NSApp.mainMenu?.items ?? [] {
                    var names: [String] = []
                    for i in top.submenu?.items ?? [] where !i.isSeparatorItem {
                        var n = i.title
                        if i.isHidden { n += " (hidden)" }
                        if i.isAlternate { n += " (alternate)" }
                        if !i.keyEquivalent.isEmpty { n += " [" + String(i.keyEquivalentModifierMask.rawValue >> 16) + ":" + i.keyEquivalent + "]" }
                        names.append(n)
                    }
                    all.append([top.submenu?.title ?? "", names.joined(separator: " | ")])
                }
                let visible: [String] = items.filter { !$0.isSeparatorItem && !$0.isHidden }.map { $0.title }
                done(["titles": visible, "all": all])
            }
        case "press":
            done(["ok": m.overlay.press(text)])
        case "quit":
            done(["ok": true])
            onMain(after: 0.3) { NSApp.terminate(nil) }
        case "quit_stop":
            done(["ok": true])
            onMain(after: 0.3) { app.quitAndStop(nil) }
        case "close_window":
            m.window.performClose(nil)
            done(["visible": m.window.isVisible])
        case "reopen":
            _ = app.applicationShouldHandleReopen(NSApp, hasVisibleWindows: false)
            done(["visible": m.window.isVisible])
        case "wake":
            Engine.shared.wokeUp()
            done(["ok": true])
        case "logs_text":
            done(["text": LogWindow.shared.textNow])
        case "pasteboard":
            done(["text": Diagnostics.pasteboard.string(forType: .string) ?? ""])
        case "updates":
            UpdatesWindow.shared.check { done(["json": UpdatesWindow.shared.last ?? [:], "rows": UpdatesWindow.shared.rowsNow]) }
        case "updates_last":
            done(["json": UpdatesWindow.shared.last ?? [:], "rows": UpdatesWindow.shared.rowsNow])
        case "update_action":
            UpdatesWindow.shared.act(text)
            done(["ok": true])
        default:
            done(["error": "unknown command \(cmd)"])
        }
    }
}
#endif
