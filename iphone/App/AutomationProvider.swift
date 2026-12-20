import Foundation
import CryptoKit
import Security

/// Direct automation traffic is independent of the optional chat shortcut.
enum AutomationProvider {
  private static var query: [String: Any] {
    [kSecClass as String: kSecClassGenericPassword,
     kSecAttrService as String: "org.mootvoice.mobile.automation",
     kSecAttrAccount as String: "openrouter-free",
     kSecAttrSynchronizable as String: false]
  }
  static var chatGPT: Bool {
    #if DEBUG && os(iOS) && !MOOT_SMOKE
    let defaults = UserDefaults.standard
    if ProcessInfo.processInfo.arguments.contains("--moot-chatgpt") {
      defaults.set(true, forKey: "useChatGPTForProfiles")
    }
    return defaults.bool(forKey: "useChatGPTForProfiles")
    #else
    false
    #endif
  }
  static func profile(_ handle: String, header: String?) async throws -> Bool {
    guard chatGPT else { throw URLError(.unsupportedURL) }
    let nonce = UUID().uuidString
    let request = URL.cachesDirectory.appending(path: "moot-chatgpt.json")
    let reply = URL.cachesDirectory.appending(path: "moot-reply-\(nonce).json")
    defer { try? FileManager.default.removeItem(at: request); try? FileManager.default.removeItem(at: reply) }
    let payload: [String:Any] = ["nonce":nonce, "handle":handle, "header":header ?? "", "time":Date().timeIntervalSince1970]
    try JSONSerialization.data(withJSONObject:payload).write(to:request, options:[.atomic,.completeFileProtection])
    for _ in 0..<140 {
      try await Task.sleep(for:.milliseconds(250))
      if let bytes = try? Data(contentsOf: reply), bytes.count < 256,
         let obj = try? JSONDecoder().decode([String:String].self, from:bytes), obj["nonce"] == nonce {
        return obj["answer"] == "1"
      }
    }
    throw URLError(.timedOut)
  }
  private static let providerDefaultsKey = "visionProvider"
  private static let modelDefaultsKey = "visionModel"

  static func visionConfig() -> VisionProviderConfig {
    let defaults = UserDefaults.standard
    let provider = defaults.string(forKey: providerDefaultsKey).flatMap(VisionProvider.init(rawValue:)) ?? .openRouter
    let model = defaults.string(forKey: modelDefaultsKey)?.trimmingCharacters(in: .whitespacesAndNewlines)
    let resolvedModel = (model?.isEmpty == false) ? model! : provider.defaultModel
    return VisionProviderConfig(provider: provider, model: resolvedModel)
  }

  static func setVisionConfig(provider: VisionProvider, model: String) {
    let defaults = UserDefaults.standard
    defaults.set(provider.rawValue, forKey: providerDefaultsKey)
    let trimmed = model.trimmingCharacters(in: .whitespacesAndNewlines)
    defaults.set(trimmed.isEmpty ? provider.defaultModel : trimmed, forKey: modelDefaultsKey)
  }

  private static func visionKeyQuery(for provider: VisionProvider) -> [String: Any] {
    if provider == .openRouter { return query }
    return [
      kSecClass as String: kSecClassGenericPassword,
      kSecAttrService as String: "org.mootvoice.mobile.automation",
      kSecAttrAccount as String: "openai-vision",
      kSecAttrSynchronizable as String: false
    ]
  }

  static func readVisionKey() -> String? {
    #if MOOT_SMOKE || targetEnvironment(macCatalyst)
    return nil
    #else
    let cfg = visionConfig()
    var request = visionKeyQuery(for: cfg.provider)
    request[kSecReturnData as String] = true
    var item: CFTypeRef?
    guard SecItemCopyMatching(request as CFDictionary, &item) == errSecSuccess,
          let data = item as? Data else { return nil }
    return String(data: data, encoding: .utf8)
    #endif
  }

  static func storeVisionKey(_ key: String, for provider: VisionProvider) -> Bool {
    let trimmed = key.trimmingCharacters(in: .whitespacesAndNewlines)
    guard provider.isValidAPIKey(trimmed) else { return false }
    #if MOOT_SMOKE || targetEnvironment(macCatalyst)
    return false
    #else
    let base = visionKeyQuery(for: provider)
    var values = base
    values[kSecValueData as String] = Data(trimmed.utf8)
    values[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    let status = SecItemAdd(values as CFDictionary, nil)
    if status == errSecDuplicateItem {
      return SecItemUpdate(base as CFDictionary, [kSecValueData as String: Data(trimmed.utf8)] as CFDictionary) == errSecSuccess
    }
    return status == errSecSuccess
    #endif
  }

  static func disconnectVisionKey(for provider: VisionProvider) {
    #if !MOOT_SMOKE && !targetEnvironment(macCatalyst)
    SecItemDelete(visionKeyQuery(for: provider) as CFDictionary)
    #endif
  }

  static func read() -> String? {
    if chatGPT { return nil }
    #if MOOT_SMOKE || targetEnvironment(macCatalyst)
    return nil
    #else
    var request = query
    request[kSecReturnData as String] = true
    var item: CFTypeRef?
    guard SecItemCopyMatching(request as CFDictionary, &item) == errSecSuccess,
          let data = item as? Data else { return nil }
    return String(data: data, encoding: .utf8)
    #endif
  }
  static func store(_ key: String) -> Bool {
    guard key.hasPrefix("sk-or-"), (24...240).contains(key.utf8.count),
          key.utf8.allSatisfy({ $0 > 32 && $0 < 127 }) else { return false }
    #if MOOT_SMOKE || targetEnvironment(macCatalyst)
    return false
    #else
    var values = query
    values[kSecValueData as String] = Data(key.utf8)
    values[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
    let status = SecItemAdd(values as CFDictionary, nil)
    if status == errSecDuplicateItem {
      return SecItemUpdate(query as CFDictionary, [kSecValueData as String: Data(key.utf8)] as CFDictionary) == errSecSuccess
    }
    return status == errSecSuccess
    #endif
  }
  static func disconnect() {
    #if !MOOT_SMOKE && !targetEnvironment(macCatalyst)
    SecItemDelete(query as CFDictionary)
    #endif
  }

  private final class NoRedirect: NSObject, URLSessionTaskDelegate {
    func urlSession(_ session: URLSession, task: URLSessionTask,
      willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
      completionHandler: @escaping (URLRequest?) -> Void) { completionHandler(nil) }
  }

  static func decide(_ plan: PhonePlan, key: String) async throws -> String {
    guard plan.prompt.count <= 500, Snapshot.canReadAloud(plan.prompt) else { throw URLError(.badURL) }
    var request = URLRequest(url: URL(string: "https://openrouter.ai/api/v1/chat/completions")!)
    request.httpMethod = "POST"
    request.timeoutInterval = 20
    request.setValue("Bearer " + key, forHTTPHeaderField: "Authorization")
    request.setValue("application/json", forHTTPHeaderField: "Content-Type")
    request.httpBody = try JSONSerialization.data(withJSONObject: [
      "model":"openrouter/free", "max_tokens":640,
      "messages":[["role":"user","content":plan.prompt]],
      "reasoning":["effort":"none","exclude":true] as [String:Any]
    ])
    let config = URLSessionConfiguration.ephemeral
    config.urlCache = nil
    config.httpCookieStorage = nil
    config.urlCredentialStorage = nil
    let session = URLSession(configuration: config, delegate: NoRedirect(), delegateQueue: nil)
    defer { session.invalidateAndCancel() }
    let (body, response) = try await session.data(for: request)
    try Task.checkCancellation()
    guard (response as? HTTPURLResponse)?.statusCode == 200, body.count <= 65536,
      let fields = try JSONSerialization.jsonObject(with: body) as? [String:Any],
      let choices = fields["choices"] as? [[String:Any]], choices.count == 1,
      let message = choices.first?["message"] as? [String:Any],
      let value = message["content"] as? String else { throw URLError(.badServerResponse) }
    return value.trimmingCharacters(in: .whitespacesAndNewlines)
  }
}
