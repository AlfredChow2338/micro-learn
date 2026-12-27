import Foundation
import Security

enum KeychainStore {
    private static let service = "com.alfredchow.microlearn"
    private static let tokenAccount = "access_token"
    private static let userAccount = "cached_user"

    static func saveAccessToken(_ token: String) {
        save(account: tokenAccount, data: Data(token.utf8))
    }

    static func readAccessToken() -> String? {
        guard let data = read(account: tokenAccount) else { return nil }
        let token = String(data: data, encoding: .utf8)?.trimmingCharacters(in: .whitespacesAndNewlines)
        return (token?.isEmpty == false) ? token : nil
    }

    static func deleteAccessToken() {
        delete(account: tokenAccount)
        deleteCachedUser()
    }

    static func saveCachedUser(_ user: UserProfile) {
        guard let data = try? JSONEncoder().encode(user) else { return }
        save(account: userAccount, data: data)
    }

    static func readCachedUser() -> UserProfile? {
        guard let data = read(account: userAccount) else { return nil }
        return try? JSONDecoder().decode(UserProfile.self, from: data)
    }

    static func deleteCachedUser() {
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
        SecItemAdd(query as CFDictionary, nil)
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
