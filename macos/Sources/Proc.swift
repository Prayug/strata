// Processes: starting one in a group of its own, asking the system about one, and the application's own log.
import Darwin
import Foundation

enum Log {
    private static let queue = DispatchQueue(label: "strata.log")
    private static var handle: FileHandle?
    private static let stamp: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.dateFormat = "yyyy-MM-dd HH:mm:ss"
        return f
    }()

    static func open() {
        rotate(Config.launcherLog, over: 2_000_000)
        // opened for appending: what this application starts writes into the same file, and every line then goes to
        // the end of it whoever wrote last
        let fd = Darwin.open(Config.launcherLog, O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0o600)
        handle = fd >= 0 ? FileHandle(fileDescriptor: fd, closeOnDealloc: true) : nil
    }

    /// A piece of text at the end of a file that another process may be writing to as well.
    static func append(_ path: String, _ text: String) {
        let fd = Darwin.open(path, O_WRONLY | O_APPEND | O_CREAT | O_CLOEXEC, 0o600)
        guard fd >= 0 else { return }
        let bytes = Array(text.utf8)
        _ = bytes.withUnsafeBytes { write(fd, $0.baseAddress, $0.count) }
        close(fd)
    }

    /// One line. Written by the application itself, so it never holds a credential; paths are written with ~.
    static func say(_ text: String) {
        let line = "\(stamp.string(from: Date())) \(Config.tilde(text))\n"
        queue.async {
            if let d = line.data(using: .utf8) { handle?.write(d) }
        }
    }

    /// A log that has grown past `over` bytes becomes <name>.1.log (the one before it is dropped). Only called for a file
    /// that no running process is writing to.
    static func rotate(_ path: String, over: Int) {
        let fm = FileManager.default
        guard let size = (try? fm.attributesOfItem(atPath: path))?[.size] as? Int, size > over else { return }
        let old = (path as NSString).deletingPathExtension + ".1.log"
        try? fm.removeItem(atPath: old)
        try? fm.moveItem(atPath: path, toPath: old)
    }

    static func size(_ path: String) -> UInt64 {
        (try? FileManager.default.attributesOfItem(atPath: path))?[.size] as? UInt64 ?? 0
    }

    /// The last lines of a file, or of what was written to it `from` a size it had.
    static func tail(_ path: String, lines: Int, from: UInt64 = 0) -> [String] {
        guard let h = FileHandle(forReadingAtPath: path) else { return [] }
        defer { try? h.close() }
        let size = h.seekToEndOfFile()
        h.seek(toFileOffset: max(from > size ? 0 : from, size > 120_000 ? size - 120_000 : 0))
        let text = String(decoding: h.readDataToEndOfFile(), as: UTF8.self)
        return Array(text.split(separator: "\n", omittingEmptySubsequences: true).suffix(lines)).map(String.init)
    }
}

/// Run a block on the main thread, also while a dialog or the closing of the application holds the main run loop. (A
/// block handed to the main dispatch queue from inside another one waits for that one to return: a Quit that is started
/// from such a block, and waits there for the engine to stop, would then never hear that it has.)
func onMain(_ block: @escaping () -> Void) {
    CFRunLoopPerformBlock(CFRunLoopGetMain(), CFRunLoopMode.commonModes.rawValue, block)
    CFRunLoopWakeUp(CFRunLoopGetMain())
}

func onMain(after seconds: Double, _ block: @escaping () -> Void) {
    DispatchQueue.global().asyncAfter(deadline: .now() + seconds) { onMain(block) }
}

/// How something ended: with what was asked for, or with a sentence that says why not.
enum Outcome<T> {
    case success(T)
    case failure(String)
}

struct ProcInfo {
    let pid: pid_t
    let ppid: pid_t
    let pgid: pid_t
    let uid: uid_t
    let start: Double  // seconds since 1970: with the pid, names one process for as long as the computer is up
    let name: String
}

enum Proc {
    /// Seconds this Mac has been awake since it was started. Unlike the time of day it stands still while the Mac sleeps,
    /// so a wait measured with it gives what is waited for its full time to answer.
    static func awake() -> Double { Double(clock_gettime_nsec_np(CLOCK_UPTIME_RAW)) / 1e9 }

    /// The program a process runs (the file itself, behind any link), or nil when that cannot be asked.
    static func path(_ pid: pid_t) -> String? {
        var buf = [CChar](repeating: 0, count: 4 * Int(MAXPATHLEN))
        let n = proc_pidpath(pid, &buf, UInt32(buf.count))
        return n > 0 ? String(cString: buf) : nil
    }

    private static func info(_ k: kinfo_proc) -> ProcInfo {
        var k = k
        let name = withUnsafePointer(to: &k.kp_proc.p_comm) { $0.withMemoryRebound(to: CChar.self, capacity: Int(MAXCOMLEN) + 1) { String(cString: $0) } }
        let t = k.kp_proc.p_starttime
        return ProcInfo(pid: k.kp_proc.p_pid, ppid: k.kp_eproc.e_ppid, pgid: k.kp_eproc.e_pgid, uid: k.kp_eproc.e_ucred.cr_uid,
                        start: Double(t.tv_sec) + Double(t.tv_usec) / 1e6, name: name)
    }

    static func one(_ pid: pid_t) -> ProcInfo? {
        guard pid > 0 else { return nil }
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
        var k = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.stride
        guard sysctl(&mib, 4, &k, &size, nil, 0) == 0, size > 0, k.kp_proc.p_pid == pid else { return nil }
        if k.kp_proc.p_stat == SZOMB { return nil }  // ended, only not collected yet
        return info(k)
    }

    static func all() -> [ProcInfo] {
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_ALL, 0]
        var size = 0
        guard sysctl(&mib, 4, nil, &size, nil, 0) == 0 else { return [] }
        let count = size / MemoryLayout<kinfo_proc>.stride + 32
        var list = [kinfo_proc](repeating: kinfo_proc(), count: count)
        size = count * MemoryLayout<kinfo_proc>.stride
        guard sysctl(&mib, 4, &list, &size, nil, 0) == 0 else { return [] }
        return list.prefix(size / MemoryLayout<kinfo_proc>.stride).filter { $0.kp_proc.p_pid > 0 && $0.kp_proc.p_stat != SZOMB }.map(info)
    }

    static func alive(_ pid: pid_t) -> Bool { one(pid) != nil }

    /// A running process of the user this application runs as.
    static func mine(_ pid: pid_t) -> Bool { one(pid)?.uid == getuid() }

    /// When this Mac was last started (seconds since 1970; 0 when that could not be asked). A process recorded before
    /// then is gone, and its id may belong to anything now.
    static func bootTime() -> Double {
        var mib: [Int32] = [CTL_KERN, KERN_BOOTTIME]
        var t = timeval()
        var size = MemoryLayout<timeval>.stride
        guard sysctl(&mib, 2, &t, &size, nil, 0) == 0 else { return 0 }
        return Double(t.tv_sec) + Double(t.tv_usec) / 1e6
    }

    /// The same process as the one recorded: a process id alone may by now belong to something else.
    static func same(_ pid: pid_t, start: Double) -> Bool {
        guard let p = one(pid) else { return false }
        return abs(p.start - start) < 1.5
    }

    /// Every process started, directly or not, by `pid` (which is not included).
    static func descendants(of pid: pid_t) -> [ProcInfo] {
        let everything = all()
        var kids: [pid_t: [ProcInfo]] = [:]
        for p in everything { kids[p.ppid, default: []].append(p) }
        var out: [ProcInfo] = [], todo = [pid], seen: Set<pid_t> = [pid]
        while let cur = todo.popLast() {
            for k in kids[cur] ?? [] where !seen.contains(k.pid) {
                seen.insert(k.pid)
                out.append(k)
                todo.append(k.pid)
            }
        }
        return out
    }

    static func members(ofGroup pgid: pid_t) -> [ProcInfo] { all().filter { $0.pgid == pgid } }

    /// Can a server listen on this port of this computer right now?
    static func portIsFree(_ port: Int) -> Bool {
        let s = socket(AF_INET, SOCK_STREAM, 0)
        guard s >= 0 else { return false }
        defer { close(s) }
        var yes: Int32 = 1
        setsockopt(s, SOL_SOCKET, SO_REUSEADDR, &yes, socklen_t(MemoryLayout<Int32>.size))
        var a = sockaddr_in()
        a.sin_len = UInt8(MemoryLayout<sockaddr_in>.size)
        a.sin_family = sa_family_t(AF_INET)
        a.sin_port = in_port_t(port).bigEndian
        a.sin_addr.s_addr = inet_addr("127.0.0.1")
        return withUnsafePointer(to: &a) { $0.withMemoryRebound(to: sockaddr.self, capacity: 1) { bind(s, $0, socklen_t(MemoryLayout<sockaddr_in>.size)) } } == 0
    }

    /// The processes of this user that listen on a port of this computer (a server that restarts itself has two: the one
    /// that holds the port and the one that answers). Those of other users are not visible. nil: it could not be asked.
    static func listeners(on port: Int) -> [pid_t]? {
        guard let out = capture("/usr/sbin/lsof", ["-nP", "-iTCP:\(port)", "-sTCP:LISTEN", "-Fp"], seconds: 5) else { return nil }
        return out.split(separator: "\n").filter { $0.hasPrefix("p") }.compactMap { pid_t($0.dropFirst()) }
    }

    /// One of them, to name it in a message.
    static func listener(on port: Int) -> ProcInfo? { (listeners(on: port) ?? []).compactMap { one($0) }.first }

    /// Run a small system program and return what it printed (nil when it could not be run or took too long).
    static func capture(_ path: String, _ args: [String], seconds: Double) -> String? {
        let p = Process()
        p.executableURL = URL(fileURLWithPath: path)
        p.arguments = args
        p.environment = ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "HOME": Config.home]
        let pipe = Pipe()
        p.standardOutput = pipe
        p.standardError = FileHandle.nullDevice
        p.standardInput = FileHandle.nullDevice
        do { try p.run() } catch { return nil }
        let done = DispatchSemaphore(value: 0)
        var data = Data()
        DispatchQueue.global().async {
            data = pipe.fileHandleForReading.readDataToEndOfFile()
            done.signal()
        }
        if done.wait(timeout: .now() + seconds) == .timedOut {
            p.terminate()
            return nil
        }
        p.waitUntilExit()
        return String(decoding: data, as: UTF8.self)
    }

    enum Output {
        case appendTo(String)  // a log file, opened by the child itself: it keeps writing there when this application is gone
        case pipe              // read by this application
    }

    struct Started {
        let pid: pid_t
        let reader: FileHandle?
    }

    /// Start a program in a process group of its own, with exactly the given environment and no open file of this
    /// application except its output. A group of its own means: a signal sent to this application does not reach it, and
    /// everything it starts can be found and ended together.
    static func start(_ path: String, _ args: [String], env: [String: String], cwd: String, output: Output) -> Outcome<Started> {
        var actions: posix_spawn_file_actions_t?
        var attr: posix_spawnattr_t?
        posix_spawn_file_actions_init(&actions)
        posix_spawnattr_init(&attr)
        defer {
            posix_spawn_file_actions_destroy(&actions)
            posix_spawnattr_destroy(&attr)
        }
        var fds: [Int32] = [-1, -1]
        posix_spawn_file_actions_addopen(&actions, 0, "/dev/null", O_RDONLY, 0)
        switch output {
        case .appendTo(let file):
            posix_spawn_file_actions_addopen(&actions, 1, file, O_WRONLY | O_APPEND | O_CREAT, 0o600)
            posix_spawn_file_actions_adddup2(&actions, 1, 2)
        case .pipe:
            guard pipe(&fds) == 0 else { return .failure("pipe: \(String(cString: strerror(errno)))") }
            for fd in fds { _ = fcntl(fd, F_SETFD, FD_CLOEXEC) }  // this application's own ends: no other program it starts gets them
            posix_spawn_file_actions_adddup2(&actions, fds[1], 1)
            posix_spawn_file_actions_addopen(&actions, 2, Config.launcherLog, O_WRONLY | O_APPEND | O_CREAT, 0o600)
        }
        posix_spawn_file_actions_addchdir_np(&actions, cwd)
        var defaults = sigset_t(), none = sigset_t()
        sigfillset(&defaults)
        sigemptyset(&none)
        posix_spawnattr_setsigdefault(&attr, &defaults)
        posix_spawnattr_setsigmask(&attr, &none)
        posix_spawnattr_setpgroup(&attr, 0)
        posix_spawnattr_setflags(&attr, Int16(POSIX_SPAWN_SETPGROUP | POSIX_SPAWN_SETSIGDEF | POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_CLOEXEC_DEFAULT))
        var argv: [UnsafeMutablePointer<CChar>?] = ([path] + args).map { strdup($0) } + [nil]
        var envp: [UnsafeMutablePointer<CChar>?] = env.map { strdup("\($0.key)=\($0.value)") } + [nil]
        defer {
            for p in argv { free(p) }
            for p in envp { free(p) }
        }
        var pid: pid_t = 0
        let rc = posix_spawn(&pid, path, &actions, &attr, &argv, &envp)
        if fds[1] >= 0 { close(fds[1]) }
        if rc != 0 {
            if fds[0] >= 0 { close(fds[0]) }
            return .failure(String(cString: strerror(rc)))
        }
        return .success(Started(pid: pid, reader: fds[0] >= 0 ? FileHandle(fileDescriptor: fds[0], closeOnDead: true) : nil))
    }

    /// Wait for a child of this application to end and return how it ended (its exit code, or 128 + the signal).
    static func reap(_ pid: pid_t) -> Int32 {
        var status: Int32 = 0
        while waitpid(pid, &status, 0) < 0 {
            if errno != EINTR { return -1 }
        }
        let sig = status & 0x7f
        return sig == 0 ? (status >> 8) & 0xff : 128 + sig
    }

    /// End what is left of a process group, and the recorded processes that left it (a Claude Code turn runs in a session
    /// of its own): asked first, forced after `grace` seconds. Only processes that are provably the engine's are touched:
    /// members of its group that were started no earlier than the engine itself (`since`) and pass `only` (when given),
    /// and recorded processes that are still the very same ones.
    static func endLeftovers(group pgid: pid_t, since: Double, recorded: [ProcInfo], grace: Double, only: ((ProcInfo) -> Bool)? = nil) -> Int {
        func left() -> [ProcInfo] {
            let inGroup = pgid > 1 ? members(ofGroup: pgid).filter { $0.start >= since - 1.5 && (only?($0) ?? true) } : []
            let outside = recorded.filter { r in same(r.pid, start: r.start) && !inGroup.contains(where: { $0.pid == r.pid }) }
            return inGroup + outside
        }
        let first = left()
        if first.isEmpty { return 0 }
        for p in first { kill(p.pid, SIGTERM) }
        let until = Date().addingTimeInterval(grace)
        while Date() < until, !left().isEmpty { usleep(100_000) }
        for p in left() { kill(p.pid, SIGKILL) }
        return first.count
    }

    /// Up to 10240 open files instead of the 256 a program started from the Finder gets: the engine and what it starts
    /// inherit the limit.
    static func raiseFileLimit() -> Int {
        var lim = rlimit()
        guard getrlimit(RLIMIT_NOFILE, &lim) == 0 else { return -1 }
        let want = min(lim.rlim_max, rlim_t(10240))
        if lim.rlim_cur < want {
            lim.rlim_cur = want
            setrlimit(RLIMIT_NOFILE, &lim)
            getrlimit(RLIMIT_NOFILE, &lim)
        }
        return Int(lim.rlim_cur)
    }
}

extension FileHandle {
    convenience init(fileDescriptor fd: Int32, closeOnDead: Bool) {
        self.init(fileDescriptor: fd, closeOnDealloc: closeOnDead)
    }
}

/// The Python side (backend/strata/desktop.py): one command, one JSON object back. Also runs macos/build.sh.
enum Helper {
    private static var running: [(pid: pid_t, protected: Bool)] = []
    private static var closing = false
    private static let lock = NSLock()

    struct Reply {
        let json: [String: Any]
        let code: Int32
    }

    /// Started and registered in one step, so that a quit either finds the process or keeps it from starting.
    private static func begin(_ path: String, _ args: [String], ssh: Bool, protected: Bool, output: Proc.Output) -> Outcome<Proc.Started> {
        lock.lock(); defer { lock.unlock() }
        if closing { return .failure("Strata is closing.") }
        let started = Proc.start(path, args, env: Config.childEnv(ssh: ssh), cwd: Config.checkout, output: output)
        if case .success(let s) = started { running.append((s.pid, protected)) }
        return started
    }

    private static func end(_ pid: pid_t) {
        lock.lock(); running.removeAll { $0.pid == pid }; lock.unlock()
    }

    private static func deadline(_ pid: pid_t, _ seconds: Double, _ hit: @escaping () -> Void) -> DispatchSourceTimer {
        let timer = DispatchSource.makeTimerSource(queue: .global())
        timer.schedule(deadline: .now() + seconds)
        timer.setEventHandler {
            hit()
            kill(-pid, SIGTERM)
            DispatchQueue.global().asyncAfter(deadline: .now() + 2) { kill(-pid, SIGKILL) }
        }
        timer.resume()
        return timer
    }

    /// Blocks the calling (background) queue. `seconds`: after that the command's whole process group is ended.
    /// `protected`: not ended when the application quits (an update that is half applied is worse than one left to finish).
    static func run(_ args: [String], seconds: Double, ssh: Bool = false, protected: Bool = false) -> Outcome<Reply> {
        let started = begin(Config.python, ["-m", "strata.desktop"] + args, ssh: ssh, protected: protected, output: .pipe)
        let s: Proc.Started
        switch started {
        case .failure(let why): return .failure("The command \(args.first ?? "") could not be started (\(why)).")
        case .success(let x): s = x
        }
        guard let reader = s.reader else { return .failure("The command \(args.first ?? "") could not be read.") }
        var timedOut = false
        let timer = deadline(s.pid, seconds) { timedOut = true }
        let data = reader.readDataToEndOfFile()
        let code = Proc.reap(s.pid)
        timer.cancel()
        end(s.pid)
        if timedOut { return .failure("The command \(args.first ?? "") took longer than \(Int(seconds)) seconds and was stopped.") }
        let text = String(decoding: data, as: UTF8.self)
        guard let line = text.split(separator: "\n").last(where: { $0.hasPrefix("{") }),
              let obj = try? JSONSerialization.jsonObject(with: Data(line.utf8)) as? [String: Any] else {
            let said = Log.tail(Config.launcherLog, lines: 6).map(Scrub.clean).joined(separator: "\n")
            return .failure("The command \(args.first ?? "") ended with code \(code) and no answer. The last lines of the log:\n\n\(said)")
        }
        return .success(Reply(json: obj, code: code))
    }

    /// Run a script of this copy of Strata; what it prints goes to the application's log. Returns its exit code (-1: not
    /// started, -2: took too long).
    static func script(_ path: String, _ args: [String], seconds: Double) -> Int32 {
        guard case .success(let s) = begin("/bin/bash", [path] + args, ssh: false, protected: false, output: .appendTo(Config.launcherLog)) else { return -1 }
        var timedOut = false
        let timer = deadline(s.pid, seconds) { timedOut = true }
        let code = Proc.reap(s.pid)
        timer.cancel()
        end(s.pid)
        return timedOut ? -2 : code
    }

    /// At Quit: what is still being prepared is asked to end with everything it started (a build writes into a folder of
    /// its own and swaps the result in only at the very end, so nothing is left half done), and nothing new is started.
    /// Returns the process groups that were asked.
    static func endAll(sparingProtected: Bool) -> [pid_t] {
        lock.lock()
        closing = true
        let list = running
        lock.unlock()
        let asked = list.filter { !(sparingProtected && $0.protected) }.map { $0.pid }
        for pid in asked { kill(-pid, SIGTERM) }
        return asked
    }

    /// What `endAll` asked to end is given `grace` seconds; a group that is still there then is ended by force. Blocks.
    static func finish(_ groups: [pid_t], grace: Double) {
        if groups.isEmpty { return }
        func left() -> [pid_t] { groups.filter { !Proc.members(ofGroup: $0).isEmpty } }
        let until = Date().addingTimeInterval(grace)
        while Date() < until, !left().isEmpty { usleep(100_000) }
        for g in left() {
            Log.say("a command that was being run (process group \(g)) did not end when asked: it is ended by force")
            kill(-g, SIGKILL)
        }
    }

    /// The closing was called off (the application was opened again while it closed): commands may be started again.
    static func reopen() {
        lock.lock(); closing = false; lock.unlock()
    }
}
