"""Build structured audit records using the ZIP and recorded test evidence."""
import ast
from collections import Counter
from hashlib import sha1, sha256
import json
from pathlib import Path, PurePosixPath
import re
import sys
from zipfile import ZipFile

archive = Path(sys.argv[1]).resolve()
root = Path(sys.argv[2]).resolve()
logs = root / "logs"
source = "runtime/rc3/independent/"
evidence_prefix = "logs/"
VER = "VERIFIED"
PART = "PARTIALLY VERIFIED"
NO = "NOT IMPLEMENTED"
FAIL = "FAILED"
NT = "NOT TESTED"
BLOCK = "BLOCKED BY EXTERNAL DEPENDENCY"

def save(name, obj):
    (root / f"V07_{name}.json").write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n")

def digest(data):
    return sha256(data).hexdigest()

data = archive.read_bytes()
with ZipFile(archive) as z:
    regular = [info.filename for info in z.infolist() if not info.is_dir()]
    names = Counter(regular)
    duplicate_paths = sorted(path for path,n in names.items() if n > 1)
    prefix = regular[0].split("/")[0] + "/"
    assert all(name.startswith(prefix) and ".." not in PurePosixPath(name).parts for name in regular)
    members = {name.removeprefix(prefix): z.read(name) for name in regular}
    bad_crc_entry = z.testzip()
manifest = dict((filename, checksum) for checksum, filename in
                [line.split("  ",1) for line in members["SHA256SUMS"].decode().splitlines()])
rows = [{"path": name, "expected_sha256": h, "observed_sha256": digest(members[name]) if name in members else None,
         "status": "MATCH" if name in members and digest(members[name]) == h else ("MISMATCH" if name in members else "MISSING")}
        for name,h in sorted(manifest.items())]
tests = sorted(p for p in members if p.startswith("runtime/tests/test_") and p.endswith(".py"))
runtime_python = sorted(p for p in members if p.startswith("runtime/rc3/") and p.endswith(".py"))
source_files = sorted(p for p in members if Path(p).suffix in {".py",".sql",".sh"} and not p.startswith("runtime/tests/"))
all_code = sorted(p for p in members if Path(p).suffix in {".py",".sql",".sh"})
save("ARCHIVE_INTEGRITY", {
    "archive_filename": archive.name, "bytes": len(data), "archive_sha256": digest(data),
    "git_blob_sha1_of_zip_bytes_not_archive_sha256": sha1(f"blob {len(data)}\0".encode()+data).hexdigest(),
    "zip_integrity": {"result": "PASSED" if bad_crc_entry is None else "FAILED", "bad_crc_entry": bad_crc_entry},
    "root_directory": prefix.rstrip("/"), "file_count": len(regular), "directory_zip_entries": len(z.infolist())-len(regular),
    "source_code_count_excluding_test_tree": len(source_files), "source_definition": "Python, SQL and shell files outside runtime/tests; includes verification tools",
    "source_code_paths": source_files, "all_code_including_test_tree_count": len(all_code),
    "runtime_implementation_python_count": len(runtime_python), "test_file_count": len(tests), "test_paths": tests,
    "test_tree_including_initializer_count": sum(p.startswith("runtime/tests/") for p in members),
    "tree": sorted(members), "file_counts_by_top_level": dict(sorted(Counter(p.split("/")[0] for p in members).items())),
    "manifest": {"name": "SHA256SUMS", "manifest_sha256": digest(members["SHA256SUMS"]), "entries": len(rows),
                 "matched": sum(row["status"]=="MATCH" for row in rows), "details": rows,
                 "missing": sorted(set(manifest)-set(members)), "extra_excluding_manifest": sorted(set(members)-set(manifest)-{"SHA256SUMS"}),
                 "mismatched": [row["path"] for row in rows if row["status"]=="MISMATCH"], "duplicate_zip_paths": duplicate_paths}
})
assert len(rows)==72 and all(row["status"]=="MATCH" for row in rows)

def parse_test(path):
    content = path.read_text(errors="replace")
    summary = re.search(r"Ran (\d+) tests? in ([\d.]+)s",content)
    observed = Counter(re.findall(r"^test_.*?\) \.\.\. (ok|FAIL|ERROR|skipped(?: [^\n]+)?|expected failure|unexpected success)",content,re.M))
    if not summary:
        return {"suite_summary_complete": False, "observed_case_lines_before_stop": dict(observed), "duration_s": None}
    end = re.search(r"^(?:FAILED|OK)\s*\(([^\n)]+)\)",content,re.M)
    counts = {key:int(n) for key,n in re.findall(r"(\w+)=([0-9]+)",end[1] if end else "")}
    discovered = int(summary[1])
    failure, error, skip, expected, unexpected = (counts.get(k, 0) for k in
        ("failures","errors","skipped","expected failures","unexpected successes"))
    loader_errors = len(set(re.findall(r"^ERROR: .+ \(unittest\.loader\._FailedTest\.",content,re.M)))
    return {"suite_summary_complete": True, "unittest_reported": discovered,
            "concrete_test_cases_discovered": discovered-loader_errors,
            "passed": discovered-failure-error-skip-expected-unexpected,
            "failed": failure, "errors": error, "skipped": skip, "blocked": None if loader_errors else 0,
            "blocked_import_modules_lower_bound": loader_errors, "expected_failures":expected,
            "unexpected_successes":unexpected, "duration_s":float(summary[2])}

commands = json.loads((root/"command-results.json").read_text())
for row in commands:
    if any(label in row["name"] for label in ("unit","targeted")):
        row["unittest"] = parse_test(root/row["log"])
supplemental = []
for label,argv in [
    ("final-blocker-targeted-repeat","-m unittest -v tests.test_phase1_approval_integrity tests.test_phase1_verify_stack tests.test_phase1_security_scan_rc3 tests.test_phase1_data_understanding tests.test_phase1_learning_adoption tests.test_phase1_management_effectiveness tests.test_phase1_market_intelligence tests.test_phase1_trust_workspace"),
    ("rc4-phase1-discovery","timeout 50s env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD work/venv/bin/python -m unittest discover -s tests -t . -p 'test_phase1_*.py' -v"),
    ("final-blocker-phase1-discovery","timeout 50s env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=$PWD work/venv/bin/python -m unittest discover -s tests -t . -p 'test_phase1_*.py' -v"),
]:
    log = logs/(label+".log")
    if log.exists():
        supplemental.append({"name":label,"command":argv,"log":"logs/"+log.name,"unittest":parse_test(log),
                             "final_output":log.read_text(errors="replace").splitlines()[-6:]})
coverage_line = re.search(r"^TOTAL\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)\s+(\d+)%", (logs/"v07-coverage.log").read_text(),re.M)
cli_summary = [json.loads(line) for line in (logs/"audit-cli.log").read_text().splitlines() if line.startswith("{")][-1]
save("TEST_RESULTS", {"v07_unit_primary":parse_test(logs/"v07-unit.log"), "v07_unit_clean_repeat":parse_test(logs/"v07-unit-clean-repeat.log"),
    "v07_package_verification_scripts_count":8, "v07_supplemental_cli":cli_summary,
    "coverage": {"scope":"runtime rc3; unit runner only, branch mode; subprocess coverage not collected",
                 "statements":int(coverage_line[1]),"missed_statements":int(coverage_line[2]),
                 "branch_inclusive_report_percent":int(coverage_line[5]),"report":"logs/v07-coverage.log"},
    "commands":commands, "supplemental_comparator_runs":supplemental,
    "installation":{"command":"python -m venv work/venv; work/venv/bin/python -m pip --disable-pip-version-check --retries 0 --timeout 8 install -r requirements.lock.txt",
                    "dependency_check":"logs/pip-check.log","install":"logs/install.log","freeze":"logs/dependencies.log",
                    "wheel_hashes":"logs/dependency-wheel-sha256.log"},
    "exclusions":["v0.7 has 35 unittest cases, each run is reported independently.",
                  "Historical package logs are not included in test counts.",
                  "Comparator suites exercise their own source, never candidates for running unchanged against v0.7.",
                  "verify_overlay.sh targets an older legacy archive and mapping; outside v0.7 independent runtime.",
                  "sign_evidence_export.py is a utility, not a test.",
                  "Production sources, second physical server and second DB adapter unavailable."],
    "repeatability_tools":["tools/audit_cli.py","tools/run_suites.py","tools/build_evidence.py"]})

UNIT="logs/v07-unit.log"
CLI="logs/audit-cli.log"
OPS="logs/verify_representative_integration.log"
CYCLE="logs/verify_workflow_cli.log"
LEARN="logs/verify_cli_learning.log"
FORECAST="logs/verify_forecast_cli.log"
def refs(log,*cases):
    return {"log":log,"cases":list(cases)}

# Source inventory is extracted from the shipped Python AST and SQL statements.
def python_symbols(path):
    tree=ast.parse(members[path].decode())
    records=[]
    for item in tree.body:
        if isinstance(item,ast.ClassDef) and not item.name.startswith("_"):
            records.append({"class":item.name,"line":item.lineno,"methods":[{"method":m.name,"line":m.lineno}
                        for m in item.body if isinstance(m,ast.FunctionDef) and not m.name.startswith("_")]})
        if isinstance(item,ast.FunctionDef) and not item.name.startswith("_"):
            records.append({"function":item.name,"line":item.lineno})
    return records

tables={}
for file,data in members.items():
    if file.startswith(source) and file.endswith(".sql"):
        for table in re.findall(rb"(?i)CREATE TABLE (?:IF NOT EXISTS )?(\w+)",data):
            tables[table.decode()]=file

domain_specs = [
("D01","Data understanding","data.py store.py authority.py operations.py","evidence signed_exports","ingest ingest_csv ingest_signed_csv","D08 D13","Schema/mapping, source digest, lineage, stale/conflicting/duplicate input gates. Fixed record kinds; no broad discovery/versioned ontology.", refs(UNIT,"test_csv_conflicting_batches_and_market_trend","test_approved_issuer_rejects_altered_out_of_scope_and_expired_batches")),
("D02","Analysis","analytics.py intelligence.py","evidence intelligence_snapshots","compare scenarios performance_analyze","D01 D08 D13","Currency-separated dimensional profit, price/volume/interaction bridge and directional signals. No causal commercial analytics engine.", refs(UNIT,"test_performance_reconciles_and_separates_currencies")),
("D03","Knowledge","catalog.py store.py","catalog_entries active_skills evidence decisions","catalog_create catalog_change catalog_retrieve","D04 D05 D08 D13","Contextual knowledge, publish/conflict/validity and pinned provenance. Restricted decision kinds and rule shape.",refs(UNIT,"test_contextual_knowledge_changes_decision_conflict_expiration_and_replay")),
("D04","Skills","catalog.py deployment.py engine.py ../edksl/methods.py","catalog_entries active_skills decisions","catalog_create catalog_change skill_promote recommend","D03 D05 D13 D14","Execution handlers are fixed inventory and credit logic; promotion pins authorized signature and validates outputs. No general plug-in execution/dependency runtime.",refs(UNIT,"test_signed_skill_promotion_and_case_backed_credit_learning")),
("D05","Decision","engine.py store.py intelligence.py portfolio.py workflow.py","decisions decision_workflows decision_workflow_events intelligence_snapshots","recommend strategic_evaluate portfolio_evaluate workflow_event","D01 D03 D04 D08 D09 D13","Managed inventory/credit and standalone normalized scenario evaluation, hard limits and exact bounded bundles. Scenario output cannot enter governed approval/execution.",refs(CLI,"scenario-evaluation","draft rejects strategic_scenario","portfolio-optimum","capacity-limit")),
("D06","Explanation","engine.py intelligence.py store.py __main__.py","decisions intelligence_snapshots","explain replay strategic_explain","D05 D08","Historic explanatory projections and independent strategic read-out; no general explanatory record for all decision stages.",refs(CLI,"scenario-explanation","replay-decision","restore-and-replay")),
("D07","Forecasting","forecast.py model_governance.py","forecast_versions forecast_model_proposals active_forecast_models evidence","forecast_create forecast_score forecast_model_propose forecast_model_change forecast_operational","D01 D08 D10 D13","Moving-average/linear/weekly naive, prior-only metrics and separate controlled model track. No full intervals/hierarchies/monitoring for every domain.",refs(UNIT,"test_linear_and_weekly_business_forecasting","test_forecast_model_approval_publication_and_rollback")),
("D08","Evidence and confidence","authority.py data.py store.py","evidence signed_exports decisions","ingest_signed_csv replay","D01 D13 D14","Signed receipt admission, registered issuer and content hashes, lineage and conservative confidence messages. No calibrated multidimensional confidence.",refs(CLI,"invalid-execution-signature","modified-signed-execution-payload","wrong-hash-signed-source-intake")),
("D09","Issues and cases","operations.py workflow.py orchestration.py","management_cases decision_workflows workflow_inbox","case_create case_change case_summary workflow_event","D05 D08 D13","Assigned case uses an existing decision ID. Explicit human responsibility, reviewer and measured closure. Issue detection/case initiation before decision is disconnected.",refs(CLI,"assign-responsibility","case-approved","measure","close")),
("D10","Learning","store.py model_governance.py catalog.py","proposals active_policy active_credit_policy forecast_model_proposals active_forecast_models catalog_entries","propose learning monitor forecast_model_change","D04 D05 D07 D09 D13","Managed case-linked policy learning and rollback; forecast changes maintain a separate publication. General cross-domain governance and evidence-driven proposal generation remain open.",refs(LEARN,"baseline, adoption, rollback")),
("D11","Management effectiveness","quality.py operations.py","decision_quality_reviews intelligence_snapshots management_cases","quality_review quality_report case_summary","D05 D08 D09","Frozen review and later delta with unknown external factors. Case summary; comprehensive management-effectiveness attribution absent.",refs(CLI,"ex-ante-review","quality-after-outcome")),
("D12","Market","analytics.py data.py authority.py","evidence signed_exports","market_trend compare ingest_signed_csv","D01 D08 D13","Price trends per market evidence and representative signed inputs. Live connectivity and broader impact attribution absent.",refs("logs/verify_signed_source_cli.log","market receipt and change")),
("D13","Governance","deployment.py operations.py workflow.py orchestration.py store.py","deployment_scope mfa_counters journal workflow_inbox decision_workflows","health workflow_event workflow_enqueue workflow_step backup","D05 D08 D09 D14","Roles, company-bound deployment, explicit revisions, approval, audit and durable workflow queue. General event orchestration and tamper-evident audit chain absent.",refs(CLI,"company-principal-outside","approve rejects operator","sqlite-state")),
("D14","Security and Trust","trust.py entitlement.py deployment.py authority.py __main__.py","trust_requests mfa_counters signed_exports journal","trust health ingest_signed_csv","D08 D13","Local hash-token/MFA, file permissions, offline license and encrypted HTTPS mapping. Platform defaults, actual isolation, network egress control and provider acceptance require deployment.",refs(OPS,"provider_failure_closed","provider_received_only_pseudonyms_for_protected_names")),
]
inventory=[]
for label,domain,paths,ts,cli,deps,detail,proof in domain_specs:
    files=[str(PurePosixPath(source+p)) if not p.startswith("../") else "runtime/rc3/" + p[3:] for p in paths.split()]
    inventory.append({"domain":label,"name":domain,"implementation":"operational_bounded",
                      "acceptance":PART,"files":[{"path":p,"public_interfaces":python_symbols(p)} for p in files],
                      "database":[{"table":t,"schema":tables[t]} for t in ts.split()],
                      "contract":"contracts/brain.cli.v1.schema.json","operations":cli.split(),
                      "domain_dependencies":deps.split(),"findings":detail,"evidence":[proof]})
save("IMPLEMENTATION_INVENTORY", {"domains":inventory, "entrypoints":{"CLI":"runtime/rc3/independent/__main__.py",
                           "HTTP service":None,"database_adapter":"runtime/rc3/db.py"},
                           "contract_files":sorted(p for p in members if p.startswith("contracts/")),
                           "schema_files":sorted(p for p in members if p.startswith(source+"schema"))})

def requirement(id, title, status, detail, *proof):
    return {"id":id,"requirement":title,"status":status,"finding":detail,"evidence":list(proof)}

gate_specs=[
requirement("A","Source inventory",PART,"Current ZIP and source comparison identities confirmed. Parent RC3 provenance, V4 settlement and component redistribution evidence remain open.","V07_ARCHIVE_INTEGRITY.json","V07_VERSION_COMPARISON.json","provenance/SUPER_SEZAR_BRAIN_GATE_A_RECONCILIATION_ADDENDUM.md"),
requirement("B","Source reconciliation",PART,"Positive component comparisons and audit inventory available. Complete component selection and compatibility resolution unapproved.","V07_IMPLEMENTATION_INVENTORY.json","V07_VERSION_COMPARISON.json"),
requirement("C","Contracts and scope approval",PART,"Approved UIA design plus CLI contracts; scoped deliverable lacks acceptance of general decision-lifecycle/adapter contract and independent deployment scope.","contracts/brain.cli.v1.schema.json","V07_INTELLIGENCE_CYCLE_RESULTS.json"),
requirement("D","Component approval",PART,"Scoped runtime and targeted comparator suites pass with known broader gaps. No D01–D14 approval packet or selected component promotion decision.",UNIT,"V07_VERSION_COMPARISON.json"),
requirement("E","Unified rebuild",PART,"Runnable package, schema 7 and preserved replay across V4 and V6. Multiple analytic outputs lack an approved operational workflow input.","logs/verify_v4_upgrade.log","logs/verify_v6_upgrade.log",CLI),
requirement("F","Independent verification",PART,"Clean reproducibility, interface and domain tests, local backup and provider fixture available. Second adapter, physical servers and UIA end-to-end gaps remain.",UNIT,OPS,"V07_INTELLIGENCE_CYCLE_RESULTS.json"),
requirement("G","Unified release",PART,"Unsigned manifest and runnable NONPROD archive. Release authorization and fully accepted counterpart deployment absent.","V07_ARCHIVE_INTEGRITY.json","V07_SECURITY_RESULTS.json")
]
requirements = [
requirement("UIA02-01","General event orchestration",PART,"Forecast operates independently; inbox handles decision events, revisions, causal order and failure. Evidence/context-triggered rescheduling across domains absent.",UNIT),
requirement("UIA02-02","Strategic alignment",PART,"Scoped lexicographic scoring and exclusion work; strategy input is caller-supplied and the result stays outside managed approval.",CLI,UNIT),
requirement("UIA02-03","Conflict and dependency",PART,"Explicit mutual exclusions and cycle detection work in bounded bundles; open-ended conflict analysis or time-bound scheduling absent.",CLI,UNIT),
requirement("UIA02-04","30-case timed portfolio",NO,"Portfolio explicitly rejects a seventeenth decision; no time slots, deadline constraints, or multi-period allocation.",CLI,source+"portfolio.py:10"),
requirement("UIA02-05","Decision quality and outcomes",PART,"Immutable ex-ante review and separate measured outcome; documented shocks and attribution and their propagation to learning absent.",CLI,source+"quality.py:40"),
requirement("UIA02-06","Storage adapter equivalence",NO,"SQLite is the only implementation. The second adapter required for the acceptance experiment is absent.","runtime/rc3/db.py",source+"store.py"),
requirement("UIA03-01","Context concurrency/invalidation",PART,"Stale workflow revisions, priority and dependency handling tested. Cross-domain invalidation and in-flight old-context cancellation absent.",UNIT,source+"orchestration.py:56"),
requirement("UIA03-02","Reproducible normalization and hard constraints",PART,"The score/constraints test ranks alternatives correctly. Separate approval, fixed context version and entire acceptance experiment pending.",UNIT,CLI),
requirement("UIA03-03","Opportunity cost for competing bundles",VER,"A value-60 request competes with dependent bundle worth 90; verified opportunity cost 30 and tested capacity and exclusion variants.",CLI,source+"portfolio.py:10"),
requirement("UIA03-04","Supersession and execution race",PART,"Stale competing review and superseded workflow tested; external dispatch handoff, atomic replace-and-promote and unknown execution settlement absent.",UNIT,source+"workflow.py:79"),
requirement("UIA03-05","Separate promotion tracks",PART,"Forecast promotion and rollback operate separately from legacy policy. General cross-track matrix for every skill/knowledge/policy artifact incomplete.",UNIT,LEARN),
requirement("OPS-01","Standalone CLI, state and restart",VER,"Fresh installed Python environment initialized schema 7 and independent subprocesses completed scoped workflow and backed-up replay.",CLI,CYCLE),
requirement("OPS-02","Two physical hosts",BLOCK,"Only one audit host; loopback HTTPS uses distinct processes.",OPS),
requirement("OPS-03","Live ERP, market and AI",BLOCK,"Authorized endpoints and credentials unavailable. Local fixture and signed CSV are representative.",OPS,"logs/verify_signed_source_cli.log"),
requirement("OPS-04","Native HTTP service in v0.7",NO,"No HTTP service shipped in v0.7; outgoing HTTPS is a Trust client.",source+"__main__.py",source+"trust.py"),
requirement("OPS-05","Production authorization",NT,"No production tests, keys or promotion in this audit.","V07_SECURITY_RESULTS.json"),
requirement("EXEC-01","Verified receipt controls in bounded workflow",VER,"Invalid signature and edited CSV rejected; wrong signed decision digest accepted only as source intake then rejected at workflow binding, duplicate/replay handled idempotently or rejected.",CLI,source+"authority.py",source+"workflow.py:107"),
requirement("EXEC-02","Verified determination of external action",PART,"Issuer signature verifies the claim and matching hash/ref; no external execution proof or API reconciliation. Manually supplied ref allowed unless strict evidence mode.","docs/INTELLIGENCE_V7.md",CLI),
requirement("CYCLE-01","Complete end-to-end general intelligence cycle",FAIL,"Black-box scenario generates valid recommendation and explanation, but draft rejects its kind. Scoped inventory cycle succeeds with human assignment and outside execution evidence.",CLI,CYCLE)
]
save("UIA_ACCEPTANCE_MATRIX",{"allowed_statuses":[VER,PART,NO,FAIL,NT,BLOCK],"overall":PART,
    "D01_D14":[requirement(d["domain"],d["name"],d["acceptance"],d["findings"],*d["evidence"]) for d in inventory],
    "A_G":gate_specs,"acceptance_experiments_and_gate_requirements":requirements,
    "production_authorization":"LOCKED"})

cycle_rows = [
("DATA → UNDERSTANDING",VER,"Brain.ingest/intake or ingest_signed","mapped CSV or rows; operator; issuer if signed","validated records with lineage/fingerprint, evidence and signed_exports","bad schema, duplicate/conflict or invalid authority prevents admitted evidence","analysis consumes evidence IDs",["intake-performance","invalid-execution-signature"]),
("UNDERSTANDING → ANALYSIS",VER,"Intelligence.performance","normalized evidence IDs, company and dimensions; operator/reviewer/auditor","currency-separated immutable snapshot; intelligence_snapshots","wrong evidence type/company rejects; no result committed","snapshot is usable for inspection, not by issue creation",["performance-snapshot"]),
("ANALYSIS → ISSUE",NO,"none for general analysis","analysis snapshot has no accepted issue-creation contract","no automatically opened case or issue from analysis","caller must intervene","case_create requires an existing decision_id; the order is reversed",["performance-snapshot","assign-responsibility"]),
("ISSUE → DECISION",PART,"DecisionWorkflow and Brain._current_trace","draft uses inventory/credit evidence; operator","decisions trace and checksum, decision_workflows plus events","scenario kind rejects; stale/invalid states reject","hard-coded evaluator consumes original evidence, not an upstream issue or analytics result",["evaluate","draft rejects strategic_scenario","replay-decision"]),
("DECISION → RESPONSIBILITY",VER,"workflow approval and Cases.create/change","recommended decision, reviewer, separately assigned operator","management_cases tied to decision and governed transitions","wrong role refused; missing approval blocks later case processing","case consumes actual saved decision and reviewer approval",["approve rejects operator","assign-responsibility","case-approved"]),
("RESPONSIBILITY → EXECUTION",PART,"DecisionWorkflow.apply/record_execution","approved revision, operator, external reference and optional signed receipt","executed workflow and idempotency receipt; signed_exports/evidence","premature, wrong digest, bad signature and replays rejected or safely replayed","external execution is injected as a signed fixture, no dispatch or real ERP reconciliation",["record_execution before approval","signed-execution-intake","duplicate-signed-source-intake"]),
("EXECUTION → OUTCOME",VER,"Cases.change and workflow evaluate_outcome; Quality.report","measurement evidence for same entity/date and case; assigned operator then reviewer","case closed and workflow OUTCOME_EVALUATED, quality report reconciles delta","unclosed case fails; ex-ante review preserved","uses actual case outcome and saved workflow in test fixture",["measure","close","quality-after-outcome"]),
("OUTCOME → LEARNING",PART,"Brain.propose/change","closed linked case result plus operator-written candidate policy and checks; separate reviewer promotes","proposal/version; active pointer and journal; rollback tested separately","missing/ineligible outcome or incompatible baseline rejected","managed outcome is consumed; proposal generation is manual and bounded to two decision types",["learning-proposal"]),
]
save("INTELLIGENCE_CYCLE_RESULTS",{"scope":"real CLI processes, disposable real SQLite and test-only cryptographic fixtures; no application, no gateway",
    "complete_general_cycle":False,"bounded_inventory_cycle":"operational to learning proposal; source of signed execution and outcome was a fixture",
    "transitions":[{"transition":a,"status":b,"component":c,"input_and_authorization":d,"output_persistence":e,
                    "failure_handling":f,"actual_link":g,"evidence":[refs(CLI,*h)]} for a,b,c,d,e,f,g,h in cycle_rows],
    "activation_and_rollback_evidence":refs(LEARN,"independent scoped learning adoption and rollback"),
    "failure_or_disconnection":"CLI refused a real strategic snapshot as a workflow draft with ValueError. Analysis and decision lifecycle have separate input contracts."})

controls = [
requirement("SEC-01","Authentication and MFA",PART,"Private token hashes, constant-time comparison and configured TOTP with counter consumption. Missing/foreign token and MFA replay tests pass. MFA is optional by deployment.",CLI,UNIT,source+"__main__.py:119",source+"deployment.py:65"),
requirement("SEC-02","RBAC and company boundary",VER,"Local bound DB: foreign principal, incorrect permissions and cross-company operations rejected in covered scenarios.",CLI,UNIT,source+"store.py:97"),
requirement("SEC-03","Database, access and secrets",PART,"POSIX owner/mode checks exercise denial; auth registry hash, encrypted MFA/Trust secrets. Evidence and backup remain ordinary private SQLite; at-rest volume encryption/key lifecycle are deployment controls.",CLI,source+"store.py:89",source+"deployment.py",source+"trust.py:58"),
requirement("SEC-04","Signed evidence and execution notifications",VER,"Invalid signature, changed content, wrong decision hash, duplicate intake and repeat transition exercised. Scope covers local authorized fixture publisher and workflow linkage.",CLI,source+"authority.py:23",source+"workflow.py:107"),
requirement("SEC-05","Offline licensing",PART,"Unlicensed required mode denied; unit and signed-source scripts cover valid and invalid offline grants. Enforcing a grant is configuration/CLI dependent; production issuer and DR not audited.",CLI,UNIT,"logs/verify_signed_source_cli.log"),
requirement("SEC-06","AI Trust fail-closed",PART,"Actual HTTPS loopback receives pseudonymized records, preserves facts, provider loss fails closed. Unit fake transports are supplementary only; no live provider/physical isolation/network egress assurance.",OPS,"logs/verify_runtime.log",CLI),
requirement("SEC-07","Journal integrity",PART,"SQLite append-only triggers exist and actual metadata observed. No cryptographic chain/sealed external anchor in v0.7; local write controls depend on owner filesystem and database.",CLI,source+"schema.sql:16",source+"store.py:110"),
requirement("SEC-08","Supply-chain",PART,"Installed exact pinned versions, pip check and recorded downloaded wheel hashes. Requirements file has versions without required package hashes; ZIP manifest unsigned. No signed SBOM or live advisory/rights verification.", "logs/install.log","logs/pip-check.log","logs/dependency-wheel-sha256.log","requirements.lock.txt"),
requirement("SEC-09","Sensitive data exposure",PART,"Observed POSIX and mapping protections and documented risks; provider sees preserved business values permitted by the Trust contract. No deployment-level egress, redaction, direct provider credentials or data-retention assurance.",OPS,CLI,source+"trust.py:121"),
requirement("SEC-10","Production authorization and keys",NT,"Only ephemeral fixture keys were created. Real keys, production configuration and network boundary testing are outside the evidence.",CLI)
]
save("SECURITY_RESULTS",{"scope":"defensive audit of the supplied offline NONPROD source; real HTTPS loopback is a representative provider",
    "controls":controls,"remaining_high_priority":["Trust deployment/system egress controls","Independent execution truth and signed receipt chronology against the approval",
        "Tamper-evident audit anchoring","Mandatory production profile and key management","Reproducible, signed dependency provenance and licenses"],
    "execution_negative_cases":refs(CLI,"invalid-execution-signature","modified-signed-execution-payload","wrong-hash-signed-source-intake",
        "duplicate-signed-source-intake","record_execution retries","new-replay"),
    "audit_caveat":"A valid publisher signature asserts a claim; it does not independently prove the actual external action or publisher-side event identity."})

def archive_map(path, depth):
    with ZipFile(path) as z:
        bad = z.testzip()
        return {"/".join(name.split("/")[depth:]):z.read(name) for name in z.namelist() if not name.endswith("/")},bad

def locate(pattern):
    return next(archive.parent.glob(pattern))

sources = {
 "brain_v5": (locate("library-read-*/*ENGINEERING_V5.zip"),1,"brain-v5-unit"),
 "rc4_standalone": (locate("library-read-*/*STANDALONE*.zip"),2,"rc4-targeted"),
 "final_blocker_original": (locate("library-read-*/*CLOSURE*NONPROD.zip"),2,"final-blocker-targeted-repeat"),
 "unified_candidate_v6": (locate("SUPER_SEZAR_BRAIN_UNIFIED_CANDIDATE_NONPROD.zip"),1,"verify_v6_upgrade"),
}
comparison = {}
for label,(p,depth,log) in sources.items():
    records,bad = archive_map(p,depth)
    comparison[label] = {"archive":p.name,"bytes":p.stat().st_size,"sha256":digest(p.read_bytes()),
                         "zip_crc":"FAILED" if bad else "PASSED","file_count":len(records),
                         "current_run":"logs/"+log+".log"}
    if label in ("brain_v5","unified_candidate_v6"):
        old_paths = {k for k in records if k.startswith("runtime/rc3/")}
        new_paths = {k for k in members if k.startswith("runtime/rc3/")}
        comparison[label]["runtime_delta"] = {"new":sorted(new_paths-old_paths),
           "removed":sorted(old_paths-new_paths),"modified":sorted(k for k in old_paths&new_paths if records[k]!=members[k]),
           "byte_identical":sorted(k for k in old_paths&new_paths if records[k]==members[k])}
        def test_names(files):
            return {(k,node.name) for k,b in files.items() if k.startswith("runtime/tests/test_") and k.endswith(".py")
                    for node in ast.walk(ast.parse(b.decode())) if isinstance(node,ast.FunctionDef) and node.name.startswith("test_")}
        comparison[label]["test_identity_delta"] = {
            "previous":len(test_names(records)),"retained":len(test_names(records)&test_names(members)),
            "absent":sorted(test_names(records)-test_names(members))}
    if label == "final_blocker_original":
        historical=json.loads(records["phase1_docs/FINAL_BLOCKER_CLOSURE_MANIFEST.json"])
        v4=json.loads(records["phase1_docs/PHASE1_BASELINE_FREEZE_V4.json"])["files"]
        compare_map = lambda index: {"entries":len(index),
            "missing":[key for key in index if key not in records],
            "different":[key for key,expected in index.items() if key in records and digest(records[key])!=expected]}
        comparison[label]["manifest"] = compare_map(historical["files"])
        comparison[label]["freeze_v4"] = compare_map(v4)
        comparison[label]["parent_archive_expected"] = historical["parent_release"]
save("VERSION_COMPARISON",{"source_identities":comparison,
    "v07_additions":["immutable operational/performance and strategy snapshots","bounded dependency-aware portfolio and opportunity cost",
                     "trend/seasonal forecasts and separate model selection governance","workflow inbox, ex-ante quality and signed execution claim binding"],
    "retained":["All Brain v5 test identities and all accepted V6 test identities", "independent CLI, ingest, recommendations, case, governed policy learning, Trust, signing and historical replay"],
    "detected_regressions_in_v07_applicable_suite":[],
    "retention_caveat":"Passing existing tests is evidence of the covered behavior only. Features in RC4/Final Blocker were not all present in Brain v5 or v6.",
    "verified_earlier_strengths":[
      {"source":"RC4","files":["rc3/orchestration/unified.py","rc3/service.py","rc3/backup.py","rc3/analytics/engine.py","rc3/forecast/engine.py","rc3/learning/operational.py","rc3/governance/admin.py"],
       "verified":"Standalone HTTP, broader data/analytics-to-case/decision coordination, forecast intervals and reconciliation, published learning across rules/skills/forecasts/decisions, backup hash and audit chain.",
       "current_log":"logs/rc4-targeted.log","limits":"Different contracts/schema, no comprehensive normative UIA verification, resource warnings in ops tests; broader Phase 1 suite has browser infrastructure failure."},
      {"source":"Final Blocker ORIGINAL","files":["rc3/data/ingest.py","rc3/learning/installer.py","rc3/trust/guard.py","rc3/verify_stack.py","phase1_docs/FINAL_BLOCKER_CLOSURE_MANIFEST.json"],
       "verified":"Standalone component tests for source discovery, consumer artifact adoption and rollback, audit chain and Trust transformation/restore guards, governance approval validation; subsequent suite after installing matching numeric dependencies succeeds.",
       "current_log":"logs/final-blocker-targeted-repeat.log","limits":"V4 drift and unverified declared parent provenance remain; broader Phase 1 suite has browser infrastructure failure."}],
    "architecture_conflicts":["v07 uses brain.cli/v1 and independent SQLite schema 7; RC4 delivers HTTP and its separate rc3_* migrations/contracts.",
                              "Final Blocker includes verifier, service and integration layers absent in the v07 package. Using its test count cannot validate v07.",
                              "General strategy/portfolio results and managed decision IDs are separate stores/contracts in v07."],
    "conclusion":"v0.7 is the strongest continuation of the scoped Brain v5/V6 CLI line in the reviewed evidence. No global strongest candidate is established: RC4 demonstrated broader integrated HTTP/domain orchestration and Final Blocker demonstrated distinct governance/Trust evidence."})
