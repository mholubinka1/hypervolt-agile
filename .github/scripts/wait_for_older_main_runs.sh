#!/usr/bin/env bash
# Blocks until no older run of this workflow on main is still unfinished, so main
# publishes :latest in merge order. Hosted runners run main builds in parallel: without
# this wait, an older run whose push is slow could finish last and leave :latest on the
# older image.
#
# Fails closed. A failed API call, or an answer without a run list, counts as "not yet
# clear" and is retried on the next poll. At MAX_WAIT_SECONDS it exits 1, so the
# calling job pushes nothing.
#
# Runs are not filtered by event: manual (workflow_dispatch) main runs publish too.
#
# Known limits:
# - Re-running a superseded main run still overwrites :latest with the older image,
#   because by then the newer runs have completed and nothing is unfinished.
# - Only the newest 100 main runs are checked.
#
# Needs: gh and jq on PATH, GH_TOKEN with actions:read, GITHUB_REPOSITORY,
# GITHUB_RUN_ID, WORKFLOW_FILE (e.g. ci-arm64.yml).
set -uo pipefail

: "${WORKFLOW_FILE:?WORKFLOW_FILE must name the workflow file}"
: "${GITHUB_REPOSITORY:?}"
: "${GITHUB_RUN_ID:?}"
poll_seconds="${POLL_SECONDS:-20}"
max_wait_seconds="${MAX_WAIT_SECONDS:-1800}"

list_older_unfinished_main_runs() {
    gh api "repos/${GITHUB_REPOSITORY}/actions/workflows/${WORKFLOW_FILE}/runs?branch=main&per_page=100" \
        | jq -er --argjson own "${GITHUB_RUN_ID}" \
            '[.workflow_runs[] | select(.id < $own and .status != "completed") | .id] | join(" ")'
}

deadline=$((SECONDS + max_wait_seconds))
while true; do
    if blocking_runs=$(list_older_unfinished_main_runs); then
        if [ -z "${blocking_runs}" ]; then
            echo "No older main run of ${WORKFLOW_FILE} is unfinished: clear to publish."
            exit 0
        fi
        echo "Waiting for older main runs to finish: ${blocking_runs}"
    else
        blocking_runs="unknown (the run list could not be read)"
        echo "::warning::Could not read the main run list for ${WORKFLOW_FILE}; retrying."
    fi

    if [ "${SECONDS}" -ge "${deadline}" ]; then
        echo "::error::Gave up after ${max_wait_seconds}s waiting for older main runs: ${blocking_runs}. Nothing was published."
        exit 1
    fi
    sleep "${poll_seconds}"
done
