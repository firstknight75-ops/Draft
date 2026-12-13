# Model A — PARTIAL local evidence, deployment NOT_VERIFIED

test_two_local_store_boundaries concurrently uses two Brain handles configured
with different company identities and separate SQLite directories. Each local
Brain ingests, recommends, adjudicates and reads its own data; both reject IDs
originating from the other store for evidence, conflict and impact. Rejected
calls leave decision rows and audit checkpoints unchanged. Each can replay its
own decision and process its own authorized replacement. See logs/direct.log.
Existing local restoration and scoped-read tests are separately visible in the
full-suite logs.

These are local independent data stores, with no separate deployed calling
applications. Independently provisioned production signing keys, licenses,
backups, network boundaries and application integration were unavailable.
Independent signing/recovery of the full two-application environment,
multi-company isolation within a shared application, and deployment acceptance
are not established.
