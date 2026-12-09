# CI moves from the self-hosted Pi runner to GitHub-hosted ARM runners, and main publishes in merge order

Both workflows ran somewhere other than where they should. `ci-arm64.yml` built the image on a self-hosted runner (`hypervolt-agile-runner`) on the production Raspberry Pi. There the Docker build and the runner listener competed with the production containers for RAM. `ci-checks.yml` ran hosted, but on x64 `ubuntu-latest`, so tests never ran on the architecture the app ships for.

Decision: every job runs on `ubuntu-24.04-arm`. Hosted runners are free for public repos and build native `linux/arm64` images, so the published image does not change and no QEMU is involved. Job names are unchanged, so the required check (`Run all code quality checks`) still matches. The Pi's runner is removed.

Moving to hosted runners required three further changes:

- **Only main publishes.** Before this change every branch push published a `:dev` image to Docker Hub. ADR 0001 accepted that as a residual gap. Branch runs (push or manual) now build the image without pushing. That proves the build without publishing anything.
- **Main publishes in merge order.** The single Pi runner ran jobs one at a time, so `:latest` always ended on the newest merge. Hosted runners run main builds in parallel, so an older run with a slow push could finish last and leave `:latest` on the older image. Main runs now use a concurrency group keyed on the commit and are never cancelled. Before pushing, each main run waits until no older run of the workflow on main is unfinished (`.github/scripts/wait_for_older_main_runs.sh`). The wait fails closed: if the run list cannot be read, it retries, and after 30 minutes it fails the job without pushing. One shared group with `cancel-in-progress: false` was rejected because GitHub keeps only one pending run per group, so the middle of three quick merges would be cancelled and never published.
- **`workflow_dispatch` publishes on main.** A manual run on main pushes `:latest` without a code change, for example to rebuild on a patched base image.

The triggers stay push-only (ADR 0001). The original reason, keeping fork code off a self-hosted runner, no longer applies, but push-only still avoids running every same-repo PR twice.

Known limits, accepted: re-running a superseded main run still overwrites `:latest` with the older image, because by then nothing newer is unfinished. Only the newest 100 main runs are checked.

Going back to the Pi is not a one-line change. It means registering a new runner and setting `runs-on` back. The wait step also needs `gh` and `jq`, which hosted images ship with and the Pi would need installed.
