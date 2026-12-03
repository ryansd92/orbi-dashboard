# macOS Keychain setup

Use your existing Mac account. The router password lives in one login-Keychain item. Its access list grants password-read access to a dedicated native reader. No access is requested for other entries.

## Provision locally

From this checkout, in your own terminal:

```bash
make mac-build
.venv/bin/orbi keychain-provision
.venv/bin/orbi credential-authorize
.venv/bin/orbi credential-check
.venv/bin/orbi trust-certificate
```

Enter the router password at the hidden prompt. The router username defaults to `admin`. A macOS authorization prompt may appear during attended provisioning; approve only the Orbi setup operation. Never choose “allow all applications.” For the certificate prompt, copy the router’s SHA-256 leaf-certificate fingerprint from your working Firefox session; see [Router TLS](../README.md#router-tls).

The setup command sends the password through a private pipe, never command-line arguments or environment variables. It atomically saves `config.local.toml` with mode `0600`, preserving supported settings and removing any old file password:

```toml
username = "admin"
password_source = "keychain"
password = ""
```

Existing comments are regenerated. Temporary runtime database overrides are not written to the file. The API and frontend never receive the password. Dashboard startup, nickname editing and demo mode do not read Keychain.

## The one entry and its access

- Service: `local.orbi-observer.router`.
- Account: `admin`.
- Label: `Orbi Observer — router admin password`.
- Location: your `~/Library/Keychains/login.keychain-db`.
- Authorized reader: this checkout’s `.local/bin/orbi-keychain`.

The reader has fixed `read`, `check` and attended `authorize` operations, no item selectors, and no enumeration or mutation code. Its ACL grant is limited to decrypting this item. Creation and rotation use the separate `.local/bin/orbi-keychain-provision` executable. The Python interpreter, browser, shell and `/usr/bin/security` are not added to the item's trusted applications. No Keychain search lists or other items are changed. This describes this entry’s access controls; it does not alter existing permissions on unrelated entries.

The helper is ad-hoc signed locally. An unchanged build preserves its identity. Moving or rebuilding it can require local reauthorization for this entry in Keychain Access. Only the explicit `credential-authorize` command allows a macOS approval prompt and requires terminal stdin. It returns status only, then checks a separate noninteractive process. Background reads disable interactive prompts and fail with a safe error if access is denied or the login Keychain is locked. The service does not store your Mac login password or unlock Keychain for you.

The collector reads the password once per SOAP/HTTP session. The optional Firefox adapter reads it for its own isolated session. No plaintext fallback is allowed when Keychain is selected. Secret output is accepted only over a pipe; use `credential-check` for diagnosis, never pipe the helper's internal `read` output into a display or file.

## Run and rotate

After certificate setup:

```bash
.venv/bin/orbi collect --once
.venv/bin/orbi capabilities
make dev
```

The small initial pass attempts only router information and attached devices. Actual SOAP support still needs comparison with the admin UI. For unattended operation, follow the [launchd instructions](../README.md#macos-launchd) after a stable live pass. These user agents need your login session, an unlocked login Keychain and an awake Mac.

To rotate only the Orbi password:

```bash
.venv/bin/orbi keychain-provision --replace
.venv/bin/orbi credential-check
```

Rotation preserves the existing ACL. Initial provisioning refuses to overwrite an existing entry. If storage succeeds but the config write fails, fix the local file issue and rerun with `--replace`.

| Error | Next step |
| --- | --- |
| `keychain_helper_missing` | Run `make keychain`. |
| `keychain_item_missing` | Run `orbi keychain-provision` in your terminal. |
| `keychain_locked` | Unlock your login Keychain in Keychain Access. |
| `keychain_reader_authorization_required` | Run `.venv/bin/orbi credential-authorize` in your own terminal. |
| `keychain_authorization_cancelled` | Approval was cancelled; rerun `credential-authorize` when ready. |
| `keychain_locked_or_access_denied` | Legacy helper/provisioning error; check the login Keychain and reader approval. |
| `keychain_item_exists` | Use `--replace` only when updating the existing password. |
| `keychain_helper_permissions` | The helper must be owned by you and not group/world writable. |
| `keychain_unavailable` | Helper startup failed or timed out. |
| `certificate_pin_mismatch` | Check the router certificate in Firefox before replacing the saved pin. |
| `connection_failed` | Connection failed before an authenticated response; check access from the process running the collector. |
| `tls_failed` | TLS negotiation failed; router compatibility still needs investigation. |

## Verification status

Both native executables compile and are signed. Tests cover IPC, safe failures, separate reader/provisioner commands, config preservation, no plaintext fallback and no API credential access. The runtime reader does not link Keychain add/update operations. The user has provisioned the real Orbi entry. A read-only inspection of this entry’s access metadata confirmed an unlocked login Keychain and the correct reader path, but a code-signing partition list containing only the provisioner’s identity. Reader authorization, actual background reads, rotation and router authentication remain unverified until the user completes the macOS approval. The SDK marks these local-Keychain ACL APIs deprecated; they are supported by the tested build environment, but future compatibility is not established.

References: [Apple: per-item access control lists](https://developer.apple.com/documentation/security/access-control-lists), [Apple: SecAccessCreate](https://developer.apple.com/documentation/security/secaccesscreate(_:_:_:)).

## If the initial credential check was denied

Run `.venv/bin/orbi credential-authorize` from your own terminal. In the macOS dialog, approve **orbi-keychain** for **Orbi Observer — router admin password**. If offered, choose **Always Allow** for that application and item. Any password requested by macOS here is your **Mac login/Keychain password**, not the router password; enter it only in the system dialog. Approval does not authorize all applications or other entries. The command reports success only after a second, noninteractive check succeeds.

The original setup missed macOS's additional code-signing partition check: an ad-hoc signed provisioner and reader have different identities. The stored item's partition list initially contained only the provisioner. Explicit reader approval lets macOS extend this item's list. A rebuilt reader can need this approval again. The command does not replace the router password or directly rewrite the ACL. See [Apple's partition validation implementation](https://github.com/apple-oss-distributions/Security/blob/main/securityd/src/acls.cpp).

## Separate log-encryption key

The log reader uses its own fixed item (`local.orbi-observer.log-encryption`, account `logs-v1`) and separate native binaries: `orbi-log-keychain` (read/check/authorize only) and `orbi-log-keychain-provision` (create only). Its source is `native/OrbiLogKeychain.swift`. Building this pair does not rebuild or change the existing router-password reader's code identity or ACL.

Run `.venv/bin/python scripts/build_log_keychain.py`, then `.venv/bin/orbi logs-setup` in your own terminal with the collector stopped. The generated 256-bit random key crosses only anonymous pipes. It is not printed, stored in TOML, or passed on the command line. macOS may require authorization of the separate reader: choose Always Allow for this specific item if offered. The routine service fails without prompting if the item is inaccessible; a running collector retains an already-read key in memory. Setup verifies noninteractive access before enabling logs. No automatic replacement or rotation is offered. Keep this Keychain item with your secure recovery plan; losing it makes encrypted history unreadable.

This preserves the original per-item Keychain model: the helper has no arbitrary selector or enumeration interface, and the reader is granted decrypt access only. It does not isolate the dashboard from every other process already running as the same macOS user; a compromised authorized process or exposed browser can still reveal decrypted data. Log encryption protects copied database/WAL files, while other dashboard data and the selected log metadata remain plaintext.
