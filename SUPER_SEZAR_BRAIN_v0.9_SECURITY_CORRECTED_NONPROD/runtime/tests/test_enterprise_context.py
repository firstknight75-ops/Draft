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
  x=self.ctx.create("op","ACME","product",{"sku":"P1","unit":"case"},entity_type="product",entity_id="P1",expected_revision=0,reason="seed")
  self.ctx.approve("review","ACME",x["snapshot_id"],reason="reviewed")
  self.ctx.publish("audit","ACME",x["snapshot_id"],expected_active_revision=0,reason="publish")
  return x
 def test_migration_and_immutable_snapshot(self):
  self.assertEqual(self.brain.db.one("PRAGMA user_version")[0],16); x=self._publish()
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
 def test_mapping_versions_and_ambiguity(self):
  with self.assertRaises(ValueError): self.ctx.create_mapping("op","ACME","ERP","items",{"sku":"product","code":"product"},reason="ambiguous")
  a=self.ctx.create_mapping("op","ACME","ERP","items",{"sku":"product","uom":"unit"},reason="v1")
  b=self.ctx.create_mapping("op","ACME","ERP","items",{"item_code":"product","base_uom":"unit"},reason="v2")
  self.assertEqual((a["revision"],b["revision"]),(1,2))
  self.assertEqual(self.ctx.get_mapping("audit","ACME","ERP","items",revision=1)["mapping"]["sku"],"product")
