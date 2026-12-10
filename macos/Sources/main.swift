// Strata for the Mac: opens Strata's engine and interface without a terminal.
//
// This is a small native launcher around the product that already exists: the Python engine in backend/ and the React
// interface in frontend/. It starts the engine when none is running, shows the interface in a window of its own, and
// stops what it started when its owner quits. It holds no data and no credentials.
import AppKit

Config.makeDirs()

// One running copy of this application. A second one says so to the first, which comes to the front, and leaves.
let onlyOne = open(Config.lockFile, O_RDWR | O_CREAT | O_CLOEXEC, 0o600)
if onlyOne >= 0 && flock(onlyOne, LOCK_EX | LOCK_NB) != 0 {
    DistributedNotificationCenter.default().postNotificationName(Config.showNotification, object: nil, userInfo: nil, deliverImmediately: true)
    // The first copy may be on the very last step of closing, too late to hear this: if it has gone within two seconds,
    // this copy takes its place. Otherwise the first one has heard, and this one leaves.
    var free = false
    for _ in 0..<8 where !free {
        usleep(250_000)
        free = flock(onlyOne, LOCK_EX | LOCK_NB) == 0
    }
    if !free { exit(0) }
}

Log.open()
UserDefaults.standard.register(defaults: ["NSFullScreenMenuItemEverywhere": false])

let app = NSApplication.shared
let delegate = AppDelegate()
app.delegate = delegate
app.setActivationPolicy(Config.testHidden ? .accessory : .regular)
app.run()
