// What this copy of the application was built for, and where it keeps its own few files.
//
// The application holds no market data, no research and no settings: those stay in Strata's data folder, which the engine
// alone opens. Its own state is one record of the engine it started, its two log files and the data folder chosen in its menu;
// one that carries its own Strata keeps that code and its first copies of a library beside the record.
import Foundation

enum Config {
    static let info = Bundle.main.infoDictionary ?? [:]

    static func string(_ key: String) -> String? {
        let v = info[key] as? String
        return (v?.isEmpty ?? true) ? nil : v
    }

    static let bundleID = Bundle.main.bundleIdentifier ?? "local.strata-research.Strata"
    static let version = string("CFBundleShortVersionString") ?? "0"
    static let build = string("CFBundleVersion") ?? "0"
    static let sourceStamp = string("StrataSourceStamp") ?? ""
    static let remote = string("StrataRemote") ?? ""
    /// Ports tried in order. The first is the one Strata has always used. (What a page keeps for itself, such as the last
    /// view chosen, is kept per address and per browser: the window has its own, apart from any browser's.)
    private static let usualPorts = [8765] + Array(8865...8874)
    #if STRATA_TEST
    // Only a test copy (macos/build.sh --test) reads these from its Info.plist; the application itself has them fixed.
    /// A name of its own for a copy that is not the installed application: its files never meet the real ones.
    static let supportName = string("StrataSupportName") ?? "Strata"
    static let ports: [Int] = (info["StrataPorts"] as? [Int]).flatMap { $0.isEmpty ? nil : $0 } ?? usualPorts
    /// Extra environment for the engine and the helper: a test copy names its own data folder here.
    static let extraEnv = info["StrataEnv"] as? [String: String] ?? [:]
    static let testDir = string("StrataTestDir")
    /// A test copy that must not come to the front or show in the Dock.
    static let testHidden = info["StrataTestHidden"] as? Bool ?? false
    /// How long the application waits for something, in seconds: a test copy may name a shorter time than the usual one.
    static func time(_ key: String, _ usual: Double) -> Double { (info["StrataTestTimes"] as? [String: NSNumber])?[key]?.doubleValue ?? usual }
    #else
    static let supportName = carried == nil ? "Strata" : (string("StrataSupportName") ?? "Strata 14")
    static let ports: [Int] = usualPorts
    static let extraEnv: [String: String] = [:]
    static let testDir: String? = nil
    static let testHidden = false
    static func time(_ key: String, _ usual: Double) -> Double { usual }
    #endif

    /// An application that carries its own copy of Strata's code and built pages (macos/build.sh --candidate): where they are inside
    /// it. It uses the Python environment, the .env file and the data of the installed copy (`checkout`) and changes nothing
    /// there. nil for the usual application, which runs the installed copy's code.
    static let carried: String? = info["StrataCarried"] as? Bool == true ? Bundle.main.resourcePath.map { $0 + "/strata" } : nil
    /// What it is called in its window and its menus.
    static let appName = carried == nil ? "Strata" : (string("CFBundleName") ?? "Strata 14")
    /// The folder whose code runs. Carried code is not run from inside the application but from a copy in its support folder:
    /// macOS may open an application that came from another Mac from a place that is gone when it closes, and the engine may go
    /// on collecting after that; and nothing is ever written into the application, which would break its signature.
    static var codeRoot: String { carried == nil ? checkout : codeDir + "/" + (string("StrataCodeStamp") ?? "code") }
    static let codeDir = supportDir + "/Code"
    static let backupDir = supportDir + "/Backups"

    static let home = NSHomeDirectory()
    static let supportDir = home + "/Library/Application Support/" + supportName
    static let logDir = home + "/Library/Logs/" + supportName
    static let recordFile = supportDir + "/launcher.json"
    static let lockFile = supportDir + "/launcher.lock"
    static let rebuildNote = supportDir + "/rebuild-failed.txt"   // written by build.sh --swap when the new build was not put in place
    static let launcherLog = logDir + "/launcher.log"
    static let engineLog = logDir + "/engine.log"
    static let showNotification = Notification.Name(bundleID + ".show")

    /// The copy of Strata this application belongs to: where it was built, unless its owner pointed it elsewhere (Locate…).
    /// A folder chosen with Locate… holds for the build it was chosen in, and for that one only: every build is made by
    /// the copy of Strata it belongs to, so a later build knows its folder by itself.
    static var checkout: String {
        get {
            let built = ((string("StrataCheckout") ?? "") as NSString).expandingTildeInPath  // "~/Coding/strata" in one that is carried to another Mac
            let d = UserDefaults.standard
            if let chosen = d.string(forKey: "checkout"), !chosen.isEmpty {
                if d.string(forKey: "checkoutFor") == chosenFor { return chosen }
                d.removeObject(forKey: "checkout")
                d.removeObject(forKey: "checkoutFor")
            }
            return built
        }
        set {
            UserDefaults.standard.set(newValue, forKey: "checkout")
            UserDefaults.standard.set(chosenFor, forKey: "checkoutFor")
        }
    }

    // (One that carries its code is not built by that copy: what was chosen in it holds for its later builds too.)
    private static var chosenFor: String { (string("StrataCheckout") ?? "") + (carried == nil ? "\n" + build : "") }

    static var python: String { checkout + "/backend/.venv/bin/python" }

    /// The data folder its owner chose in the menu (Choose Data Folder…), or nil: then it is the usual one, which the installed
    /// copy names (its .env file, or its folder data).
    static var dataFolder: String? {
        get { UserDefaults.standard.string(forKey: "dataFolder").flatMap { $0.isEmpty ? nil : $0 } }
        set { UserDefaults.standard.set(newValue, forKey: "dataFolder") }
    }

    /// The data folders this application has shown a library from. One of these that is not there any more is never answered
    /// with an empty library in its place.
    static var opened: [String] {
        get { UserDefaults.standard.stringArray(forKey: "openedLibraries") ?? [] }
        set { UserDefaults.standard.set(Array(newValue.suffix(20)), forKey: "openedLibraries") }
    }

    /// The copies made before this application first opened each library: {data folder: the copy, "" when there was nothing to
    /// copy}. Written by the helper (first-backup).
    static var firstBackups: [String: String] {
        guard let d = FileManager.default.contents(atPath: backupDir + "/first-backup.json") else { return [:] }
        return (try? JSONSerialization.jsonObject(with: d)) as? [String: String] ?? [:]
    }

    /// The one step that needs a terminal: it sets up what Strata runs on. `anew`: an environment that is there and cannot be used
    /// is put aside first. Setting up over it would not repair it: the links to a Python that has gone stay as they are, and in a
    /// folder that was copied the installer in it belongs to the folder it was copied from, and would change that one.
    static func setupCommand(anew: Bool) -> String {
        "cd '\(checkout.replacingOccurrences(of: "'", with: "'\\''"))' && "
            + (anew ? "mv backend/.venv \"${TMPDIR:-/tmp}/strata-venv-$(date +%s)\" && " : "") + "STRATA_SKIP_FETCH=1 scripts/setup.sh"
    }
    static func setupAdvice(anew: Bool) -> String {
        "Set It Up in Terminal opens Terminal with the command for it copied: paste it there, press Return and wait until it says Setup complete "
            + "(a few minutes, with the internet). Then choose Try Again. " + (anew ? "What is there now is moved to a temporary folder first. " : "") + "Your data is not touched."
    }

    /// Why this copy of Strata cannot be used, and what to offer, or nil. Checked before anything is started.
    static func checkoutProblem() -> (title: String, detail: String, offers: [Offer])? {
        let fm = FileManager.default
        if let code = carried, !fm.fileExists(atPath: code + "/backend/strata/desktop.py") || !fm.fileExists(atPath: code + "/frontend/dist/index.html") {
            return ("This copy of the application is not complete", "A part of what it carries is missing. Copy \(appName) to this Mac again.", [])
        }
        let place = tilde(checkout.isEmpty ? "(no folder recorded)" : checkout)
        if checkout.isEmpty || !fm.fileExists(atPath: checkout + "/backend/strata/desktop.py") {
            return carried == nil
                ? ("Strata's folder was not found", "This application starts the copy of Strata at \(place), and it is not there. "
                   + "If the folder was moved or renamed, choose Locate and point to it.", [.locate])
                : ("The installed Strata was not found", "\(appName) carries its own Strata but runs on the Python environment of the installed one, and there is none at "
                   + "\(place). If it is in another folder, choose Locate and point to it.", [.locate])
        }
        if !fm.isExecutableFile(atPath: python) {
            return fm.fileExists(atPath: checkout + "/backend/.venv")
                ? ("Strata's Python environment does not work any more", "The Python that \(place)/backend/.venv was made with is not on this Mac any more. "
                   + "That happens when Python is updated or removed. " + setupAdvice(anew: true), [.setupAnew, .locate])
                : ("Strata's Python environment was not found", "The folder \(place) has no backend/.venv, which Strata runs on. " + setupAdvice(anew: false), [.setup, .locate])
        }
        return nil
    }

    /// Put the carried code where it runs: copied beside its place first and then renamed, so it is there whole or not at all.
    /// Returns what went wrong, or nil. Nothing to do when it is there already, or when no code is carried.
    static func placeCode() -> String? {
        guard let from = carried else { return nil }
        let fm = FileManager.default
        if fm.fileExists(atPath: codeRoot + "/backend/strata/desktop.py") { return nil }
        let half = codeRoot + ".new"
        try? fm.removeItem(atPath: half)
        do {
            try fm.createDirectory(atPath: codeDir, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            try fm.copyItem(atPath: from, toPath: half)
            for name in [""] + (fm.subpaths(atPath: half) ?? []) {  // out of a place that is read-only: this copy is written beside (compiled functions) and removed one day
                var st = stat()
                if stat(half + "/" + name, &st) == 0 { chmod(half + "/" + name, st.st_mode | S_IWUSR) }
            }
            try fm.moveItem(atPath: half, toPath: codeRoot)
        } catch {
            try? fm.removeItem(atPath: half)
            return error.localizedDescription
        }
        Log.say("the Strata this application carries is in place at \(codeRoot)")
        return nil
    }

    /// Before a new engine starts, when none of this application's runs: the code that earlier builds of it had put in place.
    static func clearOldCode() {
        guard carried != nil else { return }
        let keep = (codeRoot as NSString).lastPathComponent
        for name in (try? FileManager.default.contentsOfDirectory(atPath: codeDir)) ?? [] where name != keep {
            try? FileManager.default.removeItem(atPath: codeDir + "/" + name)
        }
    }

    /// The same text with the home folder written as ~ (what the application shows and logs never spells it out).
    static func tilde(_ text: String) -> String {
        text.replacingOccurrences(of: home, with: "~")
    }

    static func makeDirs() {
        for d in [supportDir, logDir] {
            try? FileManager.default.createDirectory(atPath: d, withIntermediateDirectories: true, attributes: [.posixPermissions: 0o700])
            chmod(d, 0o700)
        }
    }

    /// The environment of everything this application starts: who the user is, the locale, the temporary folder and the
    /// shell's name, a PATH that holds the folders a shell profile would have added, and Strata's own switches (and the
    /// SSH agent's socket for the git commands of Check for Updates). Nothing else is passed on, whatever started the
    /// application.
    static func childEnv(port: Int? = nil, ssh: Bool = false) -> [String: String] {
        let mine = ProcessInfo.processInfo.environment
        var env: [String: String] = [:]
        for k in ["SHELL", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "__CF_USER_TEXT_ENCODING"] {
            if let v = mine[k], !v.isEmpty { env[k] = v }
        }
        env["HOME"] = home
        env["USER"] = NSUserName()
        env["LOGNAME"] = NSUserName()
        if env["LANG"] == nil { env["LANG"] = "en_US.UTF-8" }
        env["PATH"] = searchPath()
        env["PYTHONUNBUFFERED"] = "1"
        env["PYTHONFAULTHANDLER"] = "1"
        env["STRATA_DESKTOP"] = "1"
        if let port = port { env["STRATA_PUBLIC_URL"] = "http://127.0.0.1:\(port)" }
        if ssh, let sock = mine["SSH_AUTH_SOCK"], !sock.isEmpty { env["SSH_AUTH_SOCK"] = sock }
        if carried != nil {  // before the installed copy's code, and with its own pages, whatever its .env file says
            env["PYTHONPATH"] = codeRoot + "/backend"
            env["STRATA_HOME"] = checkout
            env["STRATA_FRONTEND_DIST"] = codeRoot + "/frontend/dist"
            env["PYTHONDONTWRITEBYTECODE"] = "1"  // the installed copy's environment stays as it is
        }
        for (k, v) in extraEnv { env[k] = v }
        if let chosen = dataFolder {
            env["STRATA_DATA_DIR"] = chosen
            env["STRATA_DATA_CHOSEN"] = "1"
        }
        return env
    }

    static func searchPath() -> String {
        let fm = FileManager.default
        var dirs = [home + "/.local/bin", "/opt/homebrew/bin", "/opt/homebrew/sbin", "/usr/local/bin", home + "/Library/pnpm", home + "/.volta/bin"]
        let nvm = home + "/.nvm/versions/node"
        if let versions = try? fm.contentsOfDirectory(atPath: nvm) {
            func number(_ s: String) -> [Int] { s.drop(while: { $0 == "v" }).split(separator: ".").map { Int($0) ?? 0 } }
            if let newest = versions.filter({ $0.hasPrefix("v") }).max(by: { number($0).lexicographicallyPrecedes(number($1)) }) {
                dirs.append(nvm + "/" + newest + "/bin")
            }
        }
        var isDir: ObjCBool = false
        let found = dirs.filter { fm.fileExists(atPath: $0, isDirectory: &isDir) && isDir.boolValue }
        return (found + ["/usr/bin", "/bin", "/usr/sbin", "/sbin"]).joined(separator: ":")
    }
}
