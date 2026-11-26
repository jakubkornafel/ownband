# Security policy

## Reporting a vulnerability

Please report security issues privately through GitHub's
[private vulnerability reporting](https://github.com/jakubkornafel/ownband/security/advisories/new). Do not open a
public issue. We aim to acknowledge reports within 7 days.

Include the version or commit, steps to reproduce and the impact you expect. **Do not include real health
data**; use the synthetic sample.

## Scope and threat model

- `ownband serve` has no authentication and binds to `127.0.0.1` by default. Exposing it to the internet is
  unsupported; issues that require public exposure are out of scope unless the default configuration is
  affected.
- In scope: path traversal or file disclosure from the server, injection through exported data into the
  dashboard (XSS), leaking data to third parties beyond the configured Coach provider, unsafe handling of
  Bluetooth input, secrets written to logs or the repository.
- The server checks `Host` against an allowlist (localhost + `OWNBAND_ALLOWED_HOSTS`), rejects cross-origin
  requests and requires JSON for the chat endpoint, so a web page opened on the same machine cannot use it.
- API keys belong in `~/.config/ownband/env` (`chmod 600`) or the environment, never in the repository.

## Supported versions

Only the latest release on `main` receives fixes.
