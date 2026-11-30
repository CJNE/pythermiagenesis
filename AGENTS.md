# pythermiagenesis - agent instructions

Standalone Python library for reading and controlling Thermia Diplomat Inverter
and Mega heat pumps through Modbus TCP. Upstream: CJNE/pythermiagenesis.
Read this before writing code.

This library is independent of its consumers. It must not depend on Home
Assistant or any other application framework, import their APIs, or require
one to run its tests. Consumers adapt to the library, not the other way around.

**Core principle:** a small codebase that stays small. Minimal, KISS and DRY,
yet a proper fix: find the root cause and fix it in the right layer.

## Map

- `pythermiagenesis/__init__.py` - public API, connection lifecycle, request
  chunking, register encoding/decoding and exceptions.
- `pythermiagenesis/const.py` - register names, addresses, types, scales, model
  support and readable block ranges.
- `setup.py` - canonical package version, Python support and runtime dependency.
- `requirements.txt` - pinned Modbus transport dependency.
- `tests/` - real library with a mocked Modbus transport; automation tests.
- `README.md` - API behavior, failure contracts and protocol documentation link.
- `.github/` - validation/publishing workflows and their helpers/documentation.
- `example.py`, `examplewrite.py` - live-device examples, not regression tests.

## Workflow

1. Read the whole code the change touches and its callers. Reuse what exists;
   never add a parallel path.
2. Check `git blame`, PRs and issues before changing behavior; it may be
   deliberate. Check the working tree, upstream version and branch first;
   preserve existing local changes and work in the intended checkout.
3. Reproduce before fixing. If you cannot, say so; never present a suspicion
   as a confirmed defect.
4. Make the smallest complete fix. No unrelated refactors, renames, dependency
   upgrades or cleanup; report other findings separately.
5. Facts, not guesses. Verify transport behavior against the pinned
   pyModbusTCP docs/source and register behavior against Thermia's protocol
   documentation linked in README. Inspect downstream callers when relevant,
   but keep their application-specific behavior out of the library and do not
   modify other projects without authorization.
6. Validate with mocked transport first. Do not run live-device examples or
   contact a physical heat pump without explicit authorization. Never write
   to a real pump without its owner's explicit permission.
7. Review the final diff for reproducible defects; keep speculation apart.

## Code and API

- Only what is needed. No new abstraction, dependency or option the change does
  not require. Never vendor a dependency or copy a consumer-specific workaround.
- One implementation of each thing; remove code made unreachable by the fix.
- Preserve the public async API, success return values and catchable exception
  hierarchy. Keep useful error messages and the cause of wrapped exceptions.
- These coroutines contain synchronous pyModbusTCP calls. Do not assume an
  async name means nonblocking I/O or thread safety. Callers must run blocking
  I/O off their event loop and serialize operations sharing a connection.
  Avoid a broad transport rewrite for a local fix.
- A failed read must fail the poll, not publish an accidental partial snapshot.
  Keep failed responses distinct from intentional conditional skips.
- Check write acknowledgements and propagate failures. Do not retry writes
  automatically: a missing acknowledgement does not prove a write was not
  applied. Readback equality is not a reliable acknowledgement either.
- Close connections on success, failure and cancellation without masking the
  original error. Keep public `close()` usable by callers.
- Comments explain a decision the code cannot show, as the code is now.
  History belongs in commits. No stray prints or temporary diagnostic logging.
- Keep application entities, UI policy, framework hooks and consumer-specific
  configuration in downstream adapters, not in this library.

## Thermia and Modbus

- Register metadata drives protocol behavior. Verify zero-based addresses,
  register type, scale and model support against the manufacturer document;
  do not infer them from a displayed value alone.
- Decode signed values and multiword ordering before applying scaling.
  Preserve successful read/write encoding when fixing failures.
- Respect model selection, `only_registers` filtering, block gaps and register
  widths when building chunks. Do not silently drop a documented register to
  hide an invalid range or a failed read.
- Resolve conditional registers from the current prerequisite, not stale
  cached data. Do not read protected registers when disabled or leak implicit
  dependencies into explicitly filtered results. Document intentional skips.
- Writable registers change heat-pump operation. Modbus TCP has no
  authentication; never expose it to an untrusted network.

## Tests and validation

- A test pins behavior a caller would notice and fails without the fix or guard.
- One test per behavior; more inputs are `pytest.mark.parametrize` rows.
  Extend an existing test before adding one.
- Use the real `ThermiaGenesis` API and mock the transport boundary. Prefer
  observable decoding, polling and writing behavior over assertions that merely
  repeat constants or test pyModbusTCP itself.
- Cover affected models, signed/scaled values, chunk boundaries and failure
  responses as relevant. No real heat-pump connections in the test suite.
- Use an isolated development environment and the repository's pinned
  dependencies. Do not alter running consumer applications or shared test
  environments without approval.
- Follow the Python matrix and tools in the current CI; do not silently change
  the declared support policy or claim untested versions are supported by CI.
- While developing: focused tests. Before every commit: the complete suite,
  `python -m pytest`, and `git diff --check`. Run configured linters if present;
  do not invent unconfigured hooks or pytest options.
- For packaging changes, build wheel and sdist, check them with Twine and import
  the wheel outside the source checkout. For workflow changes, use Actionlint
  and ShellCheck where available, and stub release/upload commands.
- Report what ran, what passed and what could not run. Distinguish mocked,
  static, live-CI, simulator and hardware verification.

## Git and PRs

- Never commit, push or open a PR unless asked. Do not merge, tag, publish,
  dispatch release workflows or deploy without explicit authorization.
- Branch from current upstream `master` and target CJNE/pythermiagenesis
  `master`, unless explicitly working in an ordered stack. One clean commit
  per PR; rebase on its current base and rerun the full suite before updating.
- Check the upstream version before an authorized version bump. Keep the
  version in `setup.py`, not copied constants or consumer configuration.
  Automation/documentation changes do not need a package version bump.
- Read the current release workflow and maintainer guide before changing
  publishing. Preserve the existing publishing setup and never move release
  tags. Validation must cover the exact commit/artifacts being published.
- PR: a sentence-case title and a concise description of what now happens and
  why. Write the first paragraph for users or maintainers, not as implementation
  notes. Use a table only when it explains the change better.
- No tool attribution, base-branch/dependency-independence boilerplate, or
  test/coverage/no-hardware claims in PR descriptions. Put detailed validation
  and limitations in the handoff report instead.

## Getting a new release out

1. Read `.github/RELEASING.md` and the current
   `.github/workflows/python-publish.yml`. Fetch upstream, check the version in
   `setup.py` against existing GitHub/PyPI releases, and confirm the intended
   changes are merged. Do not prepare a release from a stale feature branch.
2. When asked to prepare a release, choose the appropriate next version and
   update the literal `version=` in `setup.py`. Use canonical public PEP 440
   versions: for example, `X.Y.Z` or `X.Y.Zrc1`, without a `v` prefix. Do not
   change dependencies or runtime code merely to bump a version.
3. Run the full suite, build/check wheel and sdist, and import the wheel in a
   clean environment. If authorized, commit, push and open the version-bump PR.
   For a version-only PR, use the title `Version X.Y.Z` (or its prerelease
   version); release-note summaries filter this convention. Preparing the PR
   does not authorize merging or publishing it.
4. **Merging a new version into `master` publishes it automatically.** Only
   merge with explicit release authorization. CI validates that exact commit,
   builds its artifacts, creates a matching tag/draft release, uploads to PyPI
   with the existing credentials, and finalizes the GitHub release. Do not
   create a manual release, upload with Twine, or dispatch another workflow as
   a shortcut: the existing pipeline owns the whole handoff.
5. An explicitly authorized matching version-tag push can release another
   commit, including a prerelease, through the same validation/publishing
   pipeline. The tag must match that commit's `setup.py` version. Never move a
   tag or reuse a published version for different code.
6. Monitor the workflow and confirm the version is available on both GitHub
   and PyPI before reporting it released. Published versions are skipped;
   failed uploads leave a resumable draft. Inspect failures and follow the
   maintainer guide; do not delete tags/releases or silently bypass validation.
