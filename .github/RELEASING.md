# Releasing pythermiagenesis

## Normal release

1. Describe user-visible changes in the first prose paragraph of each library PR
   description. Headings are ignored; an empty description falls back to its title.
2. Change the literal `version=` in `setup.py` to the next version and merge the
   reviewed change into `master`. This is the only package version source; CI
   reads its syntax tree without executing setup to discover the version.
3. The existing **Validate and release** workflow runs the complete test suite
   on Python 3.9, 3.13 and 3.14 using Ubuntu 24.04, which still provides Python
   3.9 builds. Python 3.13 also builds the wheel and sdist, checks them with
   Twine, and imports the wheel in a clean environment.
4. Only after every validation job succeeds does the publisher create a tag at
   that exact commit, prepare a draft GitHub release, upload those validated
   artifacts using Twine, and publish the GitHub release. No rebuild occurs in
   the publisher.

The workflow itself must not bump versions. An ordinary merge that keeps an
already released version runs validation but leaves the published release and
its tag untouched. Introducing or editing automation therefore does not release
another copy of the current version.

## Explicit tags and prereleases

A maintainer can instead push a version tag naming a commit containing this
workflow. The tag must exactly match `setup.py`, without a `v` prefix. Use
canonical public Python/PEP 440 versions with three release components:
`0.2.0`, `0.2.0rc1`, `0.2.0b1`, `0.2.0.dev1`, etc. Normalized aliases such as
`0.2.0-beta.1`, local versions and epochs are rejected. Prerelease/dev versions
are marked as GitHub prereleases; PyPI uses the same canonical package version.
The tagged commit gets the same complete validation as a master commit.

An existing, not-yet-released tag must resolve to the validated commit, including
when it is an annotated tag. A collision fails instead of moving a tag. Do not
move a published tag or reuse a package version for different source code.

## Notes

The library-specific template is `.github/RELEASE_TEMPLATE.md`. Summaries use
non-bot PRs listed by GitHub's generated changelog that touch
`pythermiagenesis/`, `setup.py`, `setup.cfg` or `requirements.txt`. Their first
prose paragraphs are followed by GitHub's generated changelog. When no relevant
summaries exist, the notes say so rather than being blank.

For a **version-only** PR, use the title `Version X.Y.Z` (or its prerelease
version); these titles are excluded from the prose summaries. Do not use that
convention for a PR with functional changes. GitHub's generated changelog is
retained unchanged, including its own list of PRs.

## Credentials, permissions and recovery

- Keep the existing repository secrets `PYPI_USERNAME` and `PYPI_PASSWORD`.
  This is the existing Twine publisher, not a second publishing implementation
  or a switch to trusted publishing. No new PyPI identity/approval is required
  if those credentials remain valid and Actions is enabled.
- Validation has only `contents: read`; PRs cannot enter the publish job.
  Publishing has `contents: write` for tags/releases and `pull-requests: read`
  for notes. It uses `GITHUB_TOKEN`, with no PAT or workflow dispatch needed.
- A release created with `GITHUB_TOKEN` **does not trigger** another release-event
  workflow. Tag creation, PyPI upload and release finalization are deliberately
  in the same pipeline in `python-publish.yml`. Manually creating a GitHub
  release is no longer an independent way to invoke a second uploader.
- Publisher jobs serialize by version without cancelling an active publisher.
  They recheck for a published GitHub release after acquiring the lock. A
  published version is terminal and is never edited by a later run.
- If upload or finalization fails, the release stays a draft (or just a tag if
  draft creation failed). Fix the underlying cause and rerun the failed run.
  The tag must still match the validated commit. A matching draft is reused;
  Twine's `--skip-existing` permits recovery after only some files reached
  PyPI. PyPI files are immutable and are never overwritten. Finalization runs
  only after a successful upload step. Never delete/move tags or releases to
  publish different code under the same version.
- Published releases are looked up by tag; drafts are found by exact tag name
  in the paginated release list. GitHub's release-by-tag endpoint does not expose
  drafts, so its 404 alone does not mean no release exists.
- GitHub/API/network errors fail closed. Only HTTP 404 means a missing release
  or tag. A notes-generation failure happens before creating a new tag.

Package support policy is unchanged (`Python >=3.6`). CI covers 3.9/3.13/3.14;
3.6–3.8 are not verified by this workflow. Actual Actions scheduling, repository
permissions, secrets and PyPI uploads require GitHub/PyPI and cannot be proved by
local stub tests. The release helper's local tests never contact either service.
