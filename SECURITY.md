# Security Policy

## Supported versions

Only the latest release receives security fixes while the project is pre-1.0.

## Reporting a vulnerability

Please report vulnerabilities privately via GitHub Security Advisories
("Report a vulnerability" on the Security tab) instead of opening a public
issue. Include a minimal reproduction — ideally a small generated PDF, never
a copyrighted book file. We aim to acknowledge reports within 7 days.

## Security model

PrintGuard is a local parser, not a hardened sandbox. Treat untrusted PDFs
as potentially dangerous and isolate processing from sensitive files:

- Files are parsed locally with pypdf; nothing is uploaded anywhere.
- JavaScript, embedded actions, and other active PDF content are never executed.
- Configurable limits (`--max-file-size-mb`, `--max-pages`) plus internal
  budgets for content operations and font/image inventory bound resource
  use; they are cooperative limits, not a hard sandbox, and parsing a
  crafted file can still consume substantial memory.
- Reports use base file names for the input and escape HTML output. Review
  reports before sharing them: fonts, metadata and other diagnostic content
  may contain sensitive information.
- Prefer Python 3.11 or newer. Python 3.9 and 3.10 are end-of-life;
  compatibility testing is not a promise of security support.
- Review current pypdf advisories before processing untrusted documents.
  A minimum dependency version is not proof that all vulnerabilities are fixed.
- PDF passwords are read from an environment variable, never from CLI
  arguments (which leak into shell history and process listings).

Note: parsing any complex file format carries residual risk. Keep pypdf
up to date, and run PrintGuard in a sandbox/CI container for bulk checks of
files from untrusted sources.


Document-feature findings are advisory indicators, not a malware verdict.
An incomplete scan is reported explicitly. Keep untrusted input processing
isolated, and do not open or execute reported attachments/actions.


The optional visual renderer runs in a subprocess with a timeout and bounded
raster/page budgets. These are resource controls, not a security sandbox or a
hard memory limit. Keep PDFium/Pillow updated and use OS-level isolation for
untrusted PDFs. No document or rendered image is sent to a service.
