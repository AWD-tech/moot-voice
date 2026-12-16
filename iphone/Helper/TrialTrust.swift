import Foundation
import Security

/// One private, device-only item. The versioned service deliberately ignores
/// every grant from an older trial, which had different consent terms.
enum TrialTrust {
  static let clientName = "Moot on this iPhone"
  static let instance = UUID().uuidString

  private static var query: [String: Any] {
    [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "org.mootvoice.trial.approval.v3",
      kSecAttrAccount as String: "approved-client",
      kSecAttrSynchronizable as String: false,
    ]
  }

  // AuthManager serializes reads, replacement and revocation under its lock.
  // Read the item on demand so a locked device never falls back to a cached key.
  static func load() -> AuthSession? {
    var lookup = query
    lookup[kSecReturnData as String] = true
    lookup[kSecMatchLimit as String] = kSecMatchLimitOne
    var item: CFTypeRef?
    guard SecItemCopyMatching(lookup as CFDictionary, &item) == errSecSuccess,
          let data = item as? Data,
          let grant = try? JSONDecoder().decode(AuthSession.self, from: data),
          grant.clientName == clientName, let key = grant.key, key.count == 32,
          SecureEnvelope.tokenId(for: key) == grant.id else { return nil }
    return grant
  }

  static func save(_ grant: AuthSession) -> Bool {
    guard grant.clientName == clientName, let key = grant.key, key.count == 32,
          SecureEnvelope.tokenId(for: key) == grant.id,
          let data = try? JSONEncoder().encode(grant) else { return false }
    let attributes: [String: Any] = [
      kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
      kSecValueData as String: data,
    ]
    // Update atomically. A failed replacement must not first delete consent.
    let status = SecItemUpdate(query as CFDictionary, attributes as CFDictionary)
    if status == errSecItemNotFound {
      return SecItemAdd(query.merging(attributes) { _, new in new } as CFDictionary, nil) == errSecSuccess
    }
    return status == errSecSuccess
  }

  static func remove() -> Bool {
    let status = SecItemDelete(query as CFDictionary)
    return status == errSecSuccess || status == errSecItemNotFound
  }
}
