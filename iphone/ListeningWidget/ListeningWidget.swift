import ActivityKit
import SwiftUI
import WidgetKit

@main struct ListeningWidget: Widget {
  private let openMoot = URL(string: "moot-mobile://listening")

  var body: some WidgetConfiguration {
    ActivityConfiguration(for: ListeningAttributes.self) { context in
      HStack(spacing: 12) {
        context.microphone.font(.title2)
        VStack(alignment: .leading, spacing: 3) {
          Text(context.listening ? "Moot is listening" : "Listening ended").font(.headline)
          Text("Tap to open Moot").font(.subheadline).foregroundStyle(.secondary)
        }
        Spacer(minLength: 4)
        if context.listening { context.countdown.font(.title3) }
      }
      .padding()
      .widgetURL(openMoot)
    } dynamicIsland: { context in
      DynamicIsland {
        DynamicIslandExpandedRegion(.leading) {
          HStack {
            context.microphone
            Text("Moot").font(.headline)
          }
        }
        DynamicIslandExpandedRegion(.trailing) {
          if context.listening { context.countdown }
        }
        DynamicIslandExpandedRegion(.bottom) {
          Text(context.listening ? "Listening" : "Listening ended")
            .frame(maxWidth: .infinity, alignment: .leading)
        }
      } compactLeading: {
        context.microphone
      } compactTrailing: {
        if context.listening { context.countdown } else { Text("Done") }
      } minimal: {
        context.microphone
      }
      .widgetURL(openMoot)
    }
  }
}

private extension ActivityViewContext where Attributes == ListeningAttributes {
  var listening: Bool {
    state.listening && !isStale && Date() < attributes.interval.upperBound
  }

  var microphone: some View {
    Image(systemName: listening ? "mic.fill" : "mic.slash.fill")
      .foregroundStyle(listening ? Color.orange : Color.secondary)
      .accessibilityLabel(listening ? "Moot is listening" : "Listening ended")
  }

  var countdown: some View {
    Text(timerInterval: attributes.interval, countsDown: true, showsHours: false)
      .monospacedDigit().lineLimit(1).minimumScaleFactor(0.75)
      .frame(maxWidth: 52, alignment: .trailing)
  }
}
