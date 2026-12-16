#if DEBUG && os(iOS) && !targetEnvironment(macCatalyst) && !targetEnvironment(simulator) && !MOOT_SMOKE
import CryptoKit
import Foundation
import UIKit

extension AutomationProvider {
  /// One explicit developer launch. Only a public key and sealed box pass
  /// through Caches. The private key is never written to the filesystem.
  @MainActor static func importOnRequest() async -> Bool {
    guard ProcessInfo.processInfo.arguments.contains("--setup-free-router") else { return false }
    let dir = URL.cachesDirectory
    let local = Curve25519.KeyAgreement.PrivateKey()
    let publicFile = dir.appending(path:"moot-setup.pub")
    let boxFile = dir.appending(path:"moot-setup.sealed")
    let receipt = dir.appending(path:"moot-setup.done")
    let fm = FileManager.default
    for url in [publicFile, boxFile, receipt] { try? fm.removeItem(at: url) }
    defer { for url in [publicFile, boxFile] { try? fm.removeItem(at: url) } }
    do {
      try local.publicKey.rawRepresentation.write(to: publicFile, options: [.atomic, .completeFileProtection])
      for _ in 0..<160 {
        try await Task.sleep(for: .milliseconds(500))
        guard UIApplication.shared.isProtectedDataAvailable else { return false }
        guard let data = try? Data(contentsOf: boxFile), (85...340).contains(data.count) else { continue }
        let remote = try Curve25519.KeyAgreement.PublicKey(rawRepresentation: data.prefix(32))
        let secret = try local.sharedSecretFromKeyAgreement(with: remote)
        let key = secret.hkdfDerivedSymmetricKey(using: SHA256.self, salt: local.publicKey.rawRepresentation,
          sharedInfo: Data("moot-router-v1".utf8), outputByteCount: 32)
        let box = try AES.GCM.SealedBox(combined: Data(data.dropFirst(32)))
        let clear = try AES.GCM.open(box, using: key)
        guard let credential = String(data: clear, encoding: .utf8), store(credential), read() == credential else { return false }
        try Data("connected".utf8).write(to: receipt, options: .atomic)
        return true
      }
    } catch { return false }
    return false
  }
}
#endif
