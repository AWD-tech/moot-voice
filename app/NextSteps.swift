import Foundation

/// Suggestions are fixed local commands. Never interpolate a transcript, label,
/// task description or screen contents into the command sent on a click.
enum NextSteps {
    static func options(heard: String, answer: String, watching: Bool) -> [(title: String, command: String)] {
        guard !heard.isEmpty, !answer.isEmpty, heard.count <= 500, answer.count <= 3000 else { return [] }
        let query = heard.lowercased().replacingOccurrences(of: "’", with: "'")
            .trimmingCharacters(in: CharacterSet(charactersIn: " .?!"))
        let reply = answer.trimmingCharacters(in: .whitespacesAndNewlines)
        func matches(_ text: String, _ pattern: String) -> Bool {
            text.range(of: pattern, options: [.regularExpression, .caseInsensitive]) != nil
        }
        let excluded = #"\b(?:review|confirm|approve|pending|permission[s]?|secure|protected|private|secret|token|password|passcode|payment|credit card|error|failed|unable|unverified|stopped|unavailable|couldn['’]t|can['’]t|cannot|no readable|no active|no foreground|try again|ask again|allow moot|send|delete|buy|publish|share)\b"#
        guard !reply.isEmpty, !matches(query, excluded), !matches(reply, excluded) else { return [] }

        let describe = ("Describe screen", "Describe my screen")
        let changes = ("What changed?", "What changed?")
        if matches(query, #"^(?:watch|follow|monitor) (?:my |the )?screen$"#),
           watching, reply.hasPrefix("Watching "), reply.contains(" locally.") {
            return [changes, describe]
        }
        if watching, query == "what changed",
           matches(reply, #"^(?:Now visible in |No longer visible |Switched from |The focused window changed\.|No (?:new changes|change yet)\.)"#) {
            return [describe, changes]
        }
        if matches(query, #"^(?:circle|highlight|point to|point at|draw an arrow to|show me where|where is) [^\n]+$"#),
           matches(reply, #"^Marked [^\n]+\.$"#) {
            return [("Clear marks", "Clear marks")]
        }
        if matches(query, #"^(?:identify the focused app|which application has focus|what app is active|what is the focused app|what(?:'s| is) on (?:my |the )?screen)$"#),
           matches(reply, #"^[\p{L}\p{N}][\p{L}\p{N} .&+\-]{0,48}(?<!\.)$"#) {
            return watching ? [describe, changes] : [describe]
        }
        let read = matches(query, #"^(?:read (?:the text on )?|transcribe )(?:my |the )?(?:screen|window)$"#)
        let summary = matches(query, #"^(?:describe|summari[sz]e) (?:my |the )?(?:screen|window|desktop)$"#)
        if (read && matches(reply, #"^[^\n]{1,50}\. .+"#)) ||
            (summary && matches(reply, #"^[^\n]{1,50} shows .+"#)) {
            let refresh = ("What about now?", read ? "Read my screen" : "Describe my screen")
            return watching ? [refresh, changes] : [refresh]
        }
        if matches(query, #"^(?:list tasks|task board|task list|queue task .+|pause task|plan status)$"#),
           matches(reply, #"^(?:Task [0-9]+ (?:queued|active|paused|finished)\b|(?:Paused\. )?[0-9]+ of [0-9]+ steps verified\.)"#) {
            return [("List tasks", "List tasks")]
        }
        return []
    }
}
