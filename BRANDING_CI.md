# G-YS branding release workflow

The `Build, sign, and release G-YS APK` workflow runs on pushes to `main` or
`master`, and can also be started with `workflow_dispatch`. It follows the
repository's release build: `cargo entiny setup --ci`, external-engine host
preparation with `cargo entiny prepare-host --apply --fetch`, then
`:TMessagesProj_App:assembleRelease` from `worktree/`. It does not use
`cargo entiny build-apk`, which requires a separately seeded `out/b/` staging
checkout that GitHub Actions does not create.

Add these GitHub Actions repository secrets before enabling the release workflow:

| Secret | Purpose |
| --- | --- |
| `KEYSTORE_BASE64` | Base64-encoded Android signing keystore |
| `RELEASE_KEY_ALIAS` | Alias of the release key in the keystore |
| `RELEASE_STORE_PASSWORD` | Keystore password |
| `RELEASE_KEY_PASSWORD` | Private-key password |
| `GOOGLE_SERVICES_JSON` | Google Services configuration required by the existing Android release build |
| `API_ID` | Optional; not read by the current build pipeline |
| `API_HASH` | Optional; not read by the current build pipeline |

`API_ID` and `API_HASH` are not consumed by the inspected `cargo entiny`,
Gradle, or current Android release workflow, so they are not required by this
pipeline. Add them only if application build code is changed to read them.

`tools/rebrand.py` can be run after `cargo entiny setup` to reapply the display
name, launcher icon, and green palette to `src/` templates and the generated
`worktree/`. It downloads the configured icon over HTTPS, verifies it with
ImageMagick, preserves adaptive-icon XML definitions, and may be run repeatedly.
