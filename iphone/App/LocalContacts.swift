import Contacts
import Foundation

enum LocalContacts {
  static func scope() -> Bool? {
    switch CNContactStore.authorizationStatus(for: .contacts) {
    case .authorized: return false
    case .limited: return true
    default: return nil
    }
  }

  static func resolve(_ request: DirectMessage.Request) async throws -> DirectMessage? {
    guard case .draft(let name, _, _) = request else { return nil }
    #if MOOT_SMOKE
      return nil
    #else
      let store = CNContactStore()
      if CNContactStore.authorizationStatus(for: .contacts) == .notDetermined {
        _ = try await store.requestAccess(for: .contacts)
      }
      try Task.checkCancellation()
      guard let limited = scope() else { return nil }
      let keys = [CNContactGivenNameKey, CNContactMiddleNameKey, CNContactFamilyNameKey, CNContactPhoneNumbersKey]
      let fetch = CNContactFetchRequest(keysToFetch: keys as [CNKeyDescriptor])
      var matches = [DirectMessage.Contact]()
      try store.enumerateContacts(with: fetch) { contact, stop in
        if Task.isCancelled { stop.pointee = true; return }
        let candidate = DirectMessage.Contact(given: contact.givenName, middle: contact.middleName,
          family: contact.familyName, phones: contact.phoneNumbers.map { $0.value.stringValue })
        if DirectMessage.matches(candidate, name: name) { matches.append(candidate) }
        if matches.count > 1 { stop.pointee = true }
      }
      try Task.checkCancellation()
      guard scope() == limited else { return nil }
      return DirectMessage.resolve(request, contacts: matches, limited: limited)
    #endif
  }
}
