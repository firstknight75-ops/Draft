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


def verify_database(connection):
    if connection.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        raise TrustBoundaryError("database integrity check failed")
    version = connection.execute("PRAGMA user_version").fetchone()[0]
    if version >= 8:
        # Backup/restore must preserve the immutable lesson lifecycle ledger and
        # its mutable active index as one coherent state. SQLite's online backup
        # preserves rowids, which are the ordering key used by Management._active.
        from .management import Management
        try:
            pairs = connection.execute(
                "SELECT company,classification FROM active_issue_lessons "
                "UNION SELECT i.company,json_extract(a.body,'$.classification') "
                "FROM general_artifacts a JOIN management_issues i ON i.id=a.issue_id "
                "WHERE a.kind='LearningProposal/v1' "
                "AND json_extract(a.body,'$.track')='issue_advisory/v1' "
                "AND json_extract(a.body,'$.classification') IS NOT NULL "
                "UNION SELECT i.company,json_extract(i.body,'$.classification') "
                "FROM general_artifacts a JOIN management_issues i ON i.id=a.issue_id "
                "WHERE a.kind IN ('LearningPublication/v1','LearningRollback/v1') "
                "AND json_extract(i.body,'$.classification') IS NOT NULL "
                "ORDER BY company,classification"
            ).fetchall()
            for row in pairs:
                Management._active(connection, row["company"], row["classification"])
        except (KeyError, TypeError, ValueError, sqlite3.DatabaseError) as exc:
            raise TrustBoundaryError("learning publication/rollback recovery integrity check failed") from exc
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
