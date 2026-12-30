# Examples

Generate an original sample PDF (no third-party assets) and check it:

```bash
python examples/make_sample_pdf.py sample.pdf
printguard check --profile coloring-book sample.pdf
printguard check --profile coloring-book --format json sample.pdf
printguard check --profile coloring-book --format html -o report.html sample.pdf
```

Check a whole folder (batch mode), failing CI on warnings too:

```bash
printguard check --profile interior-bw --recursive --strict-warnings ./books/
```

Use a custom profile and an explicit trim size:

```bash
printguard check --profile examples/custom-profile.json book.pdf
printguard check --profile cover --trim 17.5x11.25 cover.pdf
```

Exit codes: `0` pass, `1` check errors, `2` usage/input error.
