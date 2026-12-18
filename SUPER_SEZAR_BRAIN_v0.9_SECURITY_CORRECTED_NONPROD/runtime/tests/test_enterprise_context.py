"""Enterprise context acceptance tests."""
import os,tempfile,unittest
from pathlib import Path
from rc3.independent.context import EnterpriseContext
from rc3.independent.store import Brain
class EnterpriseContextTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory(); os.chmod(self.tmp.name,0o700)
  self.brain=Brain(Path(self.tmp.name),{"op":"operator","review":"reviewer","audit":"auditor"},initialize=True,company="ACME")
  self.ctx=EnterpriseContext(self.brain)
 def tearDown(self):
  self.brain.db.close(); self.tmp.cleanup()
 def _publish(self):
  x=self.ctx.create("op","ACME","product",{"sku":"P1","unit":"case"},entity_type="product",entity_id="P1",valid_from="2026-12-01T00:00:00Z",expected_revision=0,reason="seed")
  self.ctx.approve("review","ACME",x["snapshot_id"],reason="reviewed")
  self.ctx.publish("audit","ACME",x["snapshot_id"],expected_active_revision=0,reason="publish")
  return x
 def test_migration_and_immutable_snapshot(self):
  self.assertEqual(self.brain.db.one("PRAGMA user_version")[0], 21); x=self._publish()
  got=self.ctx.get("op","ACME","product",entity_type="product",entity_id="P1")
  self.assertEqual(got["snapshot_id"],x["snapshot_id"]); self.assertEqual(got["body"]["unit"],"case")
  with self.assertRaises(Exception):
   with self.brain.db.transaction() as c: c.execute("UPDATE enterprise_context_snapshots SET body='{}' WHERE id=?",(x["snapshot_id"],))
 def test_independent_approval_and_publisher(self):
  x=self.ctx.create("op","ACME","company",{"name":"A"},reason="seed")
  with self.assertRaises(PermissionError): self.ctx.approve("op","ACME",x["snapshot_id"],reason="self")
  with self.assertRaises(PermissionError): self.ctx.publish("audit","ACME",x["snapshot_id"],expected_active_revision=0,reason="unapproved")
  self.ctx.approve("review","ACME",x["snapshot_id"],reason="ok")
  with self.assertRaises(PermissionError): self.ctx.publish("review","ACME",x["snapshot_id"],expected_active_revision=0,reason="wrong role")
 def test_company_and_stale_revision(self):
  with self.assertRaises(PermissionError): self.ctx.create("op","OTHER","company",{"name":"X"},reason="wrong tenant")
  self._publish()
  with self.assertRaises(ValueError): self.ctx.create("op","ACME","product",{"sku":"P1"},entity_type="product",entity_id="P1",expected_revision=0,reason="stale")

 def test_completeness_reports_missing_critical_context_and_persists_snapshot(self):
  self._publish()
  requirements=[
   {"dimension":"product","entity_type":"product","entity_id":"P1","required_fields":["sku","unit"],"critical":True},
   {"dimension":"company","required_fields":["name","currency"],"critical":True},
   {"dimension":"warehouse","entity_type":"warehouse","entity_id":"W1","required_fields":["capacity"],"critical":False},
  ]
  result=self.ctx.assess_completeness("op","ACME",requirements,as_of="2026-12-15T00:00:00Z")
  self.assertEqual(result["kind"],"enterprise_context_completeness/v1")
  self.assertEqual(result["result"]["status"],"PARTIAL")
  self.assertEqual(result["result"]["coverage_percent"],"33.33")
  self.assertEqual(result["result"]["critical_coverage_percent"],"50.00")
  self.assertEqual(result["result"]["decision_eligibility"],"BLOCKED_BY_INCOMPLETE_CRITICAL_CONTEXT")
  missing=[x for x in result["result"]["requirements"] if x["dimension"]=="company"][0]
  self.assertEqual(missing["reasons"],["CONTEXT_NOT_PUBLISHED","REQUIRED_FIELDS_MISSING"])
  saved=self.ctx.brain.db.one("SELECT body FROM intelligence_snapshots WHERE id=?",(result["version"],))
  self.assertIsNotNone(saved)
  from rc3.independent.intelligence import Intelligence
  self.assertEqual(Intelligence(self.brain).read("audit",result["version"])["result"],result["result"])
 def test_completeness_detects_missing_fields_and_expired_context(self):
  x=self.ctx.create("op","ACME","company",{"name":"ACME"},valid_from="2026-01-01T00:00:00Z",
                    valid_to="2026-06-01T00:00:00Z",reason="seed")
  self.ctx.approve("review","ACME",x["snapshot_id"],reason="review")
  self.ctx.publish("audit","ACME",x["snapshot_id"],expected_active_revision=0,reason="publish")
  result=self.ctx.assess_completeness("op","ACME",[
   {"dimension":"company","required_fields":["name","currency"],"critical":True}
  ],as_of="2026-12-15T00:00:00Z")
  item=result["result"]["requirements"][0]
  self.assertEqual(item["status"],"INCOMPLETE")
  self.assertIn("CONTEXT_OUTSIDE_VALIDITY",item["reasons"])
  self.assertIn("REQUIRED_FIELDS_MISSING",item["reasons"])
 def test_completeness_requires_explicit_unique_requirements(self):
  with self.assertRaises(ValueError):
   self.ctx.assess_completeness("op","ACME",[])
  requirement={"dimension":"company","required_fields":["name"]}
  with self.assertRaises(ValueError):
   self.ctx.assess_completeness("op","ACME",[requirement,requirement])


 def test_completeness_is_exposed_through_public_brain_command(self):
  from rc3.independent.__main__ import invoke
  result=invoke(self.brain,"op","context_completeness_assess",{
   "company":"ACME","requirements":[
    {"dimension":"company","required_fields":["name"],"critical":True}
   ]})
  self.assertEqual(result["kind"],"enterprise_context_completeness/v1")
  self.assertEqual(result["result"]["status"],"INSUFFICIENT")

 def test_mapping_versions_and_ambiguity(self):
  with self.assertRaises(ValueError): self.ctx.create_mapping("op","ACME","ERP","items",{"sku":"product","code":"product"},reason="ambiguous")
  a=self.ctx.create_mapping("op","ACME","ERP","items",{"sku":"product","uom":"unit"},reason="v1")
  b=self.ctx.create_mapping("op","ACME","ERP","items",{"item_code":"product","base_uom":"unit"},reason="v2")
  self.assertEqual((a["revision"],b["revision"]),(1,2))
  self.assertEqual(self.ctx.get_mapping("audit","ACME","ERP","items",revision=1)["mapping"]["sku"],"product")
