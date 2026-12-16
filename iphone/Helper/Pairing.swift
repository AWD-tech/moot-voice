import UIKit
import UserNotifications

extension iCTRLUITests: AuthManagerDelegate {
  func authManager(_ manager: AuthManager, didReceiveAuthRequest clientName: String,
                   requestID: String, nearby: Bool, fingerprint: String?,
                   completion: @escaping (Bool) -> Void) {
    guard !nearby, clientName == "Moot on this iPhone" else { completion(false); return }
    let deadline = ContinuousClock.now + .seconds(AuthManager.approvalTimeout)
    DispatchQueue.main.async {
      TrialPairing.shared.begin(id: requestID, deadline: deadline, reply: completion)
    }
  }

  func authManager(_ manager: AuthManager, didExpireAuthRequest clientName: String, requestID: String) {
    DispatchQueue.main.async { TrialPairing.shared.expire(requestID) }
  }
}

/// The XCTest runner has an empty scene. Keep a window attached when the
/// helper is opened directly or by tapping a notification before activation.
@MainActor final class TrialPairing: NSObject {
  static let shared = TrialPairing()

  private struct Request {
    let id: String
    let deadline: ContinuousClock.Instant
    let reply: (Bool) -> Void
  }

  private var pending: Request?
  private var window: UIWindow?
  private var title = "Moot Trial"
  private var message = "Open Moot and choose Pair App Control. Return here to review your request."
  private var reviewing: String?

  func start() {
    NotificationCenter.default.addObserver(self, selector: #selector(sceneActivated(_:)),
      name: UIScene.didActivateNotification, object: nil)
    show()
  }

  func begin(id: String, deadline: ContinuousClock.Instant, reply: @escaping (Bool) -> Void) {
    guard pending == nil, ContinuousClock.now < deadline else { reply(false); return }
    pending = Request(id: id, deadline: deadline, reply: reply)
    // Opening the helper directly must work even when notifications are off.
    review(id)
    let content = UNMutableNotificationContent()
    content.title = "Moot on this iPhone"
    content.body = "Review a pairing that stays on this iPhone until removed."
    content.sound = .default
    content.categoryIdentifier = iCTRLUITests.authCategoryID
    let request = UNNotificationRequest(identifier: id, content: content, trigger: nil)
    UNUserNotificationCenter.current().add(request) { _ in }
  }

  // A tap is only a request to review. Never substitute the newest request
  // when an older notification is opened or its buttons are pressed.
  func review(_ id: String) {
    guard let request = pending, request.id == id else { return }
    guard ContinuousClock.now < request.deadline else { expire(id); return }
    status("Allow Moot App Control?",
           "Only approve a request you started in Moot. Pairing stays on this iPhone until removed. This replaces any previous pairing. Moot can open supported apps, navigate Clock and press Calculator keys.",
           review: id)
  }

  func answer(_ id: String, allow: Bool) {
    guard let request = pending, request.id == id else { return }
    guard ContinuousClock.now < request.deadline else { expire(id); return }
    clearRequest(id)
    request.reply(allow)
    status(allow ? "Request approved" : "Request denied",
           allow ? "Return to Moot to finish pairing." : "Return to Moot to start a new request.")
  }

  // AuthManager owns the timeout and already closes the original request.
  func expire(_ id: String) {
    guard pending?.id == id else { return }
    clearRequest(id)
    status("Request expired", "Return to Moot to start a new pairing request.")
  }

  private func clearRequest(_ id: String) {
    pending = nil
    let center = UNUserNotificationCenter.current()
    center.removePendingNotificationRequests(withIdentifiers: [id])
    center.removeDeliveredNotifications(withIdentifiers: [id])
  }

  private func status(_ heading: String, _ detail: String, review: String? = nil) {
    title = heading
    message = detail
    reviewing = review
    show()
  }

  @objc private func sceneActivated(_ notification: Notification) { show() }

  private func show() {
    guard let scene = UIApplication.shared.connectedScenes.compactMap({ $0 as? UIWindowScene })
      .first(where: { $0.activationState == .foregroundActive }) else { return }
    if let request = pending, ContinuousClock.now >= request.deadline { expire(request.id); return }
    if window?.windowScene !== scene {
      window = UIWindow(windowScene: scene)
      window?.windowLevel = UIWindow.Level.normal + 1
    }
    let controller = UIViewController()
    controller.view.backgroundColor = .systemBackground
    let scroll = UIScrollView()
    let stack = UIStackView()
    stack.axis = .vertical
    stack.spacing = 16
    let connected = pending == nil && !AuthManager.shared.activeSessions.isEmpty
    let heading = connected ? "Moot is paired" : title
    let detail = connected ? "Return to Moot. Your pairing stays on this iPhone until you remove it." : message
    for (text, style) in [(heading, UIFont.TextStyle.title1), (detail, .body)] {
      let label = UILabel()
      label.text = text
      label.font = .preferredFont(forTextStyle: style)
      label.adjustsFontForContentSizeCategory = true
      label.numberOfLines = 0
      label.textColor = style == .body ? .secondaryLabel : .label
      stack.addArrangedSubview(label)
    }
    if let id = reviewing {
      for allow in [true, false] {
        var config = allow ? UIButton.Configuration.filled() : .gray()
        config.title = allow ? "Allow" : "Deny"
        config.buttonSize = .large
        let button = UIButton(configuration: config, primaryAction: UIAction(title: config.title ?? "") { [weak self] _ in
          guard let self, self.reviewing == id, self.window?.windowScene?.activationState == .foregroundActive
          else { return }
          self.answer(id, allow: allow)
        })
        stack.addArrangedSubview(button)
      }
    }
    if connected || AuthManager.shared.needsRevocationRetry {
      var config = UIButton.Configuration.gray()
      config.title = "Forget pairing"
      config.buttonSize = .large
      let forget = UIButton(configuration: config, primaryAction: UIAction(title: "Forget pairing") { [weak self] _ in
        guard let self, self.pending == nil, self.window?.windowScene?.activationState == .foregroundActive else { return }
        let removed = AuthManager.shared.revokeAll()
        self.status(removed ? "Pairing removed" : "Couldn’t remove pairing",
                    removed ? "Start a new request in Moot to reconnect." : "Unlock this iPhone and try again.")
      })
      stack.addArrangedSubview(forget)
    }
    scroll.translatesAutoresizingMaskIntoConstraints = false
    stack.translatesAutoresizingMaskIntoConstraints = false
    controller.view.addSubview(scroll)
    scroll.addSubview(stack)
    let safe = controller.view.safeAreaLayoutGuide
    let content = scroll.contentLayoutGuide
    NSLayoutConstraint.activate([
      scroll.topAnchor.constraint(equalTo: safe.topAnchor),
      scroll.bottomAnchor.constraint(equalTo: safe.bottomAnchor),
      scroll.leadingAnchor.constraint(equalTo: safe.leadingAnchor),
      scroll.trailingAnchor.constraint(equalTo: safe.trailingAnchor),
      stack.topAnchor.constraint(equalTo: content.topAnchor, constant: 48),
      stack.bottomAnchor.constraint(equalTo: content.bottomAnchor, constant: -24),
      stack.leadingAnchor.constraint(equalTo: content.leadingAnchor, constant: 24),
      stack.trailingAnchor.constraint(equalTo: content.trailingAnchor, constant: -24),
      stack.widthAnchor.constraint(equalTo: scroll.frameLayoutGuide.widthAnchor, constant: -48),
    ])
    window?.rootViewController = controller
    window?.makeKeyAndVisible()
  }
}
