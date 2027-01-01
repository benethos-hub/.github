# CI of a Python project

A Python project managed with uv calls these workflows from its
`ci.yml`:

```yaml
on:
  push:
    branches: [main]
  pull_request:
    branches: [main]

permissions:
  contents: read

jobs:
  brand:
    uses: benethos-hub/.github/.github/workflows/brand.yml@main

  lint:
    uses: benethos-hub/.github/.github/workflows/python-lint.yml@main
    with:
      sync-args: --extra dev

  test:
    uses: benethos-hub/.github/.github/workflows/python-tests.yml@main
    with:
      sync-args: --extra dev
      cov: benethos_example
      badge: true

  lowest-versions:
    uses: benethos-hub/.github/.github/workflows/python-lowest-versions.yml@main
    with:
      requirements: pytest>=9.1.1
      audit: true

  audit:
    uses: benethos-hub/.github/.github/workflows/python-dependency-audit.yml@main

  codeql:
    uses: benethos-hub/.github/.github/workflows/codeql.yml@main
    permissions:
      contents: read
      security-events: write
    with:
      languages: python,actions

  coverage-badge:
    if: github.event_name == 'push'
    needs: test
    uses: benethos-hub/.github/.github/workflows/coverage-badge.yml@main
    permissions:
      contents: write
```

| Workflow | What it checks | Inputs |
| --- | --- | --- |
| [brand.yml](../.github/workflows/brand.yml) | The brand assets, see [Brand assets](BRAND-ASSETS.md) | none |
| [python-lint.yml](../.github/workflows/python-lint.yml) | `uv.lock` in step with `pyproject.toml`, Ruff lint and format, Mypy. The tools and their settings come from the project. | `sync-args`, `timeout-minutes` |
| [python-tests.yml](../.github/workflows/python-tests.yml) | pytest on every supported Python against `uv.lock`. The newest version also measures the coverage and enforces its floor, 80 % by default. | `python-versions`, `coverage-python`, `sync-args`, `cov`, `cov-fail-under`, `badge`, `timeout-minutes` |
| [python-lowest-versions.yml](../.github/workflows/python-lowest-versions.yml) | The tests against the lowest versions `pyproject.toml` allows, on the oldest supported Python, without the lockfile. With `audit: true`, those versions are audited too. | `python-version`, `editable`, `requirements`, `pytest-args`, `audit`, `ignore-vulns`, `timeout-minutes` |
| [python-dependency-audit.yml](../.github/workflows/python-dependency-audit.yml) | Every version pinned in `uv.lock`, for every platform and Python, against PyPI and OSV. A vulnerability without a fix is waived by ID. | `ignore-vulns` |
| [node-checks.yml](../.github/workflows/node-checks.yml), [node-dependency-audit.yml](../.github/workflows/node-dependency-audit.yml) | A project with npm, see [A project with npm](#a-project-with-npm). | `directory`, `node-versions`, `scripts`, `timeout-minutes`, `ignore-vulns` |
| [codeql.yml](../.github/workflows/codeql.yml) | CodeQL with the security and the quality queries, see [CodeQL](CODEQL.md). The repository leaves the default setup of code scanning first, and a second call on a schedule catches new queries. | `languages`, `queries`, `packs`, `config-file`, `config`, `build-mode`, `category`, `upload`, `upload-database`, `tools`, `ram`, `threads`, `debug`, `runs-on`, `timeout-minutes` |
| [dockerfile-lint.yml](../.github/workflows/dockerfile-lint.yml), [trivy-config.yml](../.github/workflows/trivy-config.yml), [checkov.yml](../.github/workflows/checkov.yml) | The Dockerfiles, with hadolint, Trivy or Checkov, see [Dockerfile checks](DOCKERFILE-CHECKS.md). Findings go to code scanning and fail the job only from `failure-level` on. | the scanner's own, `failure-level`, `category`, `upload`, `artifact`, `retention-days`, `runs-on`, `timeout-minutes` |
| [coverage-badge.yml](../.github/workflows/coverage-badge.yml) | Nothing. It publishes the coverage badge, of any language, see [Coverage badge](BADGES.md#coverage-badge). | `artifact`, `branch` |

## Check names

The checks are named after the calling job and the job inside the
workflow: `lint / lint`, `test / Python 3.15`,
`lowest-versions / Python 3.11`, `audit / Dependency audit`,
`brand / Brand assets` and `codeql / CodeQL`. The first five are the
names the branch protection requires, see [Repository
settings](REPOSITORY-SETTINGS.md#branch-protection). `codeql / CodeQL`,
`dockerfile-lint / Dockerfile lint`, `trivy-config / Trivy config` and
`checkov / Checkov` are not required checks in any repository, and
neither is the code scanning check their uploads add to a pull request.
Its findings are read in the Security tab, a merge never waits for them.
A project names its Python versions in `with:` even where they equal the
defaults, so that a changed default here never moves its tests without a
word.

Coverage is measured on one version only, because it slows the older
ones down noticeably. A required check on `test / Python 3.15` is what
makes the floor block a merge.

## A project with npm

A project with a `package.json` and a `package-lock.json`, at the root
or in a folder such as `packages/frontend`, adds two jobs:

```yaml
  web:
    uses: benethos-hub/.github/.github/workflows/node-checks.yml@main
    with:
      directory: packages/frontend
      node-versions: '["26"]'
      scripts: lint typecheck test build

  web-audit:
    uses: benethos-hub/.github/.github/workflows/node-dependency-audit.yml@main
    with:
      directory: packages/frontend
```

The checks are named `web / Node 26` and `web-audit / Dependency audit`.

`node-checks.yml` installs the project with `npm ci`, which refuses a
lockfile that does not match `package.json`, and runs scripts of
`package.json`. It knows no linter and no test runner, the tools and
their settings are those of the project.

| Input | What it does |
| --- | --- |
| `directory` | The folder with the `package.json` and the `package-lock.json`, relative to the repository. Default the root. The scripts run in it, and the rest of the repository is checked out beside it. |
| `node-versions` | The Node versions, as a JSON list, one job each. Default `'["26"]'`. A range such as `^22.22.2` works as well and becomes part of the name of the check. |
| `scripts` | The scripts to run, in this order, separated by spaces. Default `lint typecheck test build`. Each one runs, also after one that failed, so one run shows everything that is wrong. The job fails when one of them failed or is missing in `package.json`. |
| `timeout-minutes` | The time limit per job. Default 15. |

Lint and tests need no workflow of their own. A project that lints on
one version and tests on several calls `node-checks.yml` twice, each
call with its own `scripts` and `node-versions`:

```yaml
  web-lint:
    uses: benethos-hub/.github/.github/workflows/node-checks.yml@main
    with:
      directory: packages/frontend
      node-versions: '["26"]'
      scripts: lint typecheck build

  web-test:
    uses: benethos-hub/.github/.github/workflows/node-checks.yml@main
    with:
      directory: packages/frontend
      node-versions: '["22", "24", "26"]'
      scripts: test
```

The workflow sets no language. A runner has `LANG=C.UTF-8`, which Node
takes as American English, so a test that expects the date or number
format of another language names that language itself.

`node-dependency-audit.yml` fails when a version pinned in the lockfile
has a known vulnerability, development packages included, at every
severity. It asks npm through the action of the [freshness
report](freshness/npm.md), so both judge alike, and installs nothing. It
also fails when npm gives no answer, because such a run proves nothing.

| Input | What it does |
| --- | --- |
| `directory` | The folder with the `package-lock.json`, relative to the repository. Default the root. |
| `ignore-vulns` | IDs of vulnerabilities to waive, separated by spaces, for one without a fix yet. |

Both need `contents: read` and no secret, so they run for a pull request
from a fork as well.

## Several packages

A repository with several packages, such as a uv workspace, calls
`python-lowest-versions.yml` once per package, each with its own
`editable` and `pytest-args` and a job name of its own, for example
`lowest-mcp` or `lowest-client`. Each call caches under a key of its
own, so the calls can run side by side.
