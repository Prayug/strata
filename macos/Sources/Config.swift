// What this copy of the application was built for, and where it keeps its own few files.
//
// The application holds no market data, no research and no settings: those stay in Strata's data folder, which the engine
// alone opens. Its own state is one record of the engine it started and its two log files.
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
    static let supportName = "Strata"
    static let ports: [Int] = usualPorts
    static let extraEnv: [String: String] = [:]
    static let testDir: String? = nil
    static let testHidden = false
    static func time(_ key: String, _ usual: Double) -> Double { usual }
    #endif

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
            let built = string("StrataCheckout") ?? ""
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

    private static var chosenFor: String { (string("StrataCheckout") ?? "") + "\n" + build }

    static var python: String { checkout + "/backend/.venv/bin/python" }

    /// Why this copy of Strata cannot be used, or nil. Checked before anything is started.
    static func checkoutProblem() -> (title: String, detail: String)? {
        let fm = FileManager.default
        if checkout.isEmpty || !fm.fileExists(atPath: checkout + "/backend/strata/desktop.py") {
            return ("Strata's folder was not found",
                    "This application starts the copy of Strata at \(tilde(checkout.isEmpty ? "(no folder recorded)" : checkout)), and it is not there. "
                    + "If the folder was moved or renamed, choose Locate and point to it.")
        }
        if !fm.isExecutableFile(atPath: python) {
            return ("Strata's Python environment was not found",
                    "The folder \(tilde(checkout)) has no backend/.venv. It is created once by scripts/setup.sh in that folder "
                    + "(the one step that needs a terminal: it installs what Strata runs on).")
        }
        return nil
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
        for (k, v) in extraEnv { env[k] = v }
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
