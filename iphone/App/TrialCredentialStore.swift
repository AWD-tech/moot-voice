import Foundation

#if os(iOS) && !targetEnvironment(macCatalyst) && !targetEnvironment(simulator) && !MOOT_SMOKE
  import Security

  /// Private to Moot. Only the iPhone that approved pairing can read it, while unlocked.
  enum TrialCredentialStore {
    private static let client = "Moot on this iPhone"
    private static let lock = NSLock()

    private static func valid(_ credentials: RunnerCredentials) -> Bool {
      credentials.clientName == client && credentials.key.count == 32 && credentials.key.contains { $0 != 0 }
    }

    // The default access group is the app's own. Never opt into a shared group.
    private static var query: [String: Any] {
      [
        kSecClass as String: kSecClassGenericPassword,
        kSecAttrService as String: "org.mootvoice.mobile.trial",
        kSecAttrAccount as String: client,
        kSecAttrSynchronizable as String: false,
        kSecAttrAccessible as String: kSecAttrAccessibleWhenUnlockedThisDeviceOnly,
      ]
    }

    private static func read() -> RunnerCredentials? {
      var request = query
      request[kSecReturnData as String] = true
      request[kSecMatchLimit as String] = kSecMatchLimitOne
      var result: CFTypeRef?
      guard SecItemCopyMatching(request as CFDictionary, &result) == errSecSuccess else {
        // A locked device can temporarily deny access. Leave the item intact.
        return nil
      }
      guard let data = result as? Data,
        let entry = try? JSONDecoder().decode(RunnerCredentials.self, from: data), valid(entry)
      else {
        SecItemDelete(query as CFDictionary)
        return nil
      }
      return entry
    }

    static func load() -> RunnerCredentials? {
      guard !ProcessInfo.processInfo.isiOSAppOnMac else { return nil }
      return lock.withLock { read() }
    }

    static func save(_ credentials: RunnerCredentials) -> Bool {
      guard !ProcessInfo.processInfo.isiOSAppOnMac else { return false }
      return lock.withLock {
        guard valid(credentials), let data = try? JSONEncoder().encode(credentials) else { return false }
        if let prior = read() {
          if prior == credentials { return true }
          let update = [kSecValueData as String: data]
          return SecItemUpdate(query as CFDictionary, update as CFDictionary) == errSecSuccess
        }
        var item = query
        item[kSecValueData as String] = data
        return SecItemAdd(item as CFDictionary, nil) == errSecSuccess
      }
    }

    static func clear() {
      guard !ProcessInfo.processInfo.isiOSAppOnMac else { return }
      lock.withLock { _ = SecItemDelete(query as CFDictionary) }
    }
  }
#else
  enum TrialCredentialStore {
    static func load() -> RunnerCredentials? { nil }
    static func save(_ credentials: RunnerCredentials) -> Bool { false }
    static func clear() {}
  }
#endif
