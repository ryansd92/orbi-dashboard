// Fixed-entry IPC helper. No enumeration or caller-selected item/keychain queries.
import Foundation
import Security
import Darwin

let service = "local.orbi-observer.router"
let account = "admin"
let label = "Orbi Observer — router admin password"

func stop(_ code: Int32, _ message: String) -> Never {
    FileHandle.standardError.write(Data((message + "\n").utf8))
    exit(code)
}

func checked(_ status: OSStatus) {
    if status == errSecSuccess { return }
    switch status {
    case errSecItemNotFound: stop(20, "keychain_item_missing")
    case errSecInteractionNotAllowed, errSecAuthFailed: stop(21, "keychain_locked_or_access_denied")
    case errSecDuplicateItem: stop(22, "keychain_item_exists")
    default: stop(23, "keychain_operation_failed")
    }
}

func isPipe(_ descriptor: Int32) -> Bool {
    var value = stat()
    return fstat(descriptor, &value) == 0 && (value.st_mode & S_IFMT) == S_IFIFO
}

guard CommandLine.arguments.count == 2 else { stop(2, "invalid_command") }
let command = CommandLine.arguments[1]
#if ORBI_PROVISIONER
guard ["store", "replace"].contains(command) else { stop(2, "unsupported_command") }
#else
guard ["check", "read", "authorize"].contains(command) else { stop(2, "unsupported_command") }
if command == "authorize" && isatty(STDIN_FILENO) == 0 {
    stop(2, "authorization_requires_local_terminal")
}
#endif
// Secret material crosses anonymous pipes only, never a terminal or regular file.
if command == "read" && !isPipe(STDOUT_FILENO) { stop(2, "secret_output_requires_pipe") }
if ["store", "replace"].contains(command) && !isPipe(STDIN_FILENO) { stop(2, "secret_input_requires_pipe") }

// Routine collection must fail closed, not leave a GUI approval prompt waiting.
#if ORBI_PROVISIONER
// Only the explicitly run, local setup tool may request the user's approval.
checked(SecKeychainSetUserInteractionAllowed(true))
#else
// Explicit attended setup can approve this reader's code identity for this item.
// Routine read/check operations must never display a prompt.
checked(SecKeychainSetUserInteractionAllowed(command == "authorize"))
#endif
var keychain: SecKeychain?
let path = NSHomeDirectory() + "/Library/Keychains/login.keychain-db"
checked(SecKeychainOpen(path, &keychain))
guard let keychain else { stop(23, "keychain_unavailable") }
let query: [String: Any] = [
    kSecClass as String: kSecClassGenericPassword,
    kSecAttrService as String: service,
    kSecAttrAccount as String: account,
    kSecMatchSearchList as String: [keychain],
]

#if ORBI_PROVISIONER
do {
    var secret = Data()
    while secret.count <= 8192 {
        let chunk = FileHandle.standardInput.readData(ofLength: 8193 - secret.count)
        if chunk.isEmpty { break }
        secret.append(chunk)
    }
    defer { secret.resetBytes(in: 0..<secret.count) }
    guard !secret.isEmpty, secret.count <= 8192,
          let text = String(data: secret, encoding: .utf8), !text.contains("\0") else {
        stop(2, "invalid_secret_input")
    }
    if command == "replace" {
        // Explicit rotation updates only the value, never broadens the existing ACL.
        checked(SecItemUpdate(query as CFDictionary, [kSecValueData as String: secret] as CFDictionary))
    } else {
        var access: SecAccess?
        var trustedApplication: SecTrustedApplication?
        guard let executable = Bundle.main.executableURL?.deletingLastPathComponent().appendingPathComponent("orbi-keychain").resolvingSymlinksInPath().path else {
            stop(23, "keychain_helper_identity_unavailable")
        }
        checked(SecTrustedApplicationCreateFromPath(executable, &trustedApplication))
        guard let trustedApplication else { stop(23, "keychain_acl_failed") }
        // Start with no trusted applications; grant the separate reader DECRYPT only.
        checked(SecAccessCreate(label as CFString, [] as CFArray, &access))
        guard let access else { stop(23, "keychain_acl_failed") }
        var entries: CFArray?
        checked(SecAccessCopyACLList(access, &entries))
        guard let entries = entries as? [SecACL] else { stop(23, "keychain_acl_failed") }
        var configuredRead = false
        for entry in entries {
            let authorizations = SecACLCopyAuthorizations(entry) as? [String] ?? []
            if authorizations.contains(kSecACLAuthorizationChangeACL as String) {
                // Retain the owner ACL; changes require the user's authorization.
                continue
            }
            if authorizations.contains(kSecACLAuthorizationDecrypt as String) {
                var applications: CFArray?
                var description: CFString?
                var prompt = SecKeychainPromptSelector()
                checked(SecACLCopyContents(entry, &applications, &description, &prompt))
                checked(SecACLSetContents(entry, [trustedApplication] as CFArray, label as CFString, prompt))
                checked(SecACLUpdateAuthorizations(entry, [kSecACLAuthorizationDecrypt] as CFArray))
                configuredRead = true
            } else {
                checked(SecACLRemove(entry))
            }
        }
        guard configuredRead else { stop(23, "keychain_read_acl_missing") }
        let item: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrAccount as String: account,
            kSecAttrLabel as String: label,
            kSecValueData as String: secret,
            kSecAttrAccess as String: access,
            kSecUseKeychain as String: keychain,
        ]
        checked(SecItemAdd(item as CFDictionary, nil))
    }
    print("Router credential stored in the dedicated Orbi Keychain item.")
}
#else
do {
    if command != "authorize" {
        var state = SecKeychainStatus()
        checked(SecKeychainGetStatus(keychain, &state))
        if state & UInt32(kSecUnlockStateStatus) == 0 {
            stop(24, "keychain_locked")
        }
    }
    var request = query
    request[kSecReturnData as String] = true
    request[kSecMatchLimit as String] = kSecMatchLimitOne
    var result: CFTypeRef?
    let status = SecItemCopyMatching(request as CFDictionary, &result)
    if status == errSecInteractionNotAllowed || status == errSecAuthFailed {
        stop(25, "keychain_reader_authorization_required")
    }
    if status == errSecUserCanceled { stop(26, "keychain_authorization_cancelled") }
    checked(status)
    guard var data = result as? Data, !data.isEmpty, data.count <= 8192 else { stop(23, "invalid_keychain_value") }
    defer { data.resetBytes(in: 0..<data.count) }
    if command == "read" {
        FileHandle.standardOutput.write(data)
    } else {
        print("Orbi Keychain credential is readable by the dedicated helper.")
    }
}
#endif
