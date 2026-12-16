#if os(iOS) && !targetEnvironment(macCatalyst)
  import ActivityKit
  import Foundation

  /// The Lock Screen receives only the time window and microphone status.
  struct ListeningAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
      let listening: Bool
    }
    let interval: ClosedRange<Date>
  }

  #if !MOOT_WIDGET
    @MainActor final class ListeningActivity {
      private typealias Session = Activity<ListeningAttributes>
      private var current: Session?
      private var timeout: Task<Void, Never>?

      // Snapshot once. A second Voice instance must not end a live capture.
      private static let launchCleanup: Void = {
        for session in Session.activities { dismiss(session) }
      }()

      init() { _ = Self.launchCleanup }

      func start() {
        guard current == nil, ActivityAuthorizationInfo().areActivitiesEnabled else { return }
        let deadline = ContinuousClock.now + .seconds(45)
        let start = Date()
        let interval = start...start.addingTimeInterval(45)
        let content = ActivityContent(
          state: ListeningAttributes.ContentState(listening: true), staleDate: interval.upperBound)
        // Listening also works when iOS declines to show the activity.
        guard let session = try? Session.request(
          attributes: ListeningAttributes(interval: interval), content: content)
        else { return }
        current = session
        timeout = Task {
          do { try await Task.sleep(until: deadline, clock: .continuous) } catch { return }
          guard current?.id == session.id else { return }
          stop()
        }
      }

      func stop() {
        timeout?.cancel()
        timeout = nil
        guard let session = current else { return }
        current = nil
        Self.dismiss(session)
      }

      private static func dismiss(_ session: Session) {
        Task {
          await session.end(
            ActivityContent(state: .init(listening: false), staleDate: nil),
            dismissalPolicy: .immediate)
        }
      }
    }
  #endif
#elseif !MOOT_WIDGET
  @MainActor final class ListeningActivity {
    func start() {}
    func stop() {}
  }
#endif
