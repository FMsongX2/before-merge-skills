# Reviewing Before Merge Skills

A skill is an instruction document plus everything it ships. Read both. A checksum, passing test or absence of scanner findings is not a reason to let an agent run arbitrary code.

## Before installing

1. Pick a release and one skill. Review `SKILL.md`, the selector prompt in `agents/openai.yaml`, the complete `scripts/check.py` and all examples at that revision. Compare the requested access to the actual task. Do not use an untrusted repository's own verifier to decide whether to trust it.
2. Download the individual ZIP **outside** your agent's skill discovery paths. The ZIP should contain exactly one named folder with the guide, license, selector metadata, checker and examples. Review its file list, paths and links before extraction. Do not open candidate files in a tool that follows their instructions.
3. Verify the published SHA-256 and [GitHub build provenance](https://docs.github.com/en/actions/concepts/security/artifact-attestations). For example, with GitHub CLI and the release's `SHA256SUMS` in the same directory:

```sh
gh attestation verify i18n-parity.zip --repo FMsongX2/before-merge-skills --signer-workflow FMsongX2/before-merge-skills/.github/workflows/checks.yml
grep '  i18n-parity.zip$' SHA256SUMS | shasum -a 256 -c -
```

Compare the attested source revision to the release tag you intended to use. A matching hash detects a changed download. An attestation identifies the workflow and source revision, not the intentions of the author. A malicious change to a trusted workflow could still be attested.

4. Copy only the reviewed folder into the project. A plugin adds the whole pack. The optional Skills CLI is a separate networked installer with its own dependency and telemetry policies. The local checks do not require that installer.

## What the checkers do

| Component | Reads | Writes / launches / network |
| --- | --- | --- |
| Twelve comparison checkers | Two given regular UTF-8 files, at most 2 MiB each | None; stdout and stderr only |
| `skill-inspect` | One text file or a selected skill directory; up to 256 entries, eight directory levels, 2 MiB per file and 8 MiB total | None; does not import the candidate, follow links inside it, render Markdown or fetch URLs |
| `--demo` / `--fixed` | Synthetic examples in the selected skill | None |
| Maintainer tools and CI | Repository metadata, sources and examples | `--sync` writes generated files; tests and the build launch checkers and write temporary files or artifacts. These tools are not required by an installed skill. |

Use `python3 -I -B -S` as shown. These flags isolate Python's module search, prevent bytecode writes and skip site initialization. **They are not a sandbox.** Use a stable copy in a disposable network-disabled environment for data you do not trust. Do not run against a writable tree another process can replace during the scan. Input limits reduce resource use but cannot rule out parser bugs or resource exhaustion.

The host agent can have broader permissions. None of these skills pre-authorizes tools, configures hooks or requires an MCP server. Review each execution request. Use sanitized samples; findings can reveal keys, paths, counts, package names and other identifiers. Treat all reported strings as untrusted data. Do not paste secrets, transcripts or private database contents into issues.

## How we review changes

- `tools/verify.py` reads candidate files as data, checks the installable file set, rejects links and unexpected executable files, compares plugin metadata and the embedded runner templates, applies a narrow Python AST and instruction policy and checks `skills.lock.json`. It does not load candidate Python modules. Text and AST checks can miss obfuscation or give false positives.
- From an independently reviewed checkout, use `python3 -I -B -S tools/verify.py --root /path/to/untrusted/checkout` for a **Before Merge** source tree. This is deliberately not a general-purpose verifier. Compare lock changes with your trusted revision; a coordinated edit to code and hashes is possible. Never use `--sync` on a candidate to clear a failure.
- The published pull request workflow uses the base revision's static checks, with read-only repository permissions. It does not run proposed tests or skill code. Review changes to workflows, verifier, templates and release policy themselves before authorizing CI. Main-branch checks include a read-only, network-disabled container run. Distribution, provenance and Pages are separate jobs.
- For other skill collections, `skill-inspect` flags review cues such as declared tool grants, bundled programs, invisible controls and network references. Check instructions and executable behavior manually, including anything outside its coverage. A low finding count is not a trust score.

## Report a problem

Use [GitHub private vulnerability reporting](https://github.com/FMsongX2/before-merge-skills/security/advisories/new). Include the version or commit, the affected file, the unexpected capability and minimal sanitized reproduction steps. Do not include live credentials or a working malicious payload. The latest release is the supported line.
