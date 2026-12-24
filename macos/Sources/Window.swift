// The window: Strata's own page in a web view, and over it what the application itself has to say (starting, an error).
//
// The page is the same one a browser gets from the engine on this computer. Nothing is added to it and it is given no
// way to call into this application: the application's own states are drawn natively, over the page.
import AppKit
import WebKit

let strataDark = NSColor(srgbRed: 11 / 255, green: 14 / 255, blue: 19 / 255, alpha: 1)

/// Questions the application asks. A test copy answers them from a file and never shows a dialog.
enum Ask {
    private static func alert(_ title: String, _ text: String, _ buttons: [String], _ style: NSAlert.Style) -> NSAlert {
        let a = NSAlert()
        a.messageText = title
        a.informativeText = text
        a.alertStyle = style
        for b in buttons { a.addButton(withTitle: b) }
        return a
    }

    /// Asked in front of everything; returns the number of the button pressed (0 is the first).
    static func choose(_ key: String, title: String, text: String, buttons: [String], style: NSAlert.Style = .informational) -> Int {
        Log.say("asked (\(key)): \(title)")
        #if STRATA_TEST
        return TestChannel.answer(key, title: title, text: text, buttons: buttons)
        #else
        NSApp.activate(ignoringOtherApps: true)
        return alert(title, text, buttons, style).runModal().rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue
        #endif
    }

    static func tell(_ key: String, title: String, text: String) {
        _ = choose(key, title: title, text: text, buttons: ["OK"])
    }

    /// Asked on a window, without stopping the rest of the application. `input`: a line to edit (nil: none).
    static func sheet(_ key: String, on window: NSWindow, title: String, text: String = "", buttons: [String], input: String? = nil,
                      done: @escaping (Int, String?) -> Void) {
        #if STRATA_TEST
        done(TestChannel.answer(key, title: title, text: text, buttons: buttons), input)
        #else
        let a = alert(title, text, buttons, .informational)
        var field: NSTextField?
        if let input = input {
            let f = NSTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
            f.stringValue = input
            a.accessoryView = f
            a.window.initialFirstResponder = f
            field = f
        }
        if !window.isVisible { window.makeKeyAndOrderFront(nil) }
        a.beginSheetModal(for: window) { r in
            done(r.rawValue - NSApplication.ModalResponse.alertFirstButtonReturn.rawValue, field?.stringValue)
        }
        #endif
    }
}

/// What is shown instead of the page while there is no page to show.
final class Overlay: NSView {
    private let icon = NSImageView()
    private let title = NSTextField(labelWithString: "")
    private let spinner = NSProgressIndicator()
    private let detail = NSTextField(wrappingLabelWithString: "")
    private let lines = NSTextField(wrappingLabelWithString: "")
    private let buttons = NSStackView()
    private let retryTitle = "Try Again"
    var onAction: ((String) -> Void)?

    var titleText: String { title.stringValue }
    var detailText: String { detail.stringValue + (lines.isHidden ? "" : "\n\n" + lines.stringValue) }
    var buttonNames: [String] { buttons.isHidden ? [] : buttons.arrangedSubviews.filter { !$0.isHidden }.compactMap { $0.identifier?.rawValue } }

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = strataDark.cgColor
        icon.image = NSApp.applicationIconImage
        icon.imageScaling = .scaleProportionallyUpOrDown
        title.font = .systemFont(ofSize: 20, weight: .semibold)
        title.textColor = .labelColor
        spinner.style = .spinning
        spinner.controlSize = .small
        spinner.isDisplayedWhenStopped = false
        detail.font = .systemFont(ofSize: 13)
        detail.textColor = .secondaryLabelColor
        detail.alignment = .center
        detail.isSelectable = true
        lines.font = .monospacedSystemFont(ofSize: 11, weight: .regular)
        lines.textColor = .tertiaryLabelColor
        lines.isSelectable = true
        buttons.orientation = .horizontal
        buttons.spacing = 10
        let offers: [(Offer, String)] = [(.finish, "Finish the Update"), (.setup, "Set It Up in Terminal"), (.setupAnew, "Set It Up in Terminal"), (.data, "Choose Data Folder…"), (.usual, "Use the Usual Data Folder"),
                                         (.empty, "Start with an Empty Library"), (.without, "Go On Without It")]
        for (name, label) in offers.map({ ($0.0.rawValue, $0.1) })
            + [("retry", retryTitle), (Offer.locate.rawValue, "Locate…"), ("logs", "View Logs"), ("copy", "Copy Diagnostics"), ("quit", "Quit")] {
            let b = NSButton(title: label, target: self, action: #selector(pressed(_:)))
            b.bezelStyle = .rounded
            b.identifier = NSUserInterfaceItemIdentifier(name)
            buttons.addArrangedSubview(b)
        }
        let stack = NSStackView(views: [icon, title, spinner, detail, lines, buttons])
        stack.orientation = .vertical
        stack.alignment = .centerX
        stack.spacing = 14
        stack.setCustomSpacing(20, after: icon)
        stack.setCustomSpacing(22, after: lines)
        stack.translatesAutoresizingMaskIntoConstraints = false
        addSubview(stack)
        for v in [detail, lines] { v.setContentCompressionResistancePriority(.defaultLow, for: .horizontal) }
        NSLayoutConstraint.activate([
            stack.centerXAnchor.constraint(equalTo: centerXAnchor),
            stack.centerYAnchor.constraint(equalTo: centerYAnchor, constant: -24),
            stack.leadingAnchor.constraint(greaterThanOrEqualTo: leadingAnchor, constant: 32),
            stack.topAnchor.constraint(greaterThanOrEqualTo: topAnchor, constant: 24),
            icon.widthAnchor.constraint(equalToConstant: 96),
            icon.heightAnchor.constraint(equalToConstant: 96),
            detail.widthAnchor.constraint(lessThanOrEqualToConstant: 600),
            lines.widthAnchor.constraint(lessThanOrEqualToConstant: 680),
        ])
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    // the page under it gets no clicks, keys or scrolling while it is covered
    override func mouseDown(with event: NSEvent) {}
    override func scrollWheel(with event: NSEvent) {}
    override var acceptsFirstResponder: Bool { true }

    @objc private func pressed(_ sender: NSButton) {
        guard !sender.isHiddenOrHasHiddenAncestor else { return }  // a button that is not shown is not pressed by its key either
        if let name = sender.identifier?.rawValue { onAction?(name) }
    }

    func press(_ name: String) -> Bool {
        guard buttonNames.contains(name) else { return false }
        onAction?(name)
        return true
    }

    private func set(_ t: String, _ d: String) {
        let parts = d.components(separatedBy: "\n\n")
        title.stringValue = t
        detail.stringValue = parts[0]
        detail.isHidden = parts[0].isEmpty
        let rest = parts.dropFirst().joined(separator: "\n\n")
        lines.stringValue = rest
        lines.isHidden = rest.isEmpty
        isHidden = false
    }

    /// Shows these buttons and no others. Return presses the one that is the way on: what is missing is put in place, or
    /// Strata tries again. It never presses one that decides where the library is.
    private func show(buttons names: [String]) {
        let first = names.first { [Offer.finish, .setup, .setupAnew].map { $0.rawValue }.contains($0) || $0 == "retry" }
        for case let b as NSButton in buttons.arrangedSubviews {
            let name = b.identifier?.rawValue ?? ""
            b.isHidden = !names.contains(name)
            b.keyEquivalent = name == first ? "\r" : ""
        }
        buttons.isHidden = false
    }

    private var workingTimer: Timer?
    private static let always = ["logs", "copy", "quit"]

    /// A wait that goes on for a minute gets the buttons that need no engine (the logs, the diagnostics, Quit): its
    /// owner is not left with a spinner and nothing to press. A wait that comes with offers gets its buttons at once.
    func showWorking(_ t: String, _ d: String, offers: [Offer] = []) {
        set(t, d)
        spinner.isHidden = false
        spinner.startAnimation(nil)
        if !offers.isEmpty {
            endWorking()
            show(buttons: offers.map { $0.rawValue } + Overlay.always)
            return
        }
        if workingTimer != nil { return }  // the wait goes on: the buttons stay as they are, or come when the minute is over
        buttons.isHidden = true
        let timer = Timer(timeInterval: Config.time("working_buttons", 60), repeats: false) { [weak self] _ in
            guard let self = self, self.workingTimer != nil, !self.isHidden else { return }
            self.show(buttons: Overlay.always)
        }
        RunLoop.main.add(timer, forMode: .common)
        workingTimer = timer
    }

    private func endWorking() {
        workingTimer?.invalidate()
        workingTimer = nil
    }

    /// `retry`: what the button that tries again says.
    func showFailed(_ t: String, _ d: String, offers: [Offer] = [], retry: String? = nil) {
        endWorking()
        set(t, d)
        spinner.stopAnimation(nil)
        spinner.isHidden = true
        show(buttons: offers.map { $0.rawValue } + ["retry"] + Overlay.always)
        for case let b as NSButton in buttons.arrangedSubviews where b.identifier?.rawValue == "retry" { b.title = retry ?? retryTitle }
        window?.makeFirstResponder(self)
    }

    func hide() {
        endWorking()
        spinner.stopAnimation(nil)
        isHidden = true
    }
}

/// One line above the page for something its owner should know while the page still works.
final class Banner: NSView {
    private let label = NSTextField(labelWithString: "")
    private var height: NSLayoutConstraint!
    private var dismissed: String?
    private(set) var text: String?
    var onLogs: (() -> Void)?
    var onRestart: (() -> Void)?
    private let restart = NSButton(title: "Restart Strata", target: nil, action: nil)

    override init(frame: NSRect) {
        super.init(frame: frame)
        wantsLayer = true
        layer?.backgroundColor = NSColor(srgbRed: 0.24, green: 0.17, blue: 0.06, alpha: 1).cgColor
        label.font = .systemFont(ofSize: 12)
        label.textColor = NSColor(srgbRed: 0.96, green: 0.82, blue: 0.56, alpha: 1)
        label.lineBreakMode = .byTruncatingTail
        label.setContentCompressionResistancePriority(.defaultLow, for: .horizontal)
        let logs = NSButton(title: "View Logs", target: self, action: #selector(logsPressed))
        let close = NSButton(title: "Dismiss", target: self, action: #selector(closePressed))
        for b in [logs, close] {
            b.bezelStyle = .inline
            b.controlSize = .small
        }
        restart.target = self
        restart.action = #selector(restartPressed)
        restart.bezelStyle = .inline
        restart.controlSize = .small
        restart.isHidden = true
        let row = NSStackView(views: [label, restart, logs, close])
        row.orientation = .horizontal
        row.spacing = 10
        row.translatesAutoresizingMaskIntoConstraints = false
        addSubview(row)
        height = heightAnchor.constraint(equalToConstant: 0)
        NSLayoutConstraint.activate([
            height,
            row.leadingAnchor.constraint(equalTo: leadingAnchor, constant: 14),
            row.trailingAnchor.constraint(equalTo: trailingAnchor, constant: -10),
            row.centerYAnchor.constraint(equalTo: centerYAnchor),
        ])
        isHidden = true
    }

    required init?(coder: NSCoder) { fatalError("not used") }

    @objc private func logsPressed() { onLogs?() }
    @objc private func restartPressed() { onRestart?() }
    var offersRestart: Bool { !restart.isHidden }

    @objc private func closePressed() {
        dismissed = text
        show(text)
    }

    func show(_ t: String?, offerRestart: Bool = false) {
        restart.isHidden = !offerRestart
        text = t
        let visible = t != nil && t != dismissed
        if t == nil { dismissed = nil }
        label.stringValue = (t ?? "").replacingOccurrences(of: "\n", with: " ")
        label.toolTip = t
        height.constant = visible ? 30 : 0
        isHidden = !visible
    }
}

final class MainWindow: NSObject, NSWindowDelegate, WKNavigationDelegate, WKUIDelegate, WKDownloadDelegate {
    let window: NSWindow
    let web: WKWebView
    let overlay = Overlay(frame: .zero)
    let banner = Banner(frame: .zero)
    private(set) var pageReady = false
    private var shown = Shown()
    private var loadedGeneration = -1
    private var retries = 0
    private var pendingPath: String?
    private var asked = 0  // counts what was chosen (a place, Back, Forward, Reload, another copy): what a page still owes to an earlier menu item is void
    private var emptying = false  // the window is being emptied so that the load after it is a whole one (see loadPage)
    private var saving: [ObjectIdentifier: URL] = [:]

    override init() {
        let screen = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let w = min(1480, screen.width * 0.94), h = min(960, screen.height * 0.94)
        window = NSWindow(contentRect: NSRect(x: screen.midX - w / 2, y: screen.midY - h / 2, width: w, height: h),
                          styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
        let conf = WKWebViewConfiguration()
        conf.websiteDataStore = .default()
        conf.applicationNameForUserAgent = "Strata/\(Config.version)"
        web = WKWebView(frame: .zero, configuration: conf)
        super.init()

        window.title = Config.appName
        window.isReleasedWhenClosed = false
        window.minSize = NSSize(width: 900, height: 600)
        window.appearance = NSAppearance(named: .darkAqua)
        window.backgroundColor = strataDark
        window.titlebarAppearsTransparent = true
        window.tabbingMode = .disallowed
        window.delegate = self
        window.setFrameAutosaveName("StrataMain")

        web.navigationDelegate = self
        web.uiDelegate = self
        web.underPageBackgroundColor = strataDark
        let zoom = UserDefaults.standard.double(forKey: "pageZoom")
        if zoom >= 0.5 && zoom <= 3 { web.pageZoom = zoom }
        #if STRATA_TEST
        if #available(macOS 13.3, *) { web.isInspectable = true }
        #endif

        let content = NSView()
        content.wantsLayer = true
        content.layer?.backgroundColor = strataDark.cgColor
        window.contentView = content
        for v in [banner, web, overlay] as [NSView] {
            v.translatesAutoresizingMaskIntoConstraints = false
            content.addSubview(v)
        }
        NSLayoutConstraint.activate([
            banner.topAnchor.constraint(equalTo: content.topAnchor),
            banner.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            banner.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            web.topAnchor.constraint(equalTo: banner.bottomAnchor),
            web.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            web.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            web.bottomAnchor.constraint(equalTo: content.bottomAnchor),
            overlay.topAnchor.constraint(equalTo: content.topAnchor),
            overlay.leadingAnchor.constraint(equalTo: content.leadingAnchor),
            overlay.trailingAnchor.constraint(equalTo: content.trailingAnchor),
            overlay.bottomAnchor.constraint(equalTo: content.bottomAnchor),
        ])
        overlay.showWorking("Starting Strata…", "")
    }

    func show() {
        if Config.testHidden { return }
        if window.isMiniaturized { window.deminiaturize(nil) }
        #if STRATA_TEST
        window.orderFront(nil)  // a test copy does not take the keyboard from the person at the Mac
        #else
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        #endif
    }

    // closing the window hides it; Strata keeps running until Quit
    func windowShouldClose(_ sender: NSWindow) -> Bool {
        window.orderOut(nil)
        return false
    }

    // MARK: the engine's state

    func engineChanged(_ s: Shown) {
        shown = s
        banner.show(s.notice, offerRestart: s.codeChanged && s.owned)
        switch s.phase {
        case .working(let t, let d, let offers):
            overlay.showWorking(t, d, offers: offers)
        case .failed(let t, let d, let offers):
            overlay.showFailed(t, d, offers: offers)
        case .slow(let t, let d):
            overlay.showFailed(t, d, retry: "Start Again")
        case .running:
            if s.generation != loadedGeneration {
                loadedGeneration = s.generation
                pageReady = false
                retries = 0
                overlay.showWorking("Opening Strata…", "")
                loadPage()
            } else if pageReady {
                overlay.hide()
            }
        }
    }

    private func onEngine(_ url: URL?) -> Bool {
        guard let url = url, shown.port > 0 else { return false }
        return url.scheme == "http" && url.host == "127.0.0.1" && url.port == shown.port
    }

    private var closing: Bool { (NSApp.delegate as? AppDelegate)?.closing == true }

    private func loadPage() {
        // While the application closes the engine is being stopped: no page is asked of it (a load tried again, or the
        // page's process ending, would otherwise bring the page and its connections back). While the window is being
        // emptied the load that follows the emptying is the one: it goes to the place asked for last.
        if closing || emptying { return }
        guard let base = Engine.shared.baseURL else { return }
        var target = base
        if let p = pendingPath, let u = URL(string: p, relativeTo: base) {
            target = u.absoluteURL
        } else if let cur = web.url, onEngine(cur) {
            target = cur  // after a restart: the page its owner was on
        }
        if target.fragment != nil, onEngine(web.url), let blank = URL(string: "about:blank") {
            // The window still holds a page of the engine (one that ended by itself leaves its page there), and the
            // address asked for has a part after the #. Where the two differ only in that part, the web view does not
            // load anything: it moves within the page that is there and reports nothing, so the old page would stay and
            // the window would wait for ever. The window is emptied first; the page is asked for when that is done.
            if pendingPath == nil { pendingPath = place(of: target) }  // the empty window no longer says where it was
            emptying = true
            web.load(URLRequest(url: blank))
            return
        }
        web.load(URLRequest(url: target))  // pendingPath is kept until a page has arrived: a load that fails is tried again
    }

    /// What follows the host in an address: the place that is asked of the engine again later.
    private func place(of url: URL) -> String? {
        guard let parts = URLComponents(url: url, resolvingAgainstBaseURL: true) else { return nil }
        var path = parts.percentEncodedPath.isEmpty ? "/" : parts.percentEncodedPath
        while path.hasPrefix("//") { path.removeFirst() }  // put after the engine's address, "//x" would be read as another computer's name
        if let q = parts.percentEncodedQuery { path += "?" + q }
        if let f = parts.percentEncodedFragment { path += "#" + f }
        return path
    }

    /// Show a page of Strata (a path such as /status#data) without loading the whole site again when it is already there.
    func go(_ path: String) {
        show()
        if (NSApp.delegate as? AppDelegate)?.closing == true { return }  // the engine is being stopped: no page is asked of it
        asked += 1
        let mine = asked
        guard shown.phase == .running, let base = Engine.shared.baseURL, let target = URL(string: path, relativeTo: base)?.absoluteURL else {
            pendingPath = path  // shown as soon as Strata is up; until then the window says why it is not
            return
        }
        guard pageReady, onEngine(web.url), let quoted = String(data: (try? JSONSerialization.data(withJSONObject: [path])) ?? Data(), encoding: .utf8) else {
            pendingPath = path  // the page that is still on its way is replaced, and a load that fails is tried again with this one
            loadPage()
            return
        }
        // the page moves by itself when it knows this event (no reload, nothing typed is lost) and says at once that it
        // took the path, by cancelling the event; a page that did not (an older build of the interface) is loaded instead
        web.evaluateJavaScript("!window.dispatchEvent(new CustomEvent('strata:navigate', {detail: \(quoted)[0], cancelable: true}))") { taken, _ in
            // the answer comes a moment later, and by then a Quit or a Restart may have begun, or something else may
            // have been chosen (another place, Back, Reload): what was chosen last is what counts
            if self.closing || mine != self.asked { return }
            if self.pageReady, self.onEngine(self.web.url) {
                if (taken as? Bool) != true { self.web.load(URLRequest(url: target)) }  // the page did not take the path: it is loaded
            } else {
                // the window was emptied or is being loaded anew meanwhile (a restart, an update, an engine that came
                // back), whether or not the page that has gone took the path: it is shown when that is done
                self.pendingPath = path
                if self.shown.phase == .running { self.loadPage() }
            }
        }
    }

    /// Another copy of Strata was chosen (Locate): a place remembered from the first one means nothing there, and neither
    /// does the page of the first one that may still be in the window (the place would be read from it again), nor an
    /// answer that page still owes to a menu item.
    func forgetPage() {
        asked += 1
        pendingPath = nil
        pageReady = false
        emptying = false
        web.stopLoading()
        if let blank = URL(string: "about:blank") { web.load(URLRequest(url: blank)) }
    }

    /// Back (-1) and Forward (1). Before the engine is stopped for a restart the window is emptied, and that empty page
    /// stays in the window's history, as does a page of an engine that answered on another port: both are stepped
    /// over, so that Back ends on a page of the engine that is running and not on an empty window.
    private func entry(_ by: Int) -> WKBackForwardListItem? {
        var n = by
        while by != 0, let item = web.backForwardList.item(at: n) {
            if onEngine(item.url) { return item }
            n += by
        }
        return nil
    }

    func canStep(_ by: Int) -> Bool { pageReady && entry(by) != nil }

    /// Only from a page that is there: while one is on its way (or the window is being emptied for it) a step would
    /// take its place, and the window would wait for a page that no longer comes.
    func step(_ by: Int) {
        guard pageReady, let item = entry(by) else { return }
        asked += 1  // a choice of its own: what the page still owes to an earlier menu item is void
        web.go(to: item)
    }

    /// Reload, from the menu: like Back and Forward a choice of its own. A page that is shown is loaded again by the
    /// web view. With no page there yet and one on its way (after a restart, say), that page is asked for again.
    /// Measured: the web view's own reload then loads the empty window again instead, the load under way ends with
    /// it, and the window waits for a page that no longer comes. With no page and none on its way nothing is asked:
    /// a load that failed is tried again by itself, and an engine that is being stopped is left alone.
    func reload() {
        asked += 1
        if pageReady {
            web.reload()
        } else if shown.phase == .running, web.isLoading {
            loadPage()
        }
    }

    /// Before the engine is stopped: the page lets go of its connections, so the engine can end at once. The page its
    /// owner was on is remembered: when Strata is up again (a restart, an update) it is shown again.
    func blankPage() {
        if pendingPath == nil, let cur = web.url, onEngine(cur) { pendingPath = place(of: cur) }
        pageReady = false
        emptying = false  // emptied to stay empty: nothing is loaded when this arrives
        web.stopLoading()
        if let blank = URL(string: "about:blank") { web.load(URLRequest(url: blank)) }
    }

    func showClosing(_ stopping: Bool) {
        overlay.showWorking(stopping ? "Stopping Strata…" : "Closing…", "")
    }

    func zoom(by step: Double?) {
        let next = step.map { web.pageZoom + CGFloat($0) } ?? 1
        web.pageZoom = min(3, max(0.5, (next * 10).rounded() / 10))
        UserDefaults.standard.set(Double(web.pageZoom), forKey: "pageZoom")
    }

    private func openOutside(_ url: URL) {
        guard ["http", "https", "mailto"].contains((url.scheme ?? "").lowercased()) else { return }
        Log.say("opened in the browser: \(url.host ?? "")\(url.path)")
        #if STRATA_TEST
        TestChannel.note("outside", url.absoluteString)
        #else
        NSWorkspace.shared.open(url)
        #endif
    }

    func openInBrowser() {
        if let u = onEngine(web.url) ? web.url : Engine.shared.baseURL { openOutside(u) }
    }

    // MARK: where the page may go

    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction, decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        guard let url = action.request.url else { decisionHandler(.cancel); return }
        let scheme = (url.scheme ?? "").lowercased()
        if action.shouldPerformDownload { decisionHandler(.download); return }
        if action.targetFrame == nil {  // a link meant for a new window or tab: the owner's own browser shows it
            openOutside(url)
            decisionHandler(.cancel)
            return
        }
        if ["about", "blob", "data"].contains(scheme) || onEngine(url) { decisionHandler(.allow); return }
        if scheme == "http", url.host == "localhost", url.port == shown.port, var parts = URLComponents(url: url, resolvingAgainstBaseURL: false) {
            // the same engine under its other name: one address, so the page keeps what it remembers
            parts.host = "127.0.0.1"
            decisionHandler(.cancel)
            if let same = parts.url { webView.load(URLRequest(url: same)) }
            return
        }
        if action.targetFrame?.isMainFrame == true {  // somewhere else on the web: not in this window
            openOutside(url)
            decisionHandler(.cancel)
            return
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse, decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        if let http = response.response as? HTTPURLResponse, let how = http.value(forHTTPHeaderField: "Content-Disposition"),
           how.lowercased().hasPrefix("attachment") {
            decisionHandler(.download)
            return
        }
        decisionHandler(response.canShowMIMEType ? .allow : .download)
    }

    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration, for action: WKNavigationAction,
                 windowFeatures: WKWindowFeatures) -> WKWebView? {
        if let url = action.request.url { openOutside(url) }
        return nil
    }

    // MARK: the page arriving, or not

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        if emptying, webView.url?.absoluteString == "about:blank" {
            emptying = false
            if shown.phase == .running, !pageReady { loadPage() }  // the window is empty: now the page is loaded whole
            return
        }
        guard onEngine(webView.url) else { return }
        emptying = false
        pageReady = true
        pendingPath = nil
        retries = 0
        Log.say("the page is shown: \(webView.url?.path ?? "")")
        if shown.phase == .running { overlay.hide() }
        #if STRATA_TEST
        TestChannel.writeState()
        #endif
    }

    private func failed(_ error: Error) {
        let e = error as NSError
        if e.code == NSURLErrorCancelled || (e.domain == "WebKitErrorDomain" && e.code == 102) { return }  // replaced by another load, or became a download
        Log.say("the page could not be loaded: \(e.localizedDescription)")
        emptying = false  // whatever was under way has ended: the next load starts from what the window holds then
        guard shown.phase == .running, !pageReady, !closing else { return }
        retries += 1
        if retries <= 6 {
            let generation = loadedGeneration
            onMain(after: 1.2) {
                if generation == self.loadedGeneration && !self.pageReady && self.shown.phase == .running { self.loadPage() }
            }
        } else {
            overlay.showFailed("Strata's page could not be loaded", "The engine is running, but its page did not load. \(e.localizedDescription)")
        }
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) { failed(error) }
    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) { failed(error) }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        let again = shown.phase == .running && !closing
        Log.say("the page's process ended" + (again ? ": the page is loaded again" : ""))
        // The place of a page that was shown is kept now. Measured: without this, a page whose process ended while the engine was
        // away came back on the home page, for once the engine is up again the web view no longer says where it was.
        // The port is not compared: while the engine is away the window does not know the one it will answer on.
        if pageReady, pendingPath == nil, let cur = web.url ?? web.backForwardList.currentItem?.url, cur.scheme == "http", cur.host == "127.0.0.1" {
            pendingPath = place(of: cur)
        }
        pageReady = false
        emptying = false  // an emptying that was under way ended with the process: nothing will report it done
        guard again else { return }  // not running, or closing: the page is loaded when Strata is up again
        overlay.showWorking("Opening Strata…", "")
        loadPage()
    }

    // MARK: what a browser would do for the page

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        Ask.sheet("page_alert", on: window, title: message, buttons: ["OK"]) { _, _ in completionHandler() }
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        Ask.sheet("page_confirm", on: window, title: message, buttons: ["OK", "Cancel"]) { n, _ in completionHandler(n == 0) }
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String, defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        Ask.sheet("page_prompt", on: window, title: prompt, buttons: ["OK", "Cancel"], input: defaultText ?? "") { n, text in completionHandler(n == 0 ? text : nil) }
    }

    func webView(_ webView: WKWebView, runOpenPanelWith parameters: WKOpenPanelParameters, initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping ([URL]?) -> Void) {
        #if STRATA_TEST
        completionHandler(nil)
        #else
        let panel = NSOpenPanel()
        panel.allowsMultipleSelection = parameters.allowsMultipleSelection
        panel.canChooseDirectories = parameters.allowsDirectories
        panel.beginSheetModal(for: window) { r in completionHandler(r == .OK ? panel.urls : nil) }
        #endif
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin, initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(.deny)  // Strata has no use for the camera or the microphone
    }

    // MARK: files the page offers to save

    func webView(_ webView: WKWebView, navigationAction: WKNavigationAction, didBecome download: WKDownload) { download.delegate = self }
    func webView(_ webView: WKWebView, navigationResponse: WKNavigationResponse, didBecome download: WKDownload) { download.delegate = self }

    func download(_ download: WKDownload, decideDestinationUsing response: URLResponse, suggestedFilename: String, completionHandler: @escaping (URL?) -> Void) {
        if let status = (response as? HTTPURLResponse)?.statusCode, status >= 400 {
            // what came is not the file but the engine's refusal: it is said, and nothing is saved under the file's name
            completionHandler(nil)
            refused(download.originalRequest?.url ?? response.url, status)
            return
        }
        let key = ObjectIdentifier(download)
        func take(_ url: URL?) {
            guard let url = url else { completionHandler(nil); return }
            try? FileManager.default.removeItem(at: url)  // the panel has already asked before replacing a file
            saving[key] = url
            completionHandler(url)
        }
        #if STRATA_TEST
        take(TestChannel.savePath(suggestedFilename))
        #else
        let panel = NSSavePanel()
        panel.nameFieldStringValue = suggestedFilename
        panel.canCreateDirectories = true
        if !window.isVisible { show() }
        panel.beginSheetModal(for: window) { r in take(r == .OK ? panel.url : nil) }
        #endif
    }

    /// A file the page offered was refused: its reason is asked for once more (the download took no answer), and shown.
    private func refused(_ url: URL?, _ status: Int) {
        Log.say("a file from the page was refused (\(status)): nothing was saved")
        let port = shown.port
        let path = onEngine(url) ? url.map { $0.path(percentEncoded: true) + ($0.query(percentEncoded: true).map { "?" + $0 } ?? "") } : nil
        DispatchQueue.global().async {
            let said = path.flatMap { Engine.request("GET", port: port, path: $0, timeout: 10) }.flatMap { $0.status >= 400 ? $0.json["detail"] : nil }
            var why = said as? String ?? (said as? [String: Any])?["message"] as? String ?? ""
            why = why.isEmpty ? "Strata's engine refused this file. Try again; if it stays, choose Restart Strata in the Strata menu." : why.prefix(1).uppercased() + why.dropFirst()
            if !why.hasSuffix(".") { why += "." }
            onMain {
                Ask.sheet("save_refused", on: self.window, title: "The file was not saved", text: why, buttons: ["OK"]) { _, _ in }
            }
        }
    }

    func downloadDidFinish(_ download: WKDownload) {
        if let url = saving.removeValue(forKey: ObjectIdentifier(download)) {
            Log.say("saved a file from the page: \(url.lastPathComponent)")
            #if STRATA_TEST
            TestChannel.note("saved", url.path)
            #endif
        }
    }

    func download(_ download: WKDownload, didFailWithError error: Error, resumeData: Data?) {
        saving.removeValue(forKey: ObjectIdentifier(download))
        if (error as NSError).code == NSURLErrorCancelled { return }  // its owner pressed Cancel in the save panel: nothing to report
        Log.say("a file from the page could not be saved: \(error.localizedDescription)")
        Ask.sheet("save_failed", on: window, title: "The file could not be saved", text: error.localizedDescription, buttons: ["OK"]) { _, _ in }
    }
}
