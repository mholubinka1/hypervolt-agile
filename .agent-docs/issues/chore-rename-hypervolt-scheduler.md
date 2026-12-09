> Work complete — PR ready to merge.

# Issues: chore-rename-hypervolt-scheduler

## Logs and client say Octopus, not Agile

**GitHub issue**: #215

**Blocked by**: None

**User stories**: 1, 2, 3

### What to build

Every log line and error message that talks about prices or the price client says "Octopus" instead of "Agile", since the active tariff may be Agile or Go. The `AgileClient` class becomes `OctopusClient`, and the scheduler, coordinator and entry point's `agile_*` names become `octopus_*`. Tariff-prefix logic (`AGILE-`, `GO-`) and the "Only compatible with Agile and Go tariffs" message stay.

### Acceptance criteria

- [x] Given the scheduler gets no prices on replug/new-prices, when it skips, then it warns 'No Octopus prices returned. Skipping schedule rebuild./update.'
- [x] Given the Octopus API fails while fetching prices, when the client fetches, then it raises APIError naming 'Octopus prices'.
- [x] Given the codebase, when searched for AgileClient/agile_client/'Agile prices'/'Agile client' outside tariff-prefix logic, then nothing is found.

---

## Service is named hypervolt-scheduler

**GitHub issue**: #216

**Blocked by**: None

**User stories**: 4

### What to build

The service's shared logger and startup log line use the name `hypervolt-scheduler`. The reference compose file's service and container are `hypervolt-scheduler`, and the README and config template `log_file` examples point at `/logs/hypervolt-scheduler.log`.

### Acceptance criteria

- [x] Given the scheduler logs a warning, when the record is captured, then it comes from the 'hypervolt-scheduler' logger.
- [x] Given the reference compose file and log_file examples, when read, then they name container hypervolt-scheduler and /logs/hypervolt-scheduler.log.

---

## Project is named hypervolt-octopus-scheduler

**GitHub issue**: #217

**Blocked by**: None

**User stories**: 5

### What to build

The project metadata, lockfile, README and Docker image are named `hypervolt-octopus-scheduler`: CI pushes the image under the new name and the reference compose pulls it. The README title and tagline describe charging on the Agile or Go tariff.

### Acceptance criteria

- [x] Given pyproject, uv.lock, README, CI workflow and compose image, when read, then they name hypervolt-octopus-scheduler and the README describes Agile and Go.

---
