import Foundation
import Security

enum KeychainStore {
    private static let service = "com.alfredchow.microlearn"
    private static let tokenAccount = "access_token"
    private static let userAccount = "cached_user"
    private static let lock = NSLock()
    private static var memoryToken: String?
    private static var memoryUser: UserProfile?

    static func saveAccessToken(_ token: String) {
        lock.lock()
        memoryToken = token
        lock.unlock()
        save(account: tokenAccount, data: Data(token.utf8))
    }

    static func readAccessToken() -> String? {
        lock.lock()
        let cached = memoryToken
        lock.unlock()
        if let cached, !cached.isEmpty {
            return cached
        }
        guard let data = read(account: tokenAccount) else { return nil }
        let token = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let token, !token.isEmpty else { return nil }
        lock.lock()
        memoryToken = token
        lock.unlock()
        return token
    }

    static func deleteAccessToken() {
        lock.lock()
        memoryToken = nil
        memoryUser = nil
        lock.unlock()
        delete(account: tokenAccount)
        delete(account: userAccount)
    }

    static func saveCachedUser(_ user: UserProfile) {
        lock.lock()
        memoryUser = user
        lock.unlock()
        guard let data = try? JSONEncoder().encode(user) else { return }
        save(account: userAccount, data: data)
    }

    static func readCachedUser() -> UserProfile? {
        lock.lock()
        let cached = memoryUser
        lock.unlock()
        if let cached {
            return cached
        }
        guard let data = read(account: userAccount) else { return nil }
        let user = try? JSONDecoder().decode(UserProfile.self, from: data)
        if let user {
            lock.lock()
            memoryUser = user
            lock.unlock()
        }
        return user
    }

    static func deleteCachedUser() {
        lock.lock()
        memoryUser = nil
        lock.unlock()
        delete(account: userAccount)
    }

    private static func save(account: String, data: Data) {
        delete(account: account)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecValueData as String: data,
            kSecAttrAccessible as String: kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly,
        ]
        let status = SecItemAdd(query as CFDictionary, nil)
        if status == errSecDuplicateItem {
            let updateQuery: [String: Any] = [
                kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: service,
                kSecAttrAccount as String: account,
            ]
            SecItemUpdate(updateQuery as CFDictionary, [kSecValueData as String: data] as CFDictionary)
        }
    }

    private static func read(account: String) -> Data? {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecReturnData as String: true,
            kSecMatchLimit as String: kSecMatchLimitOne,
        ]
        var item: CFTypeRef?
        let status = SecItemCopyMatching(query as CFDictionary, &item)
        guard status == errSecSuccess, let data = item as? Data else {
            return nil
        }
        return data
    }

    private static func delete(account: String) {
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
        ]
        SecItemDelete(query as CFDictionary)
    }
}
