import Foundation
import ImageIO
import Vision

enum AppResearch {
  private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask, willPerformHTTPRedirection response: HTTPURLResponse,
                    newRequest request: URLRequest, completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
  }
  static func lookup(_ name: String) async throws -> AppKnowledge.Guide? {
    let config = URLSessionConfiguration.ephemeral
    config.timeoutIntervalForResource = 8
    config.urlCache = nil
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    let session = URLSession(configuration:config,delegate:NoRedirect(),delegateQueue:nil)
    defer { session.invalidateAndCancel() }
    guard let url = StoreApp.searchURL(name, country: Locale.current.region?.identifier.lowercased() ?? "us") else { return nil }
    let (bytes, response) = try await session.data(from:url)
    guard (response as? HTTPURLResponse)?.statusCode == 200, bytes.count < 2_000_000,
      let app = try StoreApp.match(bytes,name:name) else { return nil }
    var labels = [String]()
    for image in app.screenshotUrls.prefix(3) {
      try Task.checkCancellation()
      guard image.scheme == "https", image.host?.hasSuffix(".mzstatic.com") == true, image.port == nil,
        let (data, info) = try? await session.data(from:image), data.count <= 5_000_000,
        (info as? HTTPURLResponse)?.statusCode == 200,
        let source = CGImageSourceCreateWithData(data as CFData, nil),
        let pic = CGImageSourceCreateThumbnailAtIndex(source, 0,
          [kCGImageSourceCreateThumbnailFromImageAlways:true,kCGImageSourceThumbnailMaxPixelSize:960] as CFDictionary) else { continue }
      let ocr = VNRecognizeTextRequest()
      ocr.usesLanguageCorrection = false
      ocr.automaticallyDetectsLanguage = true
      try? VNImageRequestHandler(cgImage:pic).perform([ocr])
      for observation in ocr.results ?? [] {
        guard let line = observation.topCandidates(1).first, line.confidence >= 0.7,
          line.string.count <= 28, AppKnowledge.valid(line.string), !labels.contains(line.string),
          line.string.rangeOfCharacter(from:.letters) != nil, labels.count < 40 else { continue }
        labels.append(line.string)
      }
    }
    return .init(name:app.trackName,bundle:app.bundleId,version:app.version,labels:labels,checked:Date())
  }
}
