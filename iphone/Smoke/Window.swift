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
            let png = UIGraphicsImageRenderer(bounds: window.bounds).pngData { context in
              window.layer.render(in: context.cgContext)
            }
            try? png.write(to: URL(fileURLWithPath: path).appendingPathComponent(name + ".png"))
          }
          scene.sizeRestrictions?.minimumSize = CGSize(width: 390, height: 820)
          scene.sizeRestrictions?.maximumSize = CGSize(width: 390, height: 820)
          try? await Task.sleep(for: .milliseconds(600))
          render("talk")
          model.selected = 1
          try? await Task.sleep(for: .milliseconds(450))
          render("work")
          #if MOOT_DEVELOPER
            model.selected = 3
            try? await Task.sleep(for: .milliseconds(450))
            render("developer")
          #endif
          exit(0)
        }
    }
  }
}
