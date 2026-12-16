import Foundation

@main
struct NextStepsTests {
    static func main() {
        func expect(_ heard: String, _ answer: String, _ commands: [String], watching: Bool = false) {
            let options = NextSteps.options(heard: heard, answer: answer, watching: watching)
            precondition(options.map(\.command) == commands, heard)
            precondition(options.count <= 2 && options.allSatisfy { $0.title.count <= 15 })
        }
        expect("Describe my screen", "Notes shows Today", ["Describe my screen"])
        expect("Read my screen", "Notes. Scratch\nNotes", ["Read my screen", "What changed?"], watching: true)
        expect("Which application has focus?", "FreeMilk", ["Describe my screen"])
        expect("Watch my screen", "Watching Notes locally.", ["What changed?", "Describe my screen"], watching: true)
        expect("Watch my screen", "Watching Notes locally.", [])
        expect("Circle Start", "Marked Start.", ["Clear marks"])
        expect("Queue task scroll down", "Task 2 queued.", ["List tasks"])
        expect("Describe my screen", "Notes shows a password", [])
        expect("Identify the focused app", "No active app.", [])
        expect("Circle Send", "Marked Send.", [])
        expect("Click Test", "Control change verified.", [])
        expect("Tell me a story", "Marked Test.", [], watching: true)
        expect("Watch my screen", "Review permissions", [], watching: true)
        expect("Describe my screen", "Confirm", [])
        expect("Read my screen", "Moot couldn’t identify a visible window.", [])
        print("NextSteps checks passed.")
    }
}
