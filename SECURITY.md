# Security policy

## Reporting a problem

Please **do not open a public issue** for a security problem. Use GitHub's private reporting instead: open the
repository's **Security** tab and choose **Report a vulnerability**.

Report issues such as:

- scripts in `rustkit/`, `tools/`, or `release/` that execute untrusted input, write outside their target directory,
  or bypass SHA-256 / signature verification;
- `tools/check_public.py` missing a secret, token, private key, or metadata pattern it should catch;
- **private data or game files accidentally committed to the repository** (names, emails, hostnames, IPs, tokens, or
  extracted game assets) so they can be purged discreetly;
- unsafe guidance in realm/gateway/dev-menu templates that could weaken fail-closed authorization.

## Supported versions

Only the latest commit on `main` is supported.

## Scope

- Security issues in `5andr0`'s `d2r-engine`, `d2r-client`, `d2-server`, `d2-gateway`, `d2-proto`, or
  `d2r-mod-launcher` belong to their respective maintainers.
- Exploits, cheating, or bypassing Battle.net / third-party realm protections are out of scope.

## For users

- Never disable SHA-256 or signature verification in release or launcher verification scripts.
- Keep signing credentials, gateway PKI keys, database passwords, and API tokens outside git repositories and never
  paste secrets into agent chat.
- Keep `dev-menu` and debug slash commands disabled by default on public realms; gate them strictly to local single-player
  or an explicit server-side allowlist.
