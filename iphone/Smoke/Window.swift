// Temporary Catalyst process for inspecting SwiftUI on an actual UIKit window.
import SwiftUI
import UIKit

@main struct ProbeApp: App {
  @StateObject private var model = Assistant(persist: false)
  var body: some Scene {
    WindowGroup {
      Root(model: model)
        .task {
          guard let path = ProcessInfo.processInfo.environment["MOOT_RENDER"] else { exit(2) }
          try? await Task.sleep(for: .milliseconds(700))
          guard let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene,
            let window = scene.windows.first(where: { $0.isKeyWindow })
          else { exit(3) }
          @MainActor func render(_ name: String) {
            let surface = UIApplication.shared.connectedScenes.compactMap { $0 as? UIWindowScene }
              .flatMap(\.windows).first { $0.isKeyWindow && !$0.isHidden } ?? window
            var page = surface.rootViewController
            while let presented = page?.presentedViewController { page = presented }
            let view = page?.view ?? surface
            let png = UIGraphicsImageRenderer(bounds: view.bounds).pngData { context in
              view.layer.render(in: context.cgContext)
            }
            try? png.write(to: URL(fileURLWithPath: path).appendingPathComponent(name + ".png"))
          }
          scene.sizeRestrictions?.minimumSize = CGSize(width: 390, height: 820)
          scene.sizeRestrictions?.maximumSize = CGSize(width: 390, height: 820)
          try? await Task.sleep(for: .milliseconds(600))
          render("talk")
          model.provider = .chatGPT
          model.settings = true
          try? await Task.sleep(for: .milliseconds(710))
          render("provider")
          model.settings = false
          try? await Task.sleep(for: .milliseconds(620))
          model.send("Which planet has rings?")
          guard case .chat = model.offer?.action else { exit(4) }
          try? await Task.sleep(for: .milliseconds(710))
          render("review")
          model.cancel()
          try? await Task.sleep(for: .milliseconds(610))
          model.selected = 1
          try? await Task.sleep(for: .milliseconds(450))
          render("work")
          model.selected = 3
          try? await Task.sleep(for: .milliseconds(450))
          render("developer")
          exit(0)
        }
    }
  }
}
