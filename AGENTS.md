# Project instructions

The deliverables are independently importable Home Assistant automation blueprints. The repository has no production database, migrations or hosted application. Use synthetic fixtures for examples, recordings, screenshots and tests. Run tests in a disposable environment. Keep real accounts, chat and device IDs, URLs for private systems, transcripts, home configurations and credentials outside this repository.

## Verification and release

Before making changes, identify the intended Git remote and source ref, inspect the working tree and compare with a fresh fetch if a remote is configured. A checkout without a remote is a local project. Release only with authorization for the actual destination. Verify the commit on the remote, independently download the published artifact and compare its content to the tested commit. Include database status as not applicable for this distribution. Record and report any unverified stage.

If the architecture gains a database or hosted runtime, identify the actual target first. Compare local and deployed schema, migration history, required objects and versioned reference data with the release commit before making changes. Separate destructive operations require explicit authorization and a recovery plan.
