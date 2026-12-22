<p align="center"><img width="68" height="68" src="site/mark.svg" alt=""></p>
<h1 align="center">Before Merge Skills</h1>
<p align="center"><strong>13 read-only agent skills for Claude Code and Codex.</strong><br>Every skill includes a local Python check, a change worth reviewing, and a corrected example.</p>
<p align="center"><a href="https://fmsongx2.github.io/before-merge-skills/"><strong>Browse real examples</strong></a> · <a href="#install">Install</a> · <a href="SECURITY.md">Review permissions</a> · <a href="https://github.com/FMsongX2/before-merge-skills/releases">Download ZIPs</a> · <a href="README.ko.md">한국어</a></p>
<p align="center"><a href="https://github.com/FMsongX2/before-merge-skills/actions/workflows/checks.yml"><img alt="Skill checks" src="https://github.com/FMsongX2/before-merge-skills/actions/workflows/checks.yml/badge.svg?branch=main"></a> <a href="https://agentskills.io/specification"><img alt="Agent Skills format" src="https://img.shields.io/badge/Agent_Skills-SKILL.md-385be2"></a> <a href="LICENSE"><img alt="MIT license" src="https://img.shields.io/badge/license-MIT-136447"></a></p>

A translation can be valid JSON and still break checkout. A test run can turn green because a test disappeared. A package can build while dropping its `require` entry point.

These skills give an agent a way to check the files first. A small program reports **where the evidence changed**. The guide explains what that could mean for a caller, what to check next, and where the program cannot tell. You can run the exact same check without an agent, a model API key or a network connection.

<a href="https://fmsongx2.github.io/before-merge-skills/#i18n-parity"><img src="site/preview.png" alt="Locale parity example. A translation drops a key, changes two placeholders and replaces a string with null."></a>

## Try one without installing a skill

You need Git and Python 3.11+. No `pip install`. Inspect the [checker](skills/i18n-parity/scripts/check.py) and [guide](skills/i18n-parity/SKILL.md) before running code from a repository.

```sh
git clone --depth 1 --branch v1.0.0 https://github.com/FMsongX2/before-merge-skills.git
cd before-merge-skills
python3 -I -B -S tools/verify.py
python3 -I -B -S skills/i18n-parity/scripts/check.py --demo
```

The demo intentionally exits **1**. The source has `Orders for {name}` but the translation expects `{user}`. The caller still supplies `name`. The report identifies that mismatch without printing either message:

```text
REVIEW  i18n-parity
  placeholder-changed  /orders/range  Interpolation names, indices or occurrence counts differ.
  missing-key  /orders/retry  Source entry is absent; lookup may fall back or fail.
  placeholder-changed  /orders/title  Interpolation names, indices or occurrence counts differ.
  type-changed  /orders/total  Expected string but found null.
```

```sh
python3 -I -B -S skills/i18n-parity/scripts/check.py --fixed --json
# {"skill": "i18n-parity", "status": "pass", "findings": [], "omitted": 0}
```

For your files, replace `--fixed` with `en.json es.json`. The first file is the reference. Add `--json` for automation. Exit **0** means no finding within the supported scope; **1** means review, including some improvements or ambiguous changes; **2** means invalid, unreadable or unsupported input. A pass is not a release approval.

## Pick a skill

Each folder stands alone. Follow the skill name for its exact input contract and limitations, or open an example to compare both versions. The gallery displays recorded checker results, not fabricated agent conversations.

| Skill | Question it helps answer | Example |
| --- | --- | --- |
| [skill-inspect](skills/skill-inspect/SKILL.md) | What does an unpacked skill ask to run, access or hide? | [Tool grants](https://fmsongx2.github.io/before-merge-skills/#skill-inspect) |
| [openapi-breaks](skills/openapi-breaks/SKILL.md) | Which existing requests can now fail? Which success responses disappeared? | [Orders API](https://fmsongx2.github.io/before-merge-skills/#openapi-breaks) |
| [python-api-diff](skills/python-api-diff/SKILL.md) | Will old positional, keyword or async callers still work? | [Constructor and methods](https://fmsongx2.github.io/before-merge-skills/#python-api-diff) |
| [json-shape](skills/json-shape/SKILL.md) | Is a nested value missing, explicitly null or a new type? | [Inventory batch](https://fmsongx2.github.io/before-merge-skills/#json-shape) |
| [csv-drift](skills/csv-drift/SKILL.md) | Did columns move or identifiers lose leading zeros? | [Store export](https://fmsongx2.github.io/before-merge-skills/#csv-drift) |
| [env-parity](skills/env-parity/SKILL.md) | Which template keys are missing, duplicated or empty? | [Worker settings](https://fmsongx2.github.io/before-merge-skills/#env-parity) |
| [i18n-parity](skills/i18n-parity/SKILL.md) | Can the translation use the same interpolation arguments? | [Order messages](https://fmsongx2.github.io/before-merge-skills/#i18n-parity) |
| [dependency-diff](skills/dependency-diff/SKILL.md) | Did runtime dependencies, peer constraints or install hooks change? | [Package upgrade](https://fmsongx2.github.io/before-merge-skills/#dependency-diff) |
| [npm-exports](skills/npm-exports/SKILL.md) | Which import, require or type entry points lost a target? | [Export map](https://fmsongx2.github.io/before-merge-skills/#npm-exports) |
| [junit-diff](skills/junit-diff/SKILL.md) | Did tests vanish, start failing, recover or require a retry? | [Test suite](https://fmsongx2.github.io/before-merge-skills/#junit-diff) |
| [benchmark-diff](skills/benchmark-diff/SKILL.md) | Is a change in median elapsed time larger than the noise margin? | [Repeated timings](https://fmsongx2.github.io/before-merge-skills/#benchmark-diff) |
| [bundle-budget](skills/bundle-budget/SKILL.md) | Did an asset or the whole build exceed its byte budget? | [Editor split](https://fmsongx2.github.io/before-merge-skills/#bundle-budget) |
| [sitemap-diff](skills/sitemap-diff/SKILL.md) | Which public paths disappeared or moved to another host? | [Documentation routes](https://fmsongx2.github.io/before-merge-skills/#sitemap-diff) |

## Install

**Prefer a single skill.** Review the folder first. Copy it, including `scripts/`, `examples/` and `agents/`, into your project's `.claude/skills/` or `.agents/skills/`. Do not overwrite an existing skill. Restart the agent or start a new session.

Alternatively, the [Skills CLI](https://github.com/vercel-labs/skills) uses Node.js 22.20+ and network access. This command targets the current project and both agents:

```sh
npx skills@1.12.1 add FMsongX2/before-merge-skills@v1.0.0 --skill i18n-parity -a claude-code -a codex
```

Invoke it in [Claude Code](https://code.claude.com/docs/en/skills) with `/i18n-parity` or [Codex](https://learn.chatgpt.com/docs/build-skills) with `$i18n-parity`. For example:

> Use $i18n-parity to compare `locales/en.json` against `locales/es.json`. Which messages no longer accept the same arguments? Report the key paths. Don't edit the files.

<details>
<summary>Install the whole collection as a native plugin</summary>

From the **parent** of the reviewed checkout, register that local directory. Plugin installs make the whole collection available, not just one skill. Do not install both copies in the same scope.

**Claude Code**

```sh
claude plugin marketplace add ./before-merge-skills
claude plugin install before-merge@before-merge-skills
claude plugin details before-merge
```

For a plugin skill, invoke `/before-merge:i18n-parity`.

**Codex**

```sh
codex plugin marketplace add ./before-merge-skills
codex plugin add before-merge@before-merge-skills
```

Use the skill picker to select the installed skill. Keep your agent's cache outside the checkout. For other compatible agents, use a folder containing [SKILL.md](https://agentskills.io/specification) or the Skills CLI's agent selector.

</details>

## What can a skill access?

- Twelve checks read two explicitly named UTF-8 files, up to 2 MiB each. They do not search your repository. `skill-inspect` reads one document or walks one explicitly selected skill directory under [separate limits](skills/skill-inspect/SKILL.md). It never runs the inspected skill.
- Checkers use the Python standard library. No network calls, shell subprocesses, file writes, hooks, MCP servers or pre-approved tools. The installer, model and host agent are separate. **Sending a report to a hosted agent may send its identifiers off your machine.** Use synthetic or sanitized inputs, not production secrets.
- Findings include structural identifiers and locations. Reports show at most 100 findings and expose the omitted count. Unsupported formats, sample bias and arbitrary code behavior require human review. `skill-inspect` is a triage tool, not a sandbox or a safety certificate.

See [SECURITY.md](SECURITY.md) for package inspection, GitHub build provenance, checksums, trust boundaries and private reporting. The [release](https://github.com/FMsongX2/before-merge-skills/releases/tag/v1.0.0) contains one ZIP per skill, the complete collection, and the two recorded results for each skill.

## Contribute a regression

[Report a mismatch](https://github.com/FMsongX2/before-merge-skills/issues/new?template=mismatch.yml) or [propose a check](https://github.com/FMsongX2/before-merge-skills/issues/new?template=new-check.yml). Include a minimal synthetic input, the affected consumer and a similar case that should pass. Do not submit copied skill packs or personal logs.

For a change to a trusted checkout, edit the rule above the shared runner in `scripts/check.py`. Update the guide, examples and edge tests together. The release catalog supplies the Codex prompts; the shared runner is embedded so a copied folder works on its own. Review the changes before refreshing the lock:

```sh
python3 -I -B -S tools/verify.py --sync
python3 -I -B -S tools/verify.py
python3 -I -B -S -m unittest discover -s tests
python3 -I -B -S tools/build.py  # empty dist/release and dist/site required
```

The tests exercise real CLI behavior, not model quality or automatic triggering. Licensed under [MIT](LICENSE).
