// The supervisor: finds Strata's engine or starts it, watches it, and ends what it started.
//
// Rules it keeps:
//   - It never starts an engine while another one holds the data folder (the server's own lock says so, or the lease names a
//     live server). It waits for that one to answer and uses it.
//   - "Mine" is the process whose id AND start time it recorded when it started it. Only that process, the group it leads
//     and the processes found under it are ever signalled. An engine started elsewhere (a terminal) is used and left alone.
//   - A slow engine is never killed for being slow. An engine that ended by itself is started again, at most three times in
//     five minutes. One that is silent for minutes gets buttons in the window: its owner decides, not a timer.
//   - An engine it did not start is used only when the process that answers is one of this user's and is the one listening
//     on that port, and never has a signal sent to it.
//
// Everything here runs on one background queue; the window is told through `onChange`, on the main thread, with a copy
// (`Shown`) of what it needs.
import AppKit
import Foundation

struct Health {
    let version: String
    let dataDir: String
    let pid: pid_t
    let started: String
    let standby: [String: Any]?
    let home: String    // the folder whose code it runs ("" from an engine before Strata 14)
    let desktop: Bool   // an application started it, not a terminal

    var startedEpoch: Double? { ISO8601DateFormatter().date(from: started)?.timeIntervalSince1970 }
}

struct Record: Codable {
    var pid: Int32
    var procStart: Double
    var port: Int
    var dataDir: String
    var keep: Bool?    // what its owner chose for "when Strata is closed", as last read from this engine
    var exe: String?   // the program the engine runs (the Python itself): what it left behind runs the same one
}

/// What the view over the page offers besides Try Again, the logs and Quit. (The name is the button's.)
enum Offer: String {
    case finish      // finish an update that was cut off
    case setup       // set up what Strata runs on, in Terminal
    case setupAnew   // the same, after the one that is there and does not work was put aside
    case data        // choose the data folder
    case usual       // back to the usual data folder
    case empty       // start with an empty library
    case without     // go on without the library's database, which is missing: a new, empty one is made
    case locate      // the copy of Strata is in another folder
}

enum Phase: Equatable {
    case working(String, String, offers: [Offer] = [])   // title, detail: a spinner (with offers: buttons at once)
    case running                                         // the page can be shown
    case failed(String, String, offers: [Offer])         // title, detail: buttons
    case slow(String, String)                            // an engine that has been starting for minutes: buttons, and it is still waited for
}

/// What the main thread knows about the engine.
struct Shown {
    var phase: Phase = .working("Starting Strata…", "")
    var port = 0
    var owned = false
    var pid: pid_t = 0
    var version = ""
    var started = ""
    var dataDir = ""
    var notice: String?
    var codeChanged = false     // Strata's files changed after this engine started (V13): the banner offers Restart
    var generation = 0          // goes up each time the engine becomes usable: the page is loaded again
    var keepWhenClosed = false  // the owner chose "keep collecting after I quit" (as last read from the engine)
}

final class Engine {
    static let shared = Engine()

    private let work = DispatchQueue(label: "strata.engine")
    private let exits = DispatchQueue(label: "strata.engine.exits")
    private let guardLock = NSLock()

    // the work queue's own
    private var port = 0
    private var owned = false
    private var enginePid: pid_t = 0
    private var health: Health?
    private var dataDir = ""
    private var phaseNow: Phase = .working("Starting Strata…", "")
    private var notice: String?        // about the interface (it could not be rebuilt)
    private var stallNotice: String?   // the engine is alive but has stopped answering
    private var codeNotice: String?    // Strata's files changed after the engine started (V13, macos-app-1)
    private var ticks = 0
    private var generation = 0
    private var record: Record?
    private var everHealthy = false
    private var stopping = false
    private var exitSource: DispatchSourceProcess?
    private var watchedPid: pid_t = 0
    private var timer: DispatchSourceTimer?
    private var unexpected: [Date] = []
    private var missed = 0
    private var activity: NSObjectProtocol?
    private var distrusted = Set<String>()   // what answered as Strata and was not believed: said once in the log
    private var keepHint: Bool?              // from the record of an engine found again: shown until the engine itself says

    // under guardLock
    private var quitting = false
    private var updating = false
    private var exited: [pid_t: Int32] = [:]
    private var asked = 0    // how often its owner asked for Strata to be started, or started again
    private var served = 0   // how many of those have been acted on

    // the main thread's own
    private(set) var shown = Shown()
    var onChange: ((Shown) -> Void)?

    var baseURL: URL? { shown.port > 0 ? URL(string: "http://127.0.0.1:\(shown.port)/") : nil }
    var isUpdating: Bool { guardLock.lock(); defer { guardLock.unlock() }; return updating }
    private var isQuitting: Bool { guardLock.lock(); defer { guardLock.unlock() }; return quitting }

    // MARK: what the rest of the application asks for (main thread)

    // A request to start (or start again) is numbered. The background queue may be in the middle of waiting for an engine
    // when one arrives: the wait sees it (askedAgain), acts on it, and the block queued for it then finds it done (take).
    private func ask() -> Int {
        guardLock.lock(); defer { guardLock.unlock() }
        asked += 1
        return asked
    }

    private func take(_ n: Int) -> Bool {
        guardLock.lock(); defer { guardLock.unlock() }
        if n <= served { return false }
        served = asked
        return true
    }

    private func askedAgain() -> Bool {
        guardLock.lock(); defer { guardLock.unlock() }
        if asked == served { return false }
        served = asked
        return true
    }

    func bringUp(_ why: String) {
        showNow(.working("Starting Strata…", ""))
        let n = ask()
        work.async { if self.take(n) { self.bringUpNow(why) } }
    }

    /// The usual data folder is not there, or the library's database is not, and its owner said to start with an empty one: only then is it made.
    func bringUpAnew(_ command: String, failed: String) {
        showNow(.working("Starting Strata…", ""))
        let n = ask()
        work.async {
            guard self.take(n) else { return }
            var why = ""
            switch Helper.run([command], seconds: 90) {
            case .success(let r) where r.json["ok"] as? Bool == true:
                Log.say("\(command) in \(r.json["data_dir"] as? String ?? ""), as its owner chose")
                self.bringUpNow("its owner chose to start with an empty one")
                return
            case .success(let r): why = r.json["error"] as? String ?? ""
            case .failure(let w): why = w
            }
            if !self.isQuitting { self.fail(failed, why, command == "new-folder" ? [.data, .empty] : self.dataOffers + [.without]) }
        }
    }

    /// Stop the engine this application started and start it again. `onlyIfSilent`: for Try Again after that engine failed
    /// to answer. If it answers by now it is used as it is: work may be running in it.
    func restart(onlyIfSilent: Bool = false) {
        showNow(.working(onlyIfSilent ? "Starting Strata…" : "Restarting Strata…", ""))
        let n = ask()
        work.async {
            guard self.take(n) else { return }
            if self.owned {
                if onlyIfSilent, self.enginePid > 0, self.port > 0, let h = self.getHealth(self.port, timeout: 3), h.pid == self.enginePid {
                    Log.say("the engine (process \(self.enginePid)) answers again: it is used as it is")
                } else {
                    self.stopOwnedNow(budget: 25)
                }
            }
            self.bringUpNow(onlyIfSilent ? "Try Again" : "restart")
        }
    }

    /// The application is closing. `keep`: leave the engine running (its owner chose to keep collecting); it is found again
    /// at the next start. What is still being prepared is ended either way. `patient`: an engine that has not finished
    /// starting is given longer than `budget` to end by itself (not when the Mac is logging out: there is no longer).
    func shutDown(keep: Bool, budget: Double, patient: Bool, then done: @escaping () -> Void) {
        guardLock.lock()
        quitting = true
        let busyUpdating = updating
        guardLock.unlock()
        let ended = Helper.endAll(sparingProtected: busyUpdating)
        if busyUpdating {  // the engine was stopped before the update began; the update itself is left to finish
            Log.say("quitting while an update is being installed: the update is left to finish")
            DispatchQueue.global().async {
                Helper.finish(ended, grace: 2)
                onMain(done)  // never from inside the call that asked: the reply to Quit is only heard once Quit is waiting for it
            }
            return
        }
        work.async {
            self.stopWatching()
            if self.owned && !keep {
                self.stopOwnedNow(budget: budget, patient: patient)
            } else if self.owned {
                Log.say("quitting; the engine (process \(self.enginePid)) is left running, as its owner chose")
            }
            Helper.finish(ended, grace: 2)
            onMain(done)
        }
    }

    /// The closing was called off (the application was opened again while it closed).
    func reopen() {
        guardLock.lock(); quitting = false; guardLock.unlock()
    }

    /// For the update: the engine is stopped, `between` runs (on the background queue), then Strata is brought up again.
    func stopThen(_ title: String, _ between: @escaping () -> Void) {
        showNow(.working(title, ""))
        work.async {
            if self.owned { self.stopOwnedNow(budget: 25) }
            self.phase(.working(title, "The engine is stopped while the new version is put in place. This takes about a minute."))
            self.guardLock.lock(); self.updating = true; self.guardLock.unlock()
            between()
            self.guardLock.lock(); self.updating = false; self.guardLock.unlock()
            if self.isQuitting { return }
            self.bringUpNow("after: \(title)")
        }
    }

    func wokeUp() {
        work.asyncAfter(deadline: .now() + 3) {
            Log.say("the Mac woke up: looking at the engine")
            self.unexpected.removeAll()
            self.missed = 0
            if self.phaseNow == .running { self.tick() }
        }
    }

    func describe() -> [String] {
        let s = shown
        var out = ["application \(Config.appName) \(Config.version) (\(Config.build)), "
                   + (Config.carried == nil ? "sources \(Config.sourceStamp.isEmpty ? "unknown" : Config.sourceStamp)"
                      : "carries \(Config.string("StrataCommit") ?? "code of no commit"), \(Config.string("StrataCodeStamp") ?? "")")]
        if let chosen = Config.dataFolder { out.append("data folder chosen in the menu: \(Config.tilde(chosen))") }
        switch s.phase {
        case .running:
            out.append("engine \(s.version): running on port \(s.port), process \(s.pid), "
                       + (s.owned ? "started by this application" : "started outside this application") + ", since \(s.started)")
        case .working(let t, let d, _): out.append("engine: \(t) \(d)")
        case .failed(let t, let d, _): out.append("engine: FAILED. \(t). \(d.replacingOccurrences(of: "\n", with: " | "))")
        case .slow(let t, let d): out.append("engine: NOT ANSWERING YET. \(t). \(d.replacingOccurrences(of: "\n", with: " | "))")
        }
        if let n = s.notice { out.append("notice: \(n)") }
        return out
    }

    /// GET /api/desktop: what is running in the engine and what its owner chose for "when Strata is closed". Blocks for
    /// at most `timeout` seconds; nil when the engine is not usable or does not answer.
    func desktopNow(timeout: Double) -> [String: Any]? {
        let s = shown
        guard s.phase == .running, s.port > 0, let r = Engine.request("GET", port: s.port, path: "/api/desktop", timeout: timeout), r.status == 200 else { return nil }
        if let w = r.json["when_closed"] as? [String: Any] { learned(keep: w["value"] as? String == "keep") }
        return r.json
    }

    /// Main thread: what the engine's owner chose for "when Strata is closed", as just read from the engine. It is kept
    /// with the record of the engine too, so that a later start of the application knows it before the engine has answered.
    private func learned(keep: Bool) {
        shown.keepWhenClosed = keep
        work.async {
            guard self.owned, var r = self.record, r.keep != keep else { return }
            r.keep = keep
            self.record = r
            self.saveRecord()
        }
    }

    /// The same, without holding the main thread up.
    func refreshDesktop(_ done: (([String: Any]?) -> Void)? = nil) {
        let s = shown
        guard s.phase == .running, s.port > 0 else { done?(nil); return }
        DispatchQueue.global().async {
            let r = Engine.request("GET", port: s.port, path: "/api/desktop", timeout: 2.5)
            onMain {
                let json = r?.status == 200 ? r?.json : nil
                if let w = json?["when_closed"] as? [String: Any] { self.learned(keep: w["value"] as? String == "keep") }
                done?(json)
            }
        }
    }

    func saveWhenClosed(_ value: String) {
        guard shown.port > 0 else { return }
        _ = Engine.request("PUT", port: shown.port, path: "/api/settings", body: ["settings": ["app.when_closed": value]], timeout: 4)
        learned(keep: value == "keep")
    }

    // MARK: asking the engine

    private static let session: URLSession = {
        let c = URLSessionConfiguration.ephemeral
        c.connectionProxyDictionary = [:]  // this computer only: never through a proxy
        c.requestCachePolicy = .reloadIgnoringLocalCacheData
        c.httpShouldSetCookies = false
        return URLSession(configuration: c)
    }()

    /// A blocking request to the engine on this computer.
    static func request(_ method: String, port: Int, path: String, body: [String: Any]? = nil, timeout: Double) -> (status: Int, json: [String: Any])? {
        guard let url = URL(string: "http://127.0.0.1:\(port)\(path)") else { return nil }
        var req = URLRequest(url: url, timeoutInterval: timeout)
        req.httpMethod = method
        if let body = body {
            req.httpBody = try? JSONSerialization.data(withJSONObject: body)
            req.setValue("application/json", forHTTPHeaderField: "content-type")
        }
        let done = DispatchSemaphore(value: 0)
        var out: (Int, [String: Any])?
        let task = session.dataTask(with: req) { data, resp, _ in
            if let http = resp as? HTTPURLResponse, let data = data {
                out = (http.statusCode, (try? JSONSerialization.jsonObject(with: data)) as? [String: Any] ?? [:])
            }
            done.signal()
        }
        task.resume()
        if done.wait(timeout: .now() + timeout + 1) == .timedOut {
            task.cancel()
            return nil
        }
        return out.map { (status: $0.0, json: $0.1) }
    }

    /// Does the engine on this port serve Strata's pages? One started from a terminal before the interface was built does
    /// not (every page is "not found" there), and stays that way until it is started again. No answer at all is not this
    /// question's business: the page's own loading says so then.
    private func servesPages(_ port: Int) -> Bool {
        guard let url = URL(string: "http://127.0.0.1:\(port)/") else { return true }
        var req = URLRequest(url: url, timeoutInterval: 4)
        req.httpMethod = "GET"
        let done = DispatchSemaphore(value: 0)
        var kind: String?
        let task = Engine.session.dataTask(with: req) { _, resp, _ in
            if let http = resp as? HTTPURLResponse { kind = (http.value(forHTTPHeaderField: "Content-Type") ?? "").lowercased() }
            done.signal()
        }
        task.resume()
        if done.wait(timeout: .now() + 5) == .timedOut {
            task.cancel()
            return true
        }
        return kind.map { $0.contains("html") } ?? true
    }

    private func getHealth(_ port: Int, timeout: Double) -> Health? {
        guard let r = Engine.request("GET", port: port, path: "/api/health", timeout: timeout), r.status == 200, r.json["ok"] as? Bool == true,
              let dir = r.json["data_dir"] as? String else { return nil }
        return Health(version: r.json["engine_version"] as? String ?? "", dataDir: dir, pid: pid_t(r.json["pid"] as? Int ?? 0),
                      started: r.json["started"] as? String ?? "", standby: r.json["standby"] as? [String: Any],
                      home: r.json["home"] as? String ?? "", desktop: r.json["desktop"] as? Bool == true)
    }

    // MARK: finding or starting the engine

    private struct Running {
        let pid: pid_t
        let port: Int?
    }

    private struct Where {
        let dataDir: String
        let home: String        // the copy of Strata the Python environment runs
        let running: [Running]
        let codeChanged: Double
        let updating: Bool      // an update of this copy is running (here or in a terminal)
        let unfinished: String  // why its code cannot be run as it stands: an update that was cut off, packages that are missing
    }

    private var whereState = ""   // what kind of answer the last one was ("data_missing", "data_unknown", "no_database", …): the work queue's own
    private var whereTitle = ""   // the title that came with it, if one did

    private func whereNow() -> Outcome<Where> {
        whereState = ""
        whereTitle = ""
        switch Helper.run(["where"], seconds: 45) {
        case .failure(let why): return .failure(why)
        case .success(let r):
            whereState = r.json["state"] as? String ?? ""
            whereTitle = r.json["title"] as? String ?? ""
            if r.json["new_library"] as? Bool == true, let dir = r.json["data_dir"] as? String, Config.opened.contains(dir) {
                whereState = "data_unknown"  // the helper sees no trace of a library there, and this application has shown one
                return .failure(r.json["question"] as? String ?? "Strata's data folder \(Config.tilde(dir)) is not there.")
            }
            guard r.json["ok"] as? Bool == true, let dir = r.json["data_dir"] as? String else {
                return .failure(r.json["error"] as? String ?? "The engine's code did not say where its data folder is.")
            }
            let running = (r.json["running"] as? [[String: Any]] ?? []).map { Running(pid: pid_t($0["pid"] as? Int ?? 0), port: $0["port"] as? Int) }
            return .success(Where(dataDir: dir, home: r.json["home"] as? String ?? "", running: running,
                                  codeChanged: r.json["code_changed"] as? Double ?? 0, updating: r.json["updating"] as? Bool == true,
                                  unfinished: r.json["unfinished"] as? String ?? ""))
        }
    }

    /// The same folder on this computer, however each path is spelled (a link on the way, another case of a letter).
    private func sameFolder(_ a: String, _ b: String) -> Bool {
        var x = stat(), y = stat()
        if stat(a, &x) == 0, stat(b, &y) == 0 { return x.st_dev == y.st_dev && x.st_ino == y.st_ino }
        return URL(fileURLWithPath: a).resolvingSymlinksInPath().path == URL(fileURLWithPath: b).resolvingSymlinksInPath().path
    }

    private func firstAnswer(_ ports: [Int]) -> (Int, Health)? {
        var seen = Set<Int>()
        for p in ports where p > 0 && seen.insert(p).inserted {
            if let h = getHealth(p, timeout: 2), sameFolder(h.dataDir, dataDir), trusted(p, h) { return (p, h) }
        }
        return nil
    }

    /// Anything on this computer can answer on a port and call itself Strata. An engine this application did not start is
    /// believed only when the process it names is a running one of this user's and is among those listening on that port.
    private func trusted(_ p: Int, _ h: Health) -> Bool { believed(p, h) ?? false }

    /// The same question with three answers: nil when it could not be found out just now (the programs listening on the
    /// port could not be listed), which is no reason to use the answer and none to conclude that the engine has gone.
    private func believed(_ p: Int, _ h: Health) -> Bool? {
        var why = ""
        var known = true
        if !Proc.mine(h.pid) {
            why = "is not a running program of this user"
        } else if let l = Proc.listeners(on: p) {
            if !l.contains(h.pid) { why = "is not listening on that port" }
        } else if !(record.map { $0.pid == h.pid && $0.port == p && Proc.same($0.pid, start: $0.procStart) } ?? false) {
            // who listens could not be asked: only this application's own engine, on the port it was started on, is believed then
            why = "could not be checked (the programs listening on that port could not be listed)"
            known = false
        }
        if why.isEmpty { return true }
        if distrusted.insert("\(p)/\(h.pid)/\(known)").inserted {
            Log.say("port \(p) answers as Strata for this data folder, but the process it names (\(h.pid)) \(why): it is not used")
        }
        return known ? false : nil
    }

    /// The engine this application started earlier, if that very process is still alive.
    private func myLiveRecord() -> Record? {
        guard let r = record, Proc.same(r.pid, start: r.procStart) else { return nil }
        return r
    }

    private func candidates(_ running: [Running]) -> [Int] {
        (myLiveRecord().map { [$0.port] } ?? []) + running.compactMap { $0.port } + [Config.ports[0]]
    }

    private enum Start {
        case running
        case again(skip: Int?)
        case asked              // its owner asked for a new start while it was starting: it was stopped
        case failed(String, String, [Offer])
        case quit
    }

    private func bringUpNow(_ why: String) {
        stopWatching()
        stopping = false
        stallNotice = nil
        if isQuitting { return }
        Log.say("bringing Strata up (\(why))")
        if let p = Config.checkoutProblem() {
            fail(p.title, p.detail, p.offers)
            return
        }
        if let why = Config.placeCode() {
            fail("\(Config.appName) could not be made ready", "The Strata it carries could not be copied to \(Config.tilde(Config.codeDir)): \(why)")
            return
        }
        phase(.working("Starting Strata…", ""))
        var skip = Set<Int>()
        var round = 0
        while round < 8 {
            round += 1
            if isQuitting { return }
            let w: Where
            switch whereNow() {
            case .failure(let why):
                if isQuitting { return }
                if whereState == "data_missing" {
                    // a folder named in .env or chosen in the menu that is not there (a disk not connected): nothing is started or created (macos-app-4)
                    fail("Strata's data folder is not there", why, dataOffers)
                } else if whereState == "data_unknown" {
                    // the usual folder is not there, and there was a library in it before, or that cannot be told: its owner decides (V14)
                    fail("Where is your Strata library?", why, [.data, .empty])
                } else if !whereTitle.isEmpty {
                    // the library is there and cannot be opened (a full disk, one that can only be read), or its database is missing (V14)
                    fail(whereTitle, why, dataOffers + (whereState == "no_database" ? [.without] : []))
                } else if why.contains("No module named"), !why.contains("No module named strata"), !why.contains("No module named 'strata") {
                    fail("Strata's Python environment is not complete", "Something Strata runs on is missing in \(Config.tilde(Config.checkout))/backend/.venv. \(Config.setupAdvice(anew: false))\n\n\(why)", [.setup])
                } else if why.contains("No module named") {
                    fail("Strata's Python environment does not find Strata",
                         "The Python environment in \(Config.tilde(Config.checkout))/backend/.venv cannot load Strata's code. That happens when the folder was "
                         + "moved or renamed after it was set up. \(Config.setupAdvice(anew: true)) If Strata is in another folder, choose Locate.\n\n\(why)", [.setupAnew, .locate])
                } else if why.contains("could not be started (") || why.contains("Library not loaded") {
                    fail("Strata's Python environment does not work on this Mac", "The Python in \(Config.tilde(Config.checkout))/backend/.venv cannot be run. "
                         + "\(Config.setupAdvice(anew: true))\n\n\(why)", [.setupAnew])
                } else {
                    fail("Strata could not be started", "Its engine could not be asked where its data is. \(why)")
                }
                return
            case .success(let x): w = x
            }
            if !w.home.isEmpty, !sameFolder(w.home, Config.codeRoot) {
                // the environment was made for another folder (this one is a copy of it, or was moved): starting it would run that other copy
                fail("Strata's Python environment belongs to another folder",
                     "The Python environment in \(Config.tilde(Config.checkout))/backend/.venv runs the copy of Strata in \(Config.tilde(w.home)), not the one in "
                     + "this folder. That happens when a folder is copied or moved after it was set up. \(Config.setupAdvice(anew: true)) Or choose Locate and "
                     + "point to the folder the environment belongs to.", [.setupAnew, .locate])
                return
            }
            if w.updating {
                // this copy is being rewritten (an update started in a terminal, or one this application left to finish): nothing is started on it
                Log.say("an update of this copy of Strata is running: waiting for it to finish")
                phase(.working("Strata is being updated…", "An update of this copy of Strata is running. Strata starts when it has finished."))
                let limit = Config.time("update_wait", 2400)
                let t0 = Proc.awake()
                var still = true
                while still && Proc.awake() - t0 < limit {
                    if isQuitting { return }
                    usleep(2_000_000)
                    if case .success(let again) = whereNow() { still = again.updating }
                }
                if isQuitting { return }
                if still {
                    fail("Strata is still being updated",
                         "An update of this copy of Strata has been running for \(Int(limit / 60)) minutes. The diagnostic log has what it wrote. "
                         + "Try Again waits for it once more.")
                    return
                }
                Log.say("the update has finished")
                phase(.working("Starting Strata…", ""))
                round -= 1  // waiting for an update is not an attempt
                continue
            }
            dataDir = w.dataDir
            loadRecord()
            if let r = record, !Proc.same(r.pid, start: r.procStart), r.procStart < Proc.bootTime() - 2 {
                // recorded before this Mac was last started: nothing of it runs, and its process ids belong to others now
                Log.say("the record of an engine from before this Mac was last started (process \(r.pid)) is dropped")
                removeRecord()
            }
            if let mine = myLiveRecord(), !sameFolder(mine.dataDir, dataDir) {
                // an engine of this application's is still serving ANOTHER data folder (the folder was changed since): it is ended
                Log.say("the engine started earlier (process \(mine.pid)) serves another data folder (\(mine.dataDir)): it is stopped")
                owned = true
                enginePid = mine.pid
                everHealthy = true
                stopOwnedNow(budget: 25)
                stopping = false
            }
            // From here on Quit and Restart Strata know the engine this application started earlier, whether or not it
            // answers; and they know of no other. (It has been up before, so it is not given a starting engine's patience.)
            health = nil
            if let mine = myLiveRecord() {
                owned = true
                enginePid = mine.pid
                port = mine.port
                everHealthy = true
                keepHint = mine.keep
            } else {
                owned = false
                enginePid = 0
            }
            publish()
            let holders = w.running.map { "process \($0.pid) port \($0.port.map(String.init) ?? "?")" }.joined(separator: ", ")
            Log.say("round \(round): data folder \(dataDir); holders: \(holders.isEmpty ? "none" : holders); my record: \(record.map { "process \($0.pid) port \($0.port)" } ?? "none")")

            // somebody already answers for this data folder: use it
            var found = firstAnswer(candidates(w.running))

            // a live holder that does not answer yet (it is starting, or restarting itself): wait for it, start nothing
            if found == nil, myLiveRecord() != nil || !w.running.isEmpty {
                let own = myLiveRecord() != nil
                let who = myLiveRecord().map { pid_t($0.pid) } ?? w.running[0].pid
                Log.say("process \(who) holds the data folder and does not answer yet: waiting for it")
                phase(.working("Starting Strata…", own
                               ? "Strata's engine is running (process \(who)) but does not answer yet. Waiting for it."
                               : "Strata's engine is already starting (process \(who)). Waiting for it to answer."))
                var cur = w.running
                var gone = false
                var looks = 0
                var startAgain = false
                var slow = false
                let limit = Config.time("holder_wait", 180)
                let slowAfter = min(45, limit / 2)
                let t0 = Proc.awake()
                while found == nil && !gone && Proc.awake() - t0 < limit {
                    if isQuitting { return }
                    if own, askedAgain() {
                        // Start Again: this application's own engine is stopped, and the next round starts a new one
                        Log.say("its owner asked for a new start while the engine (process \(who)) did not answer: it is stopped")
                        phase(.working("Restarting Strata…", ""))
                        stopOwnedNow(budget: 25, patient: false)
                        stopping = false
                        startAgain = true
                        break
                    }
                    usleep(1_000_000)
                    looks += 1
                    found = firstAnswer(candidates(cur))
                    if found == nil, looks % 4 == 0, case .success(let again) = whereNow() {
                        cur = again.running
                        gone = cur.isEmpty && myLiveRecord() == nil
                    }
                    if own, !slow, found == nil, !gone, Proc.awake() - t0 > slowAfter {
                        // this application's own engine, alive and silent: it is still waited for, but its owner gets
                        // something to read and buttons instead of a spinner
                        slow = true
                        let long = slowAfter >= 120 ? "\(Int(slowAfter / 60)) minutes" : "\(Int(slowAfter)) seconds"
                        Log.say("the engine this application started earlier (process \(who)) has not answered for \(long)")
                        phase(.slow("Strata's engine does not answer",
                                    "The engine this application started earlier (process \(who)) is running but has not answered for \(long). "
                                    + "It is waited for, and Strata opens by itself as soon as it answers. "
                                    + "Start Again stops it and starts a new one; work that was running in it has to be started again."))
                    }
                }
                if isQuitting { return }
                if startAgain {
                    round -= 1  // its owner asked for a new start: not a failed attempt
                    phase(.working("Starting Strata…", ""))
                    continue
                }
                if found == nil && !gone {
                    let long = limit >= 120 ? "\(Int(limit / 60)) minutes" : "\(Int(limit)) seconds"
                    if let mine = myLiveRecord() {
                        // this application's own engine: it can be stopped from here (Try Again does, unless it answers by then)
                        fail("Strata's engine does not answer",
                             "The engine this application started earlier (process \(mine.pid)) is running but has not answered for \(long). "
                             + "Try Again looks once more; if it still does not answer, it is stopped and a new one is started, and work "
                             + "that was running in it has to be started again.")
                    } else {
                        fail("Strata is already running, but it does not answer",
                             "Process \(who) has held Strata's data folder for \(long) without answering. This application starts no second engine on the same folder. "
                             + "If that process is a terminal's \"strata serve\", stop it there (Control-C) and choose Try Again.")
                    }
                    return
                }
                if found == nil { continue }  // the holder has gone: look again from the start
            }

            // the usual port is taken by something that says nothing: a server that is restarting itself gets a moment
            if found == nil, !Proc.portIsFree(Config.ports[0]) {
                let t0 = Date()
                while found == nil && Date().timeIntervalSince(t0) < 12 {
                    if isQuitting { return }
                    usleep(1_000_000)
                    found = firstAnswer([Config.ports[0]])
                }
                if found == nil {
                    let who = Proc.listener(on: Config.ports[0]).map { "\($0.name), process \($0.pid)" } ?? "another program"
                    Log.say("port \(Config.ports[0]) is used by \(who), which is not Strata on this data folder: another port is used")
                }
            }

            if let (p, h) = found {
                if adopt(port: p, health: h, codeChanged: w.codeChanged) { return }
                continue  // an engine of ours that ran old code was stopped: start a new one
            }

            // nobody holds the data folder: start the engine
            if !w.unfinished.isEmpty {  // an engine that runs was never kept from it, but none is started on code that is not whole
                if Config.carried == nil {
                    fail("Strata is not completely installed", "\(w.unfinished) Finish the Update installs what is missing: it takes about a minute and needs the internet. "
                         + "Your data is not touched.", [.finish])
                } else {
                    fail("Strata's Python environment is not complete", "\(w.unfinished) \(Config.setupAdvice(anew: false))", [.setup])
                }
                return
            }
            if !firstBackup() { return }
            cleanLeftovers()
            Config.clearOldCode()
            prepareInterface()
            if isQuitting { return }
            guard let p = Config.ports.first(where: { !skip.contains($0) && Proc.portIsFree($0) }) else {
                fail("No free port for Strata", "The ports Strata uses (\(Config.ports.map(String.init).joined(separator: ", "))) are all taken by other programs.")
                return
            }
            switch startOwn(port: p) {
            case .running, .quit: return
            case .again(let s):
                if let s = s { skip.insert(s) }
            case .asked:
                round -= 1  // its owner asked for a new start: not a failed attempt
                phase(.working("Starting Strata…", ""))
            case .failed(let title, let detail, let offers):
                fail(title, detail, offers)
                return
            }
        }
        fail("Strata could not be started", "Starting was tried several times and each time something else took its place. The diagnostic log has the steps.")
    }

    /// An application that carries a newer Strata makes one copy of the library before that Strata first opens it, so that the
    /// library as the installed one left it can be put back. Never again for the same library. False: it could not be made,
    /// and nothing is started.
    private func firstBackup() -> Bool {
        guard Config.carried != nil, Config.firstBackups[dataDir] == nil else { return true }
        phase(.working("Making a copy of your library…", "\(Config.appName) opens this library for the first time. It first copies your research, without the market files, "
                       + "so that you can go back. This happens once."))
        var why = ""
        switch Helper.run(["first-backup", "--into", Config.backupDir], seconds: 7200) {
        case .success(let r):
            if r.json["ok"] as? Bool == true {
                let path = r.json["backup"] as? String ?? ""
                Log.say(path.isEmpty ? "there was nothing to copy before the first opening of \(dataDir)" : "a copy of the library in \(dataDir), as it was before its first opening here, is in \(path)")
                phase(.working("Starting Strata…", ""))
                return true
            }
            why = r.json["error"] as? String ?? ""
        case .failure(let w): why = w
        }
        if !isQuitting {
            fail("\(Config.appName) has not opened your library", "Before it opens a library for the first time it makes a copy of it in \(Config.tilde(Config.backupDir)), and that did not work: \(why) "
                 + "Your library was not changed.")
        }
        return false
    }

    private var dataOffers: [Offer] { Config.dataFolder == nil ? [.data] : [.data, .usual] }

    /// Whose engine answers, when it does not run the code this application runs: a sentence's subject, or nil. One before
    /// Strata 14 does not say which code it runs: the usual application takes it for its own copy's, as before, and one that
    /// carries its code knows that it is not.
    private func otherCopy(_ h: Health) -> String? {
        if h.home.isEmpty { return Config.carried == nil ? nil : "The installed Strata" }
        if sameFolder(h.home, Config.codeRoot) || h.home.hasPrefix(Config.codeDir + "/") { return nil }
        let carrier = h.home.components(separatedBy: "/Library/Application Support/")  // the code an application carries runs from its support folder: it goes by that name
        if carrier.count == 2, let at = carrier[1].range(of: "/Code/") { return String(carrier[1][..<at.lowerBound]) }
        return "The Strata in \(Config.tilde(h.home))"
    }

    /// Use an engine that answers. True when it is being used; false when it was this application's own engine running
    /// code older than what is on disk, which was stopped so that a new one starts.
    private func adopt(port p: Int, health h: Health, codeChanged: Double) -> Bool {
        let mine = record.map { $0.pid == h.pid && Proc.same($0.pid, start: $0.procStart) } ?? false
        if !mine, let other = myLiveRecord() {
            // another engine answers for the data folder while the one this application started earlier is alive and
            // silent: that one is stopped rather than forgotten
            Log.say("process \(h.pid) answers for the data folder; the engine this application started earlier (process \(other.pid)) does not: it is stopped")
            owned = true
            enginePid = other.pid
            everHealthy = true
            stopOwnedNow(budget: 25)
            stopping = false
        }
        if !mine, let other = otherCopy(h) {
            // the engine of another copy is neither used (its pages and calculations are not this one's) nor stopped (work may be running in it)
            Log.say("process \(h.pid) on port \(p) is the engine of another copy of Strata (\(h.home.isEmpty ? "one before 14" : h.home), engine \(h.version)): it is not used and not stopped")
            fail("Another Strata is open",
                 "\(other) (engine \(h.version)) is using your data folder \(Config.tilde(dataDir)). Only one Strata can use it at a time, so \(Config.appName) has not started and has changed nothing. "
                 + (h.desktop ? "Open the other one and quit it from its Strata menu: with Quit and Stop Background Collection when that is there, otherwise with Quit Strata."
                    : "It was started from a terminal: stop it there with Control-C.") + " Then choose Try Again.")
            return true
        }
        port = p
        health = h
        owned = mine
        enginePid = h.pid
        everHealthy = true
        let older = !h.home.isEmpty && !sameFolder(h.home, Config.codeRoot)  // started by an earlier build of this application
        if mine, let started = h.startedEpoch, older || codeChanged > started + 2, idle(port: p) {
            Log.say("the engine (process \(h.pid)) was started before Strata's code was last changed: it is started again")
            phase(.working("Starting Strata…", "Strata's code has changed since its engine was started, so the engine is started again."))
            stopOwnedNow(budget: 25)
            stopping = false
            return false
        }
        if !mine { removeRecord() }
        Log.say("using the engine that is running: process \(h.pid) on port \(p), " + (mine ? "started by this application earlier" : "started outside this application"))
        prepareInterface()
        if isQuitting { return true }
        if !mine, !servesPages(p) {
            fail("Strata is running, but without its interface",
                 "The engine that is running (process \(h.pid)) was started from a terminal before Strata's interface was built, so it has no pages to show. "
                 + "Stop it in its terminal (Control-C), then choose Try Again: this application then starts Strata itself.")
            return true
        }
        finishStart()
        return true
    }

    private func idle(port p: Int) -> Bool {
        guard let r = Engine.request("GET", port: p, path: "/api/desktop", timeout: 2.5), r.status == 200,
              let a = r.json["activity"] as? [String: Any] else { return false }
        return a["busy"] as? Bool == false
    }

    private func startOwn(port p: Int) -> Start {
        Log.rotate(Config.engineLog, over: 5_000_000)
        let fm = FileManager.default
        if !fm.fileExists(atPath: Config.engineLog) { fm.createFile(atPath: Config.engineLog, contents: nil, attributes: [.posixPermissions: 0o600]) }
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        Log.append(Config.engineLog, "\n==== \(f.string(from: Date())) the Strata application \(Config.version) starts the engine on port \(p) ====\n")
        let header = Log.size(Config.engineLog)  // what an earlier engine wrote above this line says nothing about this one
        phase(.working("Starting Strata…", ""))
        let started = Proc.start(Config.python, ["-m", "strata.cli", "serve", "--host", "127.0.0.1", "--port", "\(p)"],
                                 env: Config.childEnv(port: p), cwd: Config.checkout, output: .appendTo(Config.engineLog))
        let pid: pid_t
        switch started {
        case .failure(let why): return .failed("Strata's engine could not be started", "\(Config.tilde(Config.python)): \(why). \(Config.setupAdvice(anew: true))", [.setupAnew])
        case .success(let s): pid = s.pid
        }
        _ = takeExit(pid)  // what an earlier process with this number left behind is not this one's end
        let born = Proc.one(pid)?.start ?? Date().timeIntervalSince1970
        record = Record(pid: pid, procStart: born, port: p, dataDir: dataDir, keep: nil, exe: nil)
        saveRecord()
        port = p
        owned = true
        enginePid = pid
        everHealthy = false
        health = nil
        watchExit(of: pid)
        Log.say("started the engine: process \(pid) on port \(p)")
        publish()  // the window knows from here on that there is an engine of this application's to stop
        let t0 = Proc.awake()
        var said = false
        var slow = false
        let slowAfter = Config.time("slow_start", 180)
        while true {
            if let code = takeExit(pid) {
                let tail = Log.tail(Config.engineLog, lines: 14, from: header)
                let text = tail.joined(separator: "\n")
                removeRecord()
                owned = false
                enginePid = 0
                stopWatching()
                cleanGroup(pid, since: born, recorded: [])
                Log.say("the engine (process \(pid)) ended while starting, code \(code)")
                if isQuitting { return .quit }
                if code == 4 || text.contains("NOT STARTED.") { return .again(skip: nil) }  // another server took the data folder first: use that one
                if text.lowercased().contains("address already in use") { return .again(skip: p) }
                let last = tail.suffix(8).map(Scrub.clean).joined(separator: "\n")
                if text.contains("ModuleNotFoundError: ") || text.contains("ImportError: ") {
                    // a part that is there and cannot be loaded (made for another kind of Mac, or for a Python that has changed) is not put right by adding to it
                    let bad = text.contains("dlopen(") || text.contains("Library not loaded")
                    return .failed("Strata's Python environment does not work", "Something Strata runs on is missing there or does not fit. \(Config.setupAdvice(anew: bad))\n\n" + last, [bad ? .setupAnew : .setup])
                }
                return .failed("Strata's engine stopped while it was starting", "It ended with code \(code). The last lines it wrote:\n\n" + last, [])
            }
            if isQuitting { return .quit }
            if askedAgain() {
                Log.say("its owner asked for a new start while the engine (process \(pid)) was still starting: it is stopped")
                phase(.working("Restarting Strata…", ""))
                stopOwnedNow(budget: 25, patient: false)  // its owner asked for another one: it is not given a starting engine's patience
                stopping = false
                return isQuitting ? .quit : .asked
            }
            if let h = getHealth(p, timeout: 1.5), h.pid == pid, sameFolder(h.dataDir, dataDir), trusted(p, h) {
                health = h
                everHealthy = true
                Log.say("the engine answers after \(String(format: "%.1f", Proc.awake() - t0)) s")
                finishStart()
                return .running
            }
            if !said && Proc.awake() - t0 > min(40, slowAfter / 2) {
                said = true
                phase(.working("Starting Strata…", "This is taking longer than usual. The first start after an update can take a minute or two."))
            }
            if !slow && Proc.awake() - t0 > slowAfter {
                // alive and silent for minutes: it is still waited for (and never ended for being slow), but its owner gets
                // something to read and buttons instead of a spinner that may never stop
                slow = true
                let long = slowAfter >= 120 ? "\(Int(slowAfter / 60)) minutes" : "\(Int(slowAfter)) seconds"
                Log.say("the engine (process \(pid)) has been starting for \(long) without answering")
                let tail = Log.tail(Config.engineLog, lines: 6, from: header).map(Scrub.clean).joined(separator: "\n")
                phase(.slow("Strata's engine is still starting",
                            "It has not answered for \(long). It is left to it, and Strata opens by itself as soon as it answers. "
                            + "Start Again stops it and starts it afresh." + (tail.isEmpty ? "" : " The last lines it wrote:\n\n" + tail)))
            }
            usleep(250_000)
        }
    }

    /// The engine answers. If another copy of Strata on the other side of a container boundary holds the data folder, the
    /// engine says so and waits by itself: the window shows its sentence until that is over.
    private func finishStart() {
        // The program the engine runs is written down once it answers, not when it is started: a Python that starts
        // through a launcher (a framework build) has become its final program by then, the one its workers run too.
        if owned, enginePid > 0, record?.pid == enginePid, let exe = Proc.path(enginePid), record?.exe != exe {
            record?.exe = exe
            saveRecord()
        }
        watch()
        showStandbyOrRun()
    }

    private func showStandbyOrRun() {
        if let s = health?.standby {
            let starting = s["starting"] as? Bool == true
            let msg = s["message"] as? String ?? "Another copy of Strata holds the data folder."
            // a folder that went away while the engine runs (V14) is waited for, and its owner can choose another one meanwhile
            phase(.working(starting ? "Starting Strata…" : "Waiting for Strata's data folder…", msg, offers: s["gone"] as? Bool == true ? dataOffers : []))
        } else {
            if !Config.opened.contains(dataDir) { Config.opened.append(dataDir) }
            phase(.running)
        }
    }

    private func prepareInterface() {
        guard case .success(let check) = Helper.run(["interface", "--check"], seconds: 60) else { return }
        let state = check.json["state"] as? String ?? ""
        if state == "current" {
            setNotice(nil)
            return
        }
        if isQuitting { return }
        Log.say("the interface is \(state): building it")
        phase(.working("Preparing Strata's interface…", "The interface is built again because its source files changed. This takes about half a minute, "
                       + "or a few minutes when what it is built with has to be installed first, and happens only then."))
        switch Helper.run(["interface"], seconds: 1500) {
        case .failure(let why):
            if !isQuitting { setNotice("The interface could not be rebuilt. \(why)") }
        case .success(let r):
            let now = r.json["state"] as? String ?? ""
            let detail = r.json["detail"] as? String ?? ""
            Log.say("interface: \(now). \(detail)")
            setNotice(now == "built" || now == "current" ? nil : detail)
        }
    }

    // MARK: watching

    private func watch() {
        missed = 0
        ticks = 0
        codeNotice = nil  // an engine (re)started or found: what was said of the one before does not apply to it
        if enginePid > 0 { watchExit(of: enginePid) }
        timer?.cancel()
        let t = DispatchSource.makeTimerSource(queue: work)
        t.schedule(deadline: .now() + 5, repeating: 5, leeway: .seconds(1))
        t.setEventHandler { [weak self] in self?.tick() }
        t.resume()
        timer = t
        if owned && activity == nil {
            // the engine works for its owner whether or not this window is in front: macOS must not slow this application down with it
            activity = ProcessInfo.processInfo.beginActivity(options: [.userInitiatedAllowingIdleSystemSleep], reason: "Strata's engine is running")
        }
    }

    private func stopWatching() {
        timer?.cancel()
        timer = nil
        exitSource?.cancel()
        exitSource = nil
        watchedPid = 0
        if let a = activity {
            ProcessInfo.processInfo.endActivity(a)
            activity = nil
        }
    }

    /// How a process ended, if it is this application's own child and has ended (which also lets the system forget it).
    private func collect(_ pid: pid_t) -> Int32 {
        var status: Int32 = 0
        guard waitpid(pid, &status, WNOHANG) == pid else { return -1 }
        let sig = status & 0x7f
        return sig == 0 ? (status >> 8) & 0xff : 128 + sig
    }

    private func watchExit(of pid: pid_t) {
        if watchedPid == pid, exitSource != nil { return }
        exitSource?.cancel()
        watchedPid = pid
        let src = DispatchSource.makeProcessSource(identifier: pid, eventMask: .exit, queue: exits)
        src.setEventHandler { [weak self] in
            guard let self = self else { return }
            let code = self.collect(pid)
            self.guardLock.lock()
            if self.exited[pid] == nil || code >= 0 { self.exited[pid] = code }
            self.guardLock.unlock()
            src.cancel()
            self.work.async { self.engineEnded(pid) }
        }
        src.resume()
        exitSource = src
        if !Proc.alive(pid) {  // it ended before anybody was listening
            let code = collect(pid)
            guardLock.lock()
            if exited[pid] == nil || code >= 0 { exited[pid] = code }
            guardLock.unlock()
            work.async { self.engineEnded(pid) }
        }
    }

    private func takeExit(_ pid: pid_t) -> Int32? {
        guardLock.lock(); defer { guardLock.unlock() }
        return exited.removeValue(forKey: pid)
    }

    private func tick() {
        guard !stopping, !isQuitting, port > 0, timer != nil else { return }
        let got = getHealth(port, timeout: 4)
        // the engine that is known is believed for as long as it lives (nobody else can listen on its port meanwhile);
        // any other process that answers is looked at first
        var good = false
        if let h = got, sameFolder(h.dataDir, dataDir) {
            if h.pid == enginePid {
                good = Proc.alive(enginePid)
            } else if otherCopy(h) != nil {
                good = false  // another copy of Strata took the port and the folder: its pages are not shown here (adopt says so)
            } else if let b = believed(port, h) {
                good = b
            } else {
                return  // who listens could not be asked just now (a busy Mac): nothing is concluded from this look
            }
        }
        if let h = got, good {
            missed = 0
            if stallNotice != nil {
                Log.say("the engine answers again")
                stallNotice = nil
                publish()
            }
            if h.pid != enginePid && h.pid > 0 {
                // another process answers on this port now: a server in a terminal that restarted itself
                Log.say("the engine on port \(port) is now process \(h.pid) (was \(enginePid))")
                enginePid = h.pid
                owned = record.map { $0.pid == h.pid && Proc.same($0.pid, start: $0.procStart) } ?? false
                watchExit(of: h.pid)
            }
            let was = health
            if was?.pid != h.pid || was?.started != h.started { ticks = 0 }  // another engine: its code is looked at at once
            ticks += 1
            if ticks % 12 == 1 { lookAtCode(h.pid) }  // about once a minute: has the code on disk changed under the engine?
            health = h
            if (was?.standby != nil) != (h.standby != nil) || phaseNow != .running {
                showStandbyOrRun()
            } else if was?.pid != h.pid || was?.started != h.started {
                publish()
            }
            return
        }
        if let h = got, !owned {
            // the engine that was started elsewhere has gone, and something else answers on its port now (a Strata for
            // another data folder, or a program that only says it is this one): the window must not go on showing that
            Log.say("port \(port) is now answered by process \(h.pid) for \(sameFolder(h.dataDir, dataDir) ? "this data folder, but not by a program that is believed" : "another data folder"): Strata is started anew")
            phase(.working("Starting Strata…", "The engine that was running has gone, and another program answers in its place. Strata starts its own."))
            bringUpNow("another program answers on the engine's port")
            return
        }
        missed += 1
        if missed == 6, Proc.alive(enginePid) {
            // alive and silent for half a minute: it is not ended for that (it may be busy), but its owner is told
            Log.say("the engine (process \(enginePid)) has not answered for half a minute")
            stallNotice = owned
                ? "Strata's engine has not answered for half a minute. If the page stays stuck, choose Restart Strata in the Strata menu."
                : "Strata's engine has not answered for half a minute. It was started from a terminal: if the page stays stuck, restart it there."
            publish()
        }
        if owned {
            if !Proc.alive(enginePid) { engineEnded(enginePid) }  // otherwise it is busy, and is left to it
            return
        }
        // gone when nobody holds the data folder any more. A port that is free says so at the second look; one that stays
        // taken (by the terminal's restarting server, or by another program altogether) is asked about every half minute.
        if missed >= 2, Proc.portIsFree(port) || missed % 6 == 0, case .success(let w) = whereNow(), w.running.isEmpty {
            Log.say("the engine that was started outside this application has gone: starting one")
            phase(.working("Starting Strata…", "The engine that was running had been started outside this application and has stopped. Strata starts its own."))
            bringUpNow("the engine started elsewhere has gone")
        }
    }

    /// The engine's workers and Claude Code tool servers import the code that is on disk when they start, so after an edit,
    /// a pull or an update they would not run the code the engine runs. The engine knows which code it started with
    /// (GET /api/desktop `code`); when the files differ, its owner is told above the page and offered Restart (V13, macos-app-1).
    private func lookAtCode(_ pid: pid_t) {
        guard let r = Engine.request("GET", port: port, path: "/api/desktop", timeout: 3), r.status == 200,
              let code = r.json["code"] as? [String: Any] else { return }  // an older engine says nothing about it
        let older = owned && health.map { !$0.home.isEmpty && !sameFolder($0.home, Config.codeRoot) } == true  // it was working when a newer build of the application was opened
        let changed = older || code["changed"] as? Bool == true
        let text: String? = changed
            ? (older ? "This application is newer than the engine that was still working when it was opened: restart Strata to use the new one."
                     : owned ? (code["sentence"] as? String ?? "Strata's files changed after it started: restart Strata to use them.")
                     : "Strata's files changed after its engine was started from a terminal: restart it there to use them.")
            : nil
        if text != codeNotice {
            Log.say(changed ? "Strata's files changed after the engine (process \(pid)) started: \(code["started"] as? String ?? "?") then, \(code["now"] as? String ?? "?") now"
                            : "the code on disk is the engine's again")
            codeNotice = text
            publish()
        }
    }

    private func engineEnded(_ pid: pid_t) {
        guard pid == enginePid, !stopping, !isQuitting else { return }
        guard owned else {
            _ = takeExit(pid)
            missed = max(missed, 1)  // an engine started elsewhere: the next looks decide whether it has gone or is only restarting
            return
        }
        guard timer != nil else { return }  // while it is starting, startOwn itself sees the end
        let code = takeExit(pid) ?? -1
        Log.say("the engine (process \(pid)) ended by itself" + (code >= 0 ? " with code \(code)" : ""))
        stopWatching()
        owned = false
        enginePid = 0
        health = nil
        cleanGroup(pid, since: record?.pid == pid ? record?.procStart ?? 0 : Date().timeIntervalSince1970, recorded: [])
        removeRecord()
        unexpected = unexpected.filter { $0 > Date().addingTimeInterval(-300) } + [Date()]
        if unexpected.count > 3 {
            let tail = Log.tail(Config.engineLog, lines: 10).map(Scrub.clean).joined(separator: "\n")
            fail("Strata's engine keeps stopping", "It ended by itself four times in five minutes, so it is not started again automatically. The last lines it wrote:\n\n\(tail)")
            return
        }
        phase(.working("Restarting Strata…", "Strata's engine stopped unexpectedly and is being started again. Work that was running has to be started again."))
        bringUpNow("the engine ended by itself")
    }

    // MARK: stopping

    /// End the engine this application started. Blocks. The engine is asked to stop and given `budget` seconds (one that has
    /// not finished starting is given longer: it may be bringing its data folder up to date); then whatever is left of its
    /// group, and of the processes found under it, is ended.
    private func stopOwnedNow(budget: Double, patient: Bool = true) {
        guard owned, enginePid > 0 else { return }
        stopping = true
        stopWatching()
        let pid = enginePid
        defer {
            owned = false
            enginePid = 0
            health = nil
            removeRecord()
        }
        guard let rec = record, rec.pid == pid, !Proc.alive(pid) || Proc.same(pid, start: rec.procStart) else {
            Log.say("process \(pid) is not the engine this application recorded: it is left alone")
            return
        }
        let under = Proc.descendants(of: pid)
        Log.say("stopping the engine (process \(pid), \(under.count) under it)")
        if Proc.alive(pid) { kill(pid, SIGTERM) }
        let wait = everHealthy || !patient ? budget : max(budget, 90)
        let until = Proc.awake() + wait
        while Proc.alive(pid) && Proc.awake() < until { usleep(100_000) }
        if Proc.alive(pid) { Log.say("the engine did not end within \(Int(wait)) s: it is ended by force") }
        cleanGroup(pid, since: rec.procStart, recorded: under)
        _ = collect(pid)
        _ = takeExit(pid)
        Log.say("the engine has stopped")
    }

    /// `since`: when the engine itself was started. Nothing older than that in its group is the engine's.
    private func cleanGroup(_ pgid: pid_t, since: Double, recorded: [ProcInfo], only: ((ProcInfo) -> Bool)? = nil) {
        let n = Proc.endLeftovers(group: pgid, since: since, recorded: recorded, grace: 2, only: only)
        if n > 0 { Log.say("ended \(n) process(es) the engine left behind") }
    }

    /// Before a new engine starts: what an earlier one of this application left behind (it was killed while the
    /// application was not running). The record is dropped. Its process id belongs to nobody now, so what is still in the
    /// group of that number, was started after the engine and runs Python is the engine's own work that outlived it: that
    /// is ended. (A record from before the Mac was last started has been dropped already: bringUpNow.)
    private func cleanLeftovers() {
        guard let r = record else { return }
        if Proc.same(r.pid, start: r.procStart) { return }  // it is alive: not a leftover
        if !Proc.alive(r.pid) {
            // the same Python the engine itself ran (its workers do); a note from before that was written down goes by the name alone
            cleanGroup(r.pid, since: r.procStart, recorded: [], only: { p in
                guard p.name.lowercased().contains("python") else { return false }
                guard let exe = r.exe, !exe.isEmpty else { return true }
                return Proc.path(p.pid) == exe
            })
        }
        removeRecord()
    }

    // MARK: the record of the engine this application started

    private func loadRecord() {
        guard let d = FileManager.default.contents(atPath: Config.recordFile), let r = try? JSONDecoder().decode(Record.self, from: d) else {
            record = nil
            return
        }
        record = r
    }

    private func saveRecord() {
        guard let r = record, let d = try? JSONEncoder().encode(r) else { return }
        let tmp = Config.recordFile + ".tmp"
        FileManager.default.createFile(atPath: tmp, contents: d, attributes: [.posixPermissions: 0o600])
        _ = rename(tmp, Config.recordFile)
    }

    private func removeRecord() {
        record = nil
        try? FileManager.default.removeItem(atPath: Config.recordFile)
    }

    // MARK: telling the window

    private func phase(_ p: Phase) {
        if p == .running && phaseNow != .running { generation += 1 }
        phaseNow = p
        publish()
    }

    private func publish() {
        var s = Shown()
        s.phase = phaseNow
        s.port = port
        s.owned = owned
        s.pid = enginePid
        s.version = health?.version ?? ""
        s.started = health?.started ?? ""
        s.dataDir = dataDir
        s.notice = stallNotice ?? notice ?? codeNotice
        s.codeChanged = codeNotice != nil && stallNotice == nil && notice == nil
        s.generation = generation
        let hint = keepHint
        keepHint = nil
        onMain {
            var s = s
            s.keepWhenClosed = hint ?? self.shown.keepWhenClosed
            self.shown = s
            self.onChange?(s)
        }
    }

    /// From the main thread: show something at once, before the background queue gets to it.
    private func showNow(_ p: Phase) {
        shown.phase = p
        onChange?(shown)
    }

    private func fail(_ title: String, _ detail: String, _ offers: [Offer] = []) {
        Log.say("FAILED: \(title). \(detail.replacingOccurrences(of: "\n", with: " | "))")
        phase(.failed(title, detail, offers: offers))
    }

    private func setNotice(_ text: String?) {
        notice = text
        publish()
    }
}
