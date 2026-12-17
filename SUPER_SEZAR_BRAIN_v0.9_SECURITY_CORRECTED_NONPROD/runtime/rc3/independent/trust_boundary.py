"""Local trust-boundary primitives shared by the independent Brain runtime."""
import os
import sqlite3
from pathlib import Path
import stat
import json
from .data import fingerprint


class TrustBoundaryError(PermissionError):
    """A local trust boundary could not be proven."""


def verify_private_path(path, *, directory):
    path = Path(path)
    if os.name != "posix":
        raise OSError("independent runtime requires POSIX owner permissions")
    absolute = path.absolute()
    current = Path(absolute.anchor)
    for part in absolute.parts[1:]:
        current = current / part
        try:
            item = current.lstat()
        except OSError:
            raise TrustBoundaryError("protected storage path is unavailable") from None
        if stat.S_ISLNK(item.st_mode):
            raise TrustBoundaryError("symbolic links are not trusted storage")
    item = absolute.lstat()
    expected = stat.S_ISDIR(item.st_mode) if directory else stat.S_ISREG(item.st_mode)
    if not expected or item.st_uid != os.getuid() or stat.S_IMODE(item.st_mode) & 0o077:
        raise TrustBoundaryError("storage must be private and owned by the service account")
    if not directory and item.st_nlink != 1:
        raise TrustBoundaryError("hard-linked protected files are not accepted")
    return absolute


def safe_child(directory, name):
    if (not isinstance(name, str) or not name or name in (".", "..")
            or "/" in name or "\\" in name or ":" in name or "\x00" in name):
        raise TrustBoundaryError("protected file name must be a simple local name")
    base = verify_private_path(directory, directory=True)
    candidate = base / name
    if candidate.parent != base:
        raise TrustBoundaryError("protected path escaped its workspace")
    return candidate


def read_private(path, *, max_bytes=1048576):
    path = verify_private_path(path, directory=False)
    flags = os.O_RDONLY | getattr(os, "O_CLOEXEC", 0) | getattr(os, "O_NOFOLLOW", 0)
    try:
        descriptor = os.open(path, flags)
    except OSError:
        raise TrustBoundaryError("protected file could not be opened safely") from None
    try:
        item = os.fstat(descriptor)
        if (not stat.S_ISREG(item.st_mode) or item.st_uid != os.getuid()
                or stat.S_IMODE(item.st_mode) & 0o077 or item.st_nlink != 1):
            raise TrustBoundaryError("protected file changed during access")
        if item.st_size > max_bytes:
            raise TrustBoundaryError("protected file exceeds its size limit")
        chunks, total = [], 0
        while True:
            chunk = os.read(descriptor, min(65536, max_bytes + 1 - total))
            if not chunk:
                break
            chunks.append(chunk)
            total += len(chunk)
            if total > max_bytes:
                raise TrustBoundaryError("protected file exceeds its size limit")
        return b"".join(chunks)
    finally:
        os.close(descriptor)


def _learning_projection_pairs(connection, *, through_sequence=None):
    """Return learning projection keys visible at a durable sequence prefix."""
    if through_sequence is not None and (
        type(through_sequence) is not int or through_sequence < 0
    ):
        raise ValueError("learning projection sequence limit is invalid")

    pairs = set()

    if through_sequence is None:
        pairs.update(
            (row["company"], row["classification"])
            for row in connection.execute(
                "SELECT company,classification FROM active_issue_lessons"
            ).fetchall()
        )

    limit = "" if through_sequence is None else " AND s.sequence<=?"
    params = () if through_sequence is None else (through_sequence,)

    proposals = {}
    rows = connection.execute(
        "SELECT s.sequence,a.id,a.body,i.company "
        "FROM general_artifacts a "
        "JOIN general_artifact_sequence s ON s.artifact_id=a.id "
        "LEFT JOIN management_issues i ON i.id=a.issue_id "
        "WHERE a.kind='LearningProposal/v1'" + limit +
        " ORDER BY s.sequence",
        params,
    ).fetchall()

    for row in rows:
        if row["company"] is None:
            raise ValueError("learning proposal has no owning issue")
        try:
            lesson = json.loads(row["body"])
        except (TypeError, ValueError) as exc:
            raise ValueError("learning proposal body is malformed") from exc
        if not isinstance(lesson, dict):
            raise ValueError("learning proposal body must be an object")

        proposals[row["id"]] = (
            row["sequence"], row["company"], lesson
        )

        if lesson.get("track") == "issue_advisory/v1":
            classification = lesson.get("classification")
            if classification not in (
                "deviation", "risk", "opportunity", "data_conflict"
            ):
                raise ValueError("learning proposal classification is invalid")
            pairs.add((row["company"], classification))

    events = connection.execute(
        "SELECT s.sequence,e.id,e.body,i.company "
        "FROM general_artifacts e "
        "JOIN general_artifact_sequence s ON s.artifact_id=e.id "
        "LEFT JOIN management_issues i ON i.id=e.issue_id "
        "WHERE e.kind IN ('LearningPublication/v1','LearningRollback/v1')" +
        limit + " ORDER BY s.sequence",
        params,
    ).fetchall()

    for event in events:
        if event["company"] is None:
            raise ValueError("learning lifecycle event has no owning issue")
        try:
            body = json.loads(event["body"])
        except (TypeError, ValueError) as exc:
            raise ValueError("learning lifecycle event body is malformed") from exc
        if not isinstance(body, dict):
            raise ValueError("learning lifecycle event body must be an object")

        proposal_id = body.get("proposal_id")
        if not isinstance(proposal_id, str) or not proposal_id:
            raise ValueError("learning lifecycle event has no valid proposal reference")

        proposal = proposals.get(proposal_id)
        if proposal is None:
            raise ValueError("learning lifecycle event references an unknown or future proposal")

        proposal_sequence, proposal_company, lesson = proposal
        if proposal_sequence >= event["sequence"]:
            raise ValueError("learning lifecycle event precedes its proposal")
        if proposal_company != event["company"]:
            raise ValueError("learning lifecycle event references a foreign proposal")
        if lesson.get("track") != "issue_advisory/v1":
            raise ValueError("learning lifecycle event references an unsupported lesson track")

        classification = lesson.get("classification")
        if classification not in (
            "deviation", "risk", "opportunity", "data_conflict"
        ):
            raise ValueError("learning proposal classification is invalid")
        pairs.add((event["company"], classification))

    return sorted(pairs)


def verify_database(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise TrustBoundaryError("database integrity check failed")
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version >= 8:
        # Backup/restore must preserve the immutable lesson lifecycle ledger and
        # its mutable active index as one coherent state.
        from .management import Management
        try:
            pairs = _learning_projection_pairs(connection)
            for company, classification in pairs:
                Management._active(connection, company, classification)
        except (KeyError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
            raise TrustBoundaryError("learning publication/rollback recovery integrity check failed") from exc
    if version >= 21:
        try:
            attestation = connection.execute(
                "SELECT * FROM general_artifact_sequence_attestation WHERE id=1"
            ).fetchone()
            if attestation is None:
                raise ValueError("artifact sequence migration attestation is missing")
            baseline = artifact_sequence_snapshot(
                connection, through_sequence=attestation["last_sequence"]
            )
            try:
                int(attestation["learning_digest"], 16)
            except (TypeError, ValueError):
                raise ValueError("artifact sequence learning attestation is malformed") from None
            if (attestation["artifact_count"] != baseline["artifact_count"]
                    or attestation["artifact_digest"] != baseline["artifact_digest"]
                    or attestation["learning_digest"] != baseline["learning_digest"]
                    or attestation["last_sequence"] != baseline["last_sequence"]
                    or len(attestation["learning_digest"]) != 64):
                raise ValueError("artifact sequence migration attestation mismatch")
            verify_artifact_sequence_structure(connection)
        except (KeyError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
            raise TrustBoundaryError("durable artifact sequence verification failed") from exc
    if version >= 9:
        from . import audit_integrity
        audit_integrity.verify(connection)
    if version >= 15:
        companies = connection.execute(
            "SELECT DISTINCT company FROM governance_authorization_events ORDER BY company"
        ).fetchall()
        for company_row in companies:
            company = company_row["company"]
            previous = "0" * 64
            rows = connection.execute(
                "SELECT * FROM governance_authorization_events WHERE company=? ORDER BY sequence",
                (company,),
            ).fetchall()
            for row in rows:
                try:
                    body = {"company": row["company"], "entity_type": row["entity_type"],
                            "entity_id": row["entity_id"], "state": row["state"],
                            "actor": row["actor"], "details": json.loads(row["details"]),
                            "previous_hash": previous, "created_at": row["created_at"]}
                    digest = fingerprint(["brain.governance-event/v1", body])
                except (KeyError, TypeError, ValueError):
                    raise TrustBoundaryError("governance audit integrity check failed") from None
                if row["previous_hash"] != previous or row["event_hash"] != digest:
                    raise TrustBoundaryError("governance audit integrity check failed")
                previous = digest
    if version >= 17:
        rows = connection.execute(
            "SELECT i.*,d.checksum AS current_checksum,d.trace AS current_trace "
            "FROM decision_interest_declarations i LEFT JOIN decisions d ON d.id=i.decision_id "
            "ORDER BY i.decision_id,i.principal,i.revision"
        ).fetchall()
        revisions = {}
        for row in rows:
            try:
                if row["current_checksum"] is None:
                    raise ValueError("orphan interest declaration")
                trace = json.loads(row["current_trace"])
                evidence_ids = json.loads(row["evidence_ids"])
                company = trace.get("company") or trace.get("evidence", {}).get("data", {}).get("company")
                if (fingerprint(trace) != row["current_checksum"]
                        or row["decision_checksum"] != row["current_checksum"]
                        or row["company"] != company
                        or not isinstance(evidence_ids, list)
                        or len(evidence_ids) != len(set(evidence_ids))
                        or row["declaration"] not in ("NO_CONFLICT", "INTEREST_DISCLOSED")):
                    raise ValueError("interest declaration scope or contract mismatch")
                expected = fingerprint([
                    "DecisionInterestDeclaration/v1", row["company"], row["decision_id"],
                    row["decision_checksum"], row["principal"], row["revision"],
                    row["declaration"], row["interest_type"], row["description"], sorted(evidence_ids)])
                if expected != row["id"]:
                    raise ValueError("interest declaration fingerprint mismatch")
                key = (row["decision_id"], row["principal"])
                prior_revision, prior_disclosure = revisions.get(key, (0, False))
                if row["revision"] != prior_revision + 1 or prior_disclosure:
                    raise ValueError("interest declaration revision history is invalid")
                if row["declaration"] == "NO_CONFLICT":
                    if row["interest_type"] is not None or evidence_ids:
                        raise ValueError("no-conflict declaration contains interest evidence")
                elif (not row["interest_type"] or not evidence_ids):
                    raise ValueError("disclosed interest lacks type or evidence")
                revisions[key] = (row["revision"], row["declaration"] == "INTEREST_DISCLOSED")
            except (KeyError, TypeError, ValueError):
                raise TrustBoundaryError("decision interest declaration integrity check failed") from None
    return {"verified": True, "schema_version": version}


def verify_local(brain):
    return verify_database(brain.db.connection)


def artifact_sequence_snapshot(connection, *, through_sequence=None):
    """Digest artifact order and the learning projection at a sequence prefix."""
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version < 20:
        raise TrustBoundaryError("durable artifact sequence schema is required")

    if through_sequence is not None and (
        type(through_sequence) is not int or through_sequence < 0
    ):
        raise TrustBoundaryError("durable artifact sequence limit is invalid")

    artifact_count = connection.execute(
        "SELECT COUNT(*) FROM general_artifacts"
    ).fetchone()[0]
    sequence_count = connection.execute(
        "SELECT COUNT(*) FROM general_artifact_sequence"
    ).fetchone()[0]

    missing = connection.execute(
        "SELECT a.id FROM general_artifacts a "
        "LEFT JOIN general_artifact_sequence s ON s.artifact_id=a.id "
        "WHERE s.artifact_id IS NULL LIMIT 1"
    ).fetchone()
    orphan = connection.execute(
        "SELECT s.artifact_id FROM general_artifact_sequence s "
        "LEFT JOIN general_artifacts a ON a.id=s.artifact_id "
        "WHERE a.id IS NULL LIMIT 1"
    ).fetchone()

    if artifact_count != sequence_count or missing is not None or orphan is not None:
        raise TrustBoundaryError("durable artifact sequence is not a bijection")

    if through_sequence is None:
        rows = connection.execute(
            "SELECT s.sequence,a.id,a.issue_id,a.decision_id,a.kind,a.body "
            "FROM general_artifact_sequence s "
            "JOIN general_artifacts a ON a.id=s.artifact_id "
            "ORDER BY s.sequence"
        ).fetchall()
    else:
        rows = connection.execute(
            "SELECT s.sequence,a.id,a.issue_id,a.decision_id,a.kind,a.body "
            "FROM general_artifact_sequence s "
            "JOIN general_artifacts a ON a.id=s.artifact_id "
            "WHERE s.sequence<=? ORDER BY s.sequence",
            (through_sequence,),
        ).fetchall()

    ordered = [
        [row["sequence"], row["id"], row["issue_id"],
         row["decision_id"], row["kind"], row["body"]]
        for row in rows
    ]

    if any(type(item[0]) is not int or item[0] <= 0 for item in ordered):
        raise TrustBoundaryError("durable artifact sequence contains an invalid ordinal")

    artifact_digest = fingerprint(["general-artifact-sequence/v1", ordered])

    pairs = _learning_projection_pairs(
        connection, through_sequence=through_sequence
    )

    from .management import Management

    learning = []
    for company, classification in pairs:
        active = Management._active(
            connection,
            company,
            classification,
            through_sequence=through_sequence,
            verify_current=False,
        )
        learning.append([company, classification, active])

    learning_digest = fingerprint(["learning-active-projection/v1", learning])

    return {
        "artifact_count": len(ordered),
        "artifact_digest": artifact_digest,
        "learning_digest": learning_digest,
        "last_sequence": ordered[-1][0] if ordered else 0,
    }


def verify_artifact_sequence_structure(connection):
    table = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='general_artifact_sequence'"
    ).fetchone()
    expected_table = (
        "create table general_artifact_sequence ( sequence integer primary key autoincrement, "
        "artifact_id text not null unique references general_artifacts(id) )"
    )
    actual_table = " ".join(table["sql"].lower().split()) if table else ""
    if actual_table != expected_table:
        raise TrustBoundaryError("durable artifact sequence table definition changed")
    attestation_table = connection.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='general_artifact_sequence_attestation'"
    ).fetchone()
    expected_attestation_table = (
        "create table general_artifact_sequence_attestation ( id integer primary key check (id = 1), "
        "from_schema integer not null check (from_schema in (19,20)), "
        "artifact_count integer not null check (artifact_count >= 0), "
        "last_sequence integer not null check (last_sequence >= 0), "
        "artifact_digest text not null check (length(artifact_digest) = 64), "
        "learning_digest text not null check (length(learning_digest) = 64), created_at text not null )"
    )
    actual_attestation_table = (
        " ".join(attestation_table["sql"].lower().split()) if attestation_table else ""
    )
    if actual_attestation_table != expected_attestation_table:
        raise TrustBoundaryError("artifact sequence attestation table definition changed")
    expected = {
        "general_artifact_sequence_append": (
            "create trigger general_artifact_sequence_append after insert on general_artifacts "
            "begin insert into general_artifact_sequence (artifact_id) values (new.id); end"
        ),
        "general_artifact_sequence_no_replace": (
            "create trigger general_artifact_sequence_no_replace before insert on general_artifact_sequence "
            "when exists ( select 1 from general_artifact_sequence where artifact_id=new.artifact_id ) "
            "or ( new.sequence > 0 and exists ( select 1 from general_artifact_sequence where sequence=new.sequence ) ) "
            "begin select raise(abort, 'general artifact sequence cannot be replaced'); end"
        ),
        "general_artifact_sequence_no_update": (
            "create trigger general_artifact_sequence_no_update before update on general_artifact_sequence "
            "begin select raise(abort, 'general artifact sequence is immutable'); end"
        ),
        "general_artifact_sequence_no_delete": (
            "create trigger general_artifact_sequence_no_delete before delete on general_artifact_sequence "
            "begin select raise(abort, 'general artifact sequence is immutable'); end"
        ),
        "general_artifact_sequence_attestation_no_replace": (
            "create trigger general_artifact_sequence_attestation_no_replace "
            "before insert on general_artifact_sequence_attestation "
            "when exists ( select 1 from general_artifact_sequence_attestation where id=new.id ) "
            "begin select raise(abort, 'artifact sequence attestation cannot be replaced'); end"
        ),
        "general_artifact_sequence_attestation_no_update": (
            "create trigger general_artifact_sequence_attestation_no_update "
            "before update on general_artifact_sequence_attestation "
            "begin select raise(abort, 'artifact sequence attestation is immutable'); end"
        ),
        "general_artifact_sequence_attestation_no_delete": (
            "create trigger general_artifact_sequence_attestation_no_delete "
            "before delete on general_artifact_sequence_attestation "
            "begin select raise(abort, 'artifact sequence attestation is immutable'); end"
        ),
    }
    names = ",".join("'" + name + "'" for name in expected)
    rows = connection.execute(
        "SELECT name,sql FROM sqlite_master WHERE type='trigger' AND name IN (" + names + ")"
    ).fetchall()
    actual = {row["name"]: " ".join(row["sql"].lower().split()) for row in rows}
    if actual != expected:
        raise TrustBoundaryError("artifact sequence protection trigger definition changed")
    return True


def attest_artifact_sequence(connection, from_schema):
    verify_artifact_sequence_structure(connection)
    state = artifact_sequence_snapshot(connection)
    existing = connection.execute(
        "SELECT id FROM general_artifact_sequence_attestation WHERE id=1"
    ).fetchone()
    if existing is not None:
        raise TrustBoundaryError("artifact sequence migration attestation already exists")
    from rc3.util import now_iso
    connection.execute(
        "INSERT INTO general_artifact_sequence_attestation "
        "(id,from_schema,artifact_count,last_sequence,artifact_digest,learning_digest,created_at) "
        "VALUES (1,?,?,?,?,?,?)",
        (from_schema, state["artifact_count"], state["last_sequence"],
         state["artifact_digest"], state["learning_digest"], now_iso()),
    )
    return state
