# Security Policy

## Reporting a Vulnerability

Please do not open a public issue for security vulnerabilities. Report them privately through GitHub's **Security → Advisories → Report a vulnerability** (Private Vulnerability Reporting) on this repository.

When reporting, please redact any Google account details, Colab tokens, local paths, render logs, or confidential `.blend` scene data.

## Threat Model Notes

- Nimbus binds only to `127.0.0.1` with no authentication; anyone with access to the same macOS account or local machine can reach it.
- Uploaded `.blend` files are opened with `--disable-autoexec` and local macOS preview writes are sandboxed via `sandbox-exec`, but Blender can still read files and access the network. Only open `.blend` files you trust.
- Your `.blend` files are uploaded to your own Google Colab runtime over `google-colab-cli`.
