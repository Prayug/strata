// Text that leaves the application (a failure shown in the window, the short form of the diagnostics) is passed through
// here first.
//
// The full diagnostic report is cleaned by the engine's own code (backend/strata/desktop.py), which knows the stored
// keys and removes exactly those. This is the application's own, smaller net for the moments when that code cannot be
// run or is not asked: it goes by shape alone. It removes what looks like a credential, an e-mail address, the query of a
// web address and the user's name; it cannot know a key that looks like an ordinary word.
import Foundation

enum Scrub {
    private static func rule(_ pattern: String, _ with: String, _ options: NSRegularExpression.Options = []) -> (NSRegularExpression, String)? {
        (try? NSRegularExpression(pattern: pattern, options: options)).map { ($0, with) }
    }

    private static let rules: [(NSRegularExpression, String)] = [
        // Authorization: Bearer …, Authorization: Basic …
        rule(#"\b((?:proxy-)?authorization)\b(["']?\s*[:=]\s*["']?)[^\r\n"']+"#, "$1$2[removed]", [.caseInsensitive]),
        rule(#"\b(bearer|basic)\s+[A-Za-z0-9._~+/=-]{12,}"#, "$1 [removed]", [.caseInsensitive]),
        // a signed token: three runs joined by dots, the first two beginning the way encoded JSON does
        rule(#"\beyJ[A-Za-z0-9_-]{6,}\.eyJ[A-Za-z0-9_-]{6,}\.[A-Za-z0-9_-]*"#, "[removed]"),
        // user:password@ in an address, and the query of an address
        rule(#"\b([a-z][a-z0-9+.-]*://)[^/\s@"']+@"#, "$1", [.caseInsensitive]),
        rule(#"(\b[a-z][a-z0-9+.-]*://[^\s?"'<>]+)\?[^\s"'<>]+"#, "$1?[removed]", [.caseInsensitive]),
        // name = value, "name": "value" where the name says it is a secret
        // (also inside text that was quoted once more: \"name\": \"value\")
        rule(#"((?:\\?["'])?[A-Za-z0-9_.-]*(?:key|secret|token|passw|pwd|credential|cookie|session)[A-Za-z0-9_.-]*(?:\\?["'])?\s*[:=]\s*)(\\?"[^"\r\n]*"|\\?'[^'\r\n]*'|[^\s,;&]+)"#,
             "$1[removed]", [.caseInsensitive]),
        // keys by the way they begin
        rule(#"\bsk-[A-Za-z0-9_-]{16,}"#, "[removed]"),
        rule(#"\b(?:PK|AK|CK)[A-Z0-9]{16,}\b"#, "[removed]"),
        // an e-mail address: its last part is a word (python@3.12 and node@20.11.1 are folders), and git@host: begins the
        // address of a repository
        rule(#"(?<![A-Za-z0-9._%+-])(?!git@[A-Za-z0-9.-]+:)[A-Za-z0-9._%+-]+@(?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,}(?![A-Za-z0-9-])"#, "[e-mail removed]"),
    ].compactMap { $0 }

    /// A long run of letters and digits with no meaning to read: 32 or more characters with at least three digits and
    /// three letters among them (40 or more when it has the + and / of an encoded value, which a path has too: such a run
    /// counts only when it mixes capitals, small letters and digits and does not start the way a path does). The number
    /// of a commit and an identifier of the 8-4-4-4-12 kind go too: by shape alone they cannot be told from a key.
    private static let longRun = try? NSRegularExpression(pattern: #"(?<![A-Za-z0-9_+/.~-])[A-Za-z0-9_+/-]{32,}={0,2}"#)

    private static func opaque(_ run: Substring) -> Bool {
        let digits = run.filter { $0.isNumber }.count
        let letters = run.filter { $0.isLetter }.count
        guard digits >= 3, letters >= 3 else { return false }
        if run.contains("/") || run.contains("+") {
            if run.count < 40 || run.hasPrefix("/") || run.hasPrefix("~") { return false }
            return run.contains(where: { $0.isUppercase }) && run.contains(where: { $0.isLowercase })
        }
        return true
    }

    /// The user's name where it stands as a word of its own (inside a longer word it is part of that word).
    private static let userName: NSRegularExpression? = {
        let name = NSUserName()
        guard name.count >= 3 else { return nil }
        return try? NSRegularExpression(pattern: "(?<![A-Za-z0-9_])" + NSRegularExpression.escapedPattern(for: name) + "(?![A-Za-z0-9_])", options: [.caseInsensitive])
    }()

    /// One line, or several: the same text with what looks like a credential removed, the home folder written as ~ and
    /// the user's name as (user). A line longer than 2,000 characters is cut there.
    static func clean(_ text: String) -> String {
        var out: [String] = []
        for piece in text.components(separatedBy: "\n") {
            var s = Config.tilde(piece)
            if s.count > 2000 { s = String(s.prefix(2000)) + " […]" }
            for (re, with) in rules {
                s = re.stringByReplacingMatches(in: s, range: NSRange(s.startIndex..., in: s), withTemplate: with)
            }
            if let re = longRun {
                for m in re.matches(in: s, range: NSRange(s.startIndex..., in: s)).reversed() {
                    if let r = Range(m.range, in: s), opaque(s[r]) { s.replaceSubrange(r, with: "[removed]") }
                }
            }
            if let re = userName {
                s = re.stringByReplacingMatches(in: s, range: NSRange(s.startIndex..., in: s), withTemplate: "(user)")
            }
            out.append(s)
        }
        return out.joined(separator: "\n")
    }
}
