"""Local synthetic workload measurements, not service-level targets."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
from datetime import date

from rc3.independent.__main__ import invoke
from rc3.independent.store import Brain


def run():
    timings = {}
    with TemporaryDirectory() as folder:
        brain=Brain(Path(folder),{"op":"operator","audit":"auditor","review":"reviewer"},initialize=True,company="M")
        try:
            def step(label, actor, operation, args):
                start=perf_counter()
                value=invoke(brain,actor,operation,args)
                timings[label]=round(perf_counter()-start,6)
                return value
            day=date.today().isoformat()
            rows=[{"company":"M","product":f"S{i}","day":day,"site":"HQ","channel":"direct","currency":"USD",
                   "units":8,"planned_units":10,"revenue":80,"planned_revenue":100,"cost":60,"planned_cost":65}
                  for i in range(500)]
            detail=step("ingest_500_rows","op","ingest",{"kind":"performance","source":"synthetic",
                "rows":rows,"mapping":{k:k for k in rows[0]},"as_of":day})
            ids=[row["id"] for row in detail["records"]]
            settings={"thresholds":{"USD":"25"},"escalation":2}
            step("activate_detection","review","detection_configure",settings)
            step("aggregate_one_site","op","performance_analyze",{"company":"M","evidence_ids":ids,"dimensions":["site"]})
            step("process_one_analysis_event","audit","detection_step",{})
            sample={"value":"10","priority":1,"duration":1,"earliest":"a","latest":"d",
                    "resources":{"people":1},"requires":[],"conflicts":[],"evidence_ids":[ids[0]]}
            schedule=step("schedule_32_initiatives","op","schedule_evaluate",{"company":"M","periods":["a","b","c","d"],
                "capacities":{x:{"people":3} for x in "abcd"},"initiatives":{str(i):sample for i in range(32)},"node_budget":15000})
            step("scan_audit_chain","audit","audit_checkpoint",{})
            print(json.dumps({"elapsed_seconds":timings,"schedule_result":schedule["result"]["status"],
                              "schedule_search_nodes":schedule["result"]["nodes"]},indent=2))
        finally:
            brain.db.close()


if __name__=="__main__":
    run()
