# Security Policy

## Supported versions

Only the latest release receives security fixes while the project is pre-1.0.

## Reporting a vulnerability

Please report vulnerabilities privately via GitHub Security Advisories
("Report a vulnerability" on the Security tab) instead of opening a public
issue. Include a minimal reproduction — ideally a small generated PDF, never
a copyrighted book file. We aim to acknowledge reports within 7 days.

## Security model

PrintGuard is designed to inspect untrusted PDFs safely:

- Files are parsed locally with pypdf; nothing is uploaded anywhere.
- JavaScript, embedded actions, and other active PDF content are never executed.
- Configurable limits (`--max-file-size-mb`, `--max-pages`) plus internal
  budgets for content operations and font/image inventory bound resource
  use; they are cooperative limits, not a hard sandbox, and parsing a
  crafted file can still consume substantial memory.
- Reports contain base file names only, not full local paths, and HTML output
  escapes all interpolated values.
- PDF passwords are read from an environment variable, never from CLI
  arguments (which leak into shell history and process listings).

Note: parsing any complex file format carries residual risk. Keep pypdf
up to date, and run PrintGuard in a sandbox/CI container for bulk checks of
files from untrusted sources.
