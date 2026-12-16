import ImageIO
import UIKit
import Vision

enum ImageReader {
  enum Failure: Error { case invalid }
  static func read(_ bytes: Data) async throws -> (UIImage, Snapshot) {
    // Decode only one downsampled frame with EXIF orientation applied.
    try await Task.detached(priority: .userInitiated) {
      let properties =
        [
          kCGImageSourceCreateThumbnailFromImageAlways: true,
          kCGImageSourceCreateThumbnailWithTransform: true,
          kCGImageSourceThumbnailMaxPixelSize: 2400,
        ] as CFDictionary
      guard bytes.count <= 25 * 1024 * 1024,
        let src = CGImageSourceCreateWithData(bytes as CFData, nil),
        let image = CGImageSourceCreateThumbnailAtIndex(src, 0, properties)
      else { throw Failure.invalid }
      let ocr = VNRecognizeTextRequest()
      ocr.recognitionLevel = .accurate
      try VNImageRequestHandler(cgImage: image).perform([ocr])
      let lines = (ocr.results ?? []).compactMap { item -> Snapshot.Line? in
        guard let itemText = item.topCandidates(1).first, itemText.confidence >= 0.55 else {
          return nil
        }
        return Snapshot.Line(text: itemText.string, bounds: item.boundingBox)
      }
      return (UIImage(cgImage: image), Snapshot(id: UUID(), lines: lines, created: Date()))
    }.value
  }
}
