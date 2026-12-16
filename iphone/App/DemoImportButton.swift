import AVFoundation
import CoreTransferable
import PhotosUI
import SwiftUI
import UniformTypeIdentifiers
import Vision

struct DemoImportButton: View {
  let onReview: ([LearnedStep]) -> Void
  @State private var selection: PhotosPickerItem?
  @State private var scanning = false
  @State private var message = ""
  @Environment(\.scenePhase) private var phase

  var body: some View {
    VStack(alignment: .leading, spacing: 8) {
      if scanning {
        ProgressView("Looking for supported screens…")
        Button("Cancel import", role: .cancel) { cancel() }
      } else {
        PhotosPicker(selection: $selection, matching: .videos, preferredItemEncoding: .current) {
          Label("Choose a screen recording", systemImage: "video")
        }
      }
      Text("Choose your own iPhone recording, up to 30 seconds and 60 MB. Pause on each screen for two seconds. Moot can suggest swipes in any app with readable moving text. It recognizes some app screens. Review each step. To teach an existing shortcut, say “When I say practice, run shortcut Daily Practice”.")
        .font(.footnote).foregroundStyle(.secondary)
      if !message.isEmpty { Text(message).font(.footnote) }
    }
    .onDisappear { cancel() }
    .onChange(of: phase) { _, value in
      if value == .background { cancel() }
    }
    .task(id: selection) {
      guard let item = selection, !Task.isCancelled else { return }
      scanning = true
      message = ""
      do {
        let suggestions = try await DemoMovie.scan(item)
        guard !Task.isCancelled, selection == item else { return }
        cancel()
        guard phase == .active else { return }
        if suggestions.isEmpty {
          message = "No clear screen changes found. Try a slower recording."
        } else {
          onReview(suggestions)
        }
      } catch {
        guard !Task.isCancelled, selection == item else { return }
        cancel()
        message = (error as? DemoMovie.Failure)?.rawValue ?? "Couldn’t read this recording. Choose a shorter video."
      }
    }
  }

  private func cancel() {
    selection = nil
    scanning = false
  }
}

private final class DemoMovie: Transferable, Sendable {
  enum Failure: String, Error {
    case size = "Choose a recording up to 60 MB."
    case duration = "Choose a recording between 1 and 30 seconds."
    case overflow = "More than 16 steps found. Choose a shorter recording."
  }

  let url: URL
  init(copying source: URL) throws {
    let info = try source.resourceValues(forKeys: [.fileSizeKey, .isRegularFileKey])
    guard info.isRegularFile == true, let size = info.fileSize, (1...60_000_000).contains(size)
    else { throw Failure.size }
    url = FileManager.default.temporaryDirectory
      .appendingPathComponent(UUID().uuidString).appendingPathExtension("mov")
    do { try FileManager.default.copyItem(at: source, to: url) }
    catch {
      try? FileManager.default.removeItem(at: url)
      throw error
    }
  }
  deinit { try? FileManager.default.removeItem(at: url) }

  static var transferRepresentation: some TransferRepresentation {
    FileRepresentation(importedContentType: .movie) { file in
      try Task.checkCancellation()
      return try DemoMovie(copying: file.file)
    }
  }

  static func scan(_ item: PhotosPickerItem) async throws -> [LearnedStep] {
    guard let movie = try await item.loadTransferable(type: DemoMovie.self) else { return [] }
    defer { try? FileManager.default.removeItem(at: movie.url) }
    try Task.checkCancellation()
    let asset = AVURLAsset(url: movie.url)
    let seconds = try await asset.load(.duration).seconds
    guard seconds.isFinite, (1...30).contains(seconds) else { throw Failure.duration }
    let generator = AVAssetImageGenerator(asset: asset)
    generator.appliesPreferredTrackTransform = true
    generator.maximumSize = CGSize(width: 1200, height: 1200)
    generator.requestedTimeToleranceBefore = CMTime(seconds: 0.12, preferredTimescale: 600)
    generator.requestedTimeToleranceAfter = generator.requestedTimeToleranceBefore
    var frames = DemoFrames()
    for offset in stride(from: 0.2, to: seconds - 0.1, by: 0.5) {
      try Task.checkCancellation()
      let frame = try await generator.image(at: CMTime(seconds: offset, preferredTimescale: 600))
      try Task.checkCancellation()
      try autoreleasepool {
        let ocr = VNRecognizeTextRequest()
        ocr.recognitionLevel = .accurate
        ocr.recognitionLanguages = ["en-US"]
        ocr.usesLanguageCorrection = false
        try VNImageRequestHandler(cgImage: frame.image).perform([ocr])
        frames.append((ocr.results ?? []).compactMap { observation in
          guard let line = observation.topCandidates(1).first, line.confidence >= 0.65 else { return nil }
          return DemoFrames.Label(text: line.string, y: observation.boundingBox.midY)
        })
      }
      if frames.overflow { throw Failure.overflow }
    }
    return frames.steps.compactMap { hint in
      switch hint {
      case .app(let name): return DeviceApp(rawValue: name).map(LearnedStep.show)
      case .page(let name): return DeviceCommand.Page(rawValue: name).map(LearnedStep.clock)
      case .instagramScroll: return .instagramScroll
      case .swipe(let up): return .swipe(up: up)
      }
    }
  }
}
