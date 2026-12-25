# G-YS branding and release workflow

The workflow runs on pushes to `main` or `master` and through
`workflow_dispatch`. It explicitly accepts Android SDK licenses with
`sdkmanager` before installing the required SDK packages; it does not depend on
the interactive `setup-android` license step.

Configure these Actions repository secrets:

| Secret | Purpose |
| --- | --- |
| `KEYSTORE_BASE64` | Base64-encoded Android signing keystore |
| `RELEASE_KEY_ALIAS` | Signing key alias; expected value is `my-key` |
| `RELEASE_STORE_PASSWORD` | Keystore password |
| `RELEASE_KEY_PASSWORD` | Private-key password |
| `API_ID` | Telegram API application ID, forwarded as `API_ID` and `TELEGRAM_APP_ID` |
| `API_HASH` | Telegram API application hash, forwarded as `API_HASH` and `TELEGRAM_APP_HASH` |
| `GOOGLE_SERVICES_JSON` | Google Services configuration required by this repository's Android release build |

The workflow checks these values without printing them and validates the
keystore alias before signing. GitHub does not expose secret values for
inspection, so missing secrets are reported by the workflow at runtime.

Build steps follow this repository's documented CI path: clone
`entinyGram/engine` into `engine/`, run `cargo entiny setup --ci`, prepare the
external host with `cargo entiny prepare-host --apply --fetch`, then run
`:TMessagesProj_App:assembleRelease` from `worktree/`. The wrapper command
`cargo entiny build-apk --abi arm64-v8a` is not used in CI because it requires
a pre-seeded `out/b/` staging checkout that this workflow does not create.

`.github/scripts/rebrand.py` safely updates user-facing names, the requested
blue accent values, launcher/adaptive icon PNG density variants, and source
templates. It runs after setup and again after host preparation; the second
pass covers resources added by the external host overlay. Adaptive icon XML is
preserved and validated.
