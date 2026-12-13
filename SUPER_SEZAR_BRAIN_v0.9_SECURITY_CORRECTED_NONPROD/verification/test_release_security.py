"""Fresh negative acceptance probes against the unchanged published candidate.
Failures are release blockers, not expected-failure decorations.
"""
import sys, pathlib, unittest, json, types, base64, os
from datetime import datetime, timezone, timedelta
from hashlib import sha256
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
B=pathlib.Path(__file__).resolve().parent
S=pathlib.Path(__file__).resolve().parents[1]
S=pathlib.Path(os.environ.get('SEZAR_TEST_SOURCE',str(S))).resolve()
sys.path[:0]=[str(S/'runtime'),str(S/'runtime/tests')]
import test_general_management_lifecycle as fixture
from rc3.independent.execution_adapter import check_receipt
from rc3.independent.data import stable
class NegativeAcceptance(unittest.TestCase):
 def setUp(self):
  self.case=fixture.ManagementAcceptance();self.case.setUp();self.addCleanup(self.case.doCleanups)
  self.brain=types.SimpleNamespace(db=types.SimpleNamespace(path=self.case.data/'brain.sqlite'),_private=lambda *a,**k:None)
  self.key=Ed25519PrivateKey.generate();pem=self.key.public_key().public_bytes(Encoding.PEM,PublicFormat.SubjectPublicKeyInfo)
  self.case.write(self.case.data/'probe.pem',pem)
  self.entry={'company':'ACME','role':'executor','adapter':'file-outbox/v1','public_key_file':'probe.pem','public_key_sha256':sha256(pem).hexdigest()}
  self.config()
  self.case.write(self.case.data/'audit_witnesses.json',{})
  self.request={'id':'request-1','body':{'decision_hash':'a'*64,'company':'ACME','adapter':'file-outbox/v1','entity_id':'branch-1'}}
  self.body={'contract':'ExecutionReceipt/v1','issuer':'probe','request_id':'request-1','decision_hash':'a'*64,'phase':'acknowledgement','occurred_at':datetime.now(timezone.utc).isoformat().replace('+00:00','Z'),'external_reference':'external-1','observation_reference':'observation-1'}
 def config(self,entry=True):
  path=self.case.data/'execution_issuers.json';r=json.loads(path.read_text());r.pop('probe',None)
  if entry:r['probe']=self.entry
  self.case.write(path,r)
 def check(self,body=None,signature=None):
  body=body or self.body
  return check_receipt(self.brain,body,signature if signature is not None else base64.b64encode(self.key.sign(stable(body).encode())).decode(),phase='acknowledgement',request=self.request,earliest=(datetime.now(timezone.utc)-timedelta(minutes=1)).isoformat().replace('+00:00','Z'))
 def reject(self,fn):
  with self.assertRaises((PermissionError,ValueError,TypeError,KeyError)):fn()
 def test_valid_positive_control(self):self.assertEqual(self.check()["receipt"],self.body)
 def test_unsigned_execution(self):self.reject(lambda:self.check(signature=''))
 def test_invalid_signature(self):self.reject(lambda:self.check(signature=base64.b64encode(bytes(64)).decode()))
 def test_tampered_signature_body(self):
  sig=base64.b64encode(self.key.sign(stable(self.body).encode())).decode();self.reject(lambda:self.check({**self.body,'external_reference':'tampered'},sig))
 def test_revoked_issuer_removed(self):self.config(False);self.reject(self.check)
 def test_expired_authority_must_fail_closed(self):
  self.entry['expires_at']='2000-01-01T00:00:00Z';self.config();self.reject(self.check)
 def test_revoked_authority_flag_must_fail_closed(self):
  self.entry['revoked']=True;self.config();self.reject(self.check)
 def test_wrong_company(self):self.entry['company']='OTHER';self.config();self.reject(self.check)
 def test_wrong_entity_decision_binding(self):self.reject(lambda:self.check({**self.body,'decision_hash':'b'*64}))
 def test_stale_execution_time(self):self.reject(lambda:self.check({**self.body,'occurred_at':'2000-01-01T00:00:00Z'}))
 def test_wrong_phase_out_of_order(self):self.reject(lambda:self.check({**self.body,'phase':'completion'}))
 def test_key_rotation_pin_failure(self):self.entry['public_key_sha256']='0'*64;self.config();self.reject(self.check)
 def test_unauthorized_approval(self):self.case.call('owner','detection_configure',{'thresholds':{'IQD':'10'},'escalation':2},error='PermissionError')
 def test_invalid_witness_key(self):
  self.case.analysis('probe');anchor=self.case.call('auditor','audit_checkpoint')['checkpoint']
  self.case.call('auditor','audit_checkpoint',{'anchor':anchor,'signature':base64.b64encode(bytes(64)).decode(),'trusted_public_key':base64.b64encode(bytes(32)).decode()},error='PermissionError')
 def test_unregistered_self_selected_witness_must_fail_closed(self):
  self.case.analysis('probe');anchor=self.case.call('auditor','audit_checkpoint')['checkpoint']
  # The supplied key has never been authorized in deployment configuration.
  self.case.call('auditor','audit_checkpoint',{'anchor':anchor,'signature':base64.b64encode(self.key.sign(stable(anchor).encode())).decode(),'trusted_public_key':base64.b64encode(self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()},error='PermissionError')
 def witness_payload(self):
  self.case.analysis('witness-probe')
  anchor=self.case.call('auditor','audit_checkpoint')['checkpoint']
  raw=self.key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
  self.case.write(self.case.data/'audit_witnesses.json',{sha256(raw).hexdigest():{'status':'ACTIVE','valid_from':'2000-01-01T00:00:00Z','expires_at':'2100-01-01T00:00:00Z'}})
  return {'anchor':anchor,'signature':base64.b64encode(self.key.sign(stable(anchor).encode())).decode(),'trusted_public_key':base64.b64encode(raw).decode()}
 def test_registered_witness_positive_control(self):
  self.assertEqual(self.case.call('auditor','audit_checkpoint',self.witness_payload())['verification'],'SIGNED_PREFIX')
 def test_revoked_witness(self):
  p=self.witness_payload();path=self.case.data/'audit_witnesses.json';r=json.loads(path.read_text());next(iter(r.values()))['status']='REVOKED';self.case.write(path,r)
  self.case.call('auditor','audit_checkpoint',p,error='PermissionError')
 def test_expired_witness(self):
  p=self.witness_payload();path=self.case.data/'audit_witnesses.json';r=json.loads(path.read_text());next(iter(r.values()))['expires_at']='2001-01-01T00:00:00Z';self.case.write(path,r)
  self.case.call('auditor','audit_checkpoint',p,error='PermissionError')
 def test_witness_rotation_old_key_removed(self):
  p=self.witness_payload();self.case.write(self.case.data/'audit_witnesses.json',{})
  self.case.call('auditor','audit_checkpoint',p,error='PermissionError')
 def test_checkpoint_truncation_and_substitution(self):
  import sqlite3
  p=self.witness_payload()
  with sqlite3.connect(self.case.data/'brain.sqlite') as db:
   db.executescript('DROP TRIGGER journal_no_delete; DROP TRIGGER audit_link_no_delete;')
   db.execute('DELETE FROM audit_links WHERE sequence>=?',(p['anchor']['sequence'],));db.execute('DELETE FROM journal WHERE sequence>=?',(p['anchor']['sequence'],))
  self.case.call('auditor','audit_checkpoint',p,error='ValueError')
  newer=self.case.call('auditor','audit_checkpoint')['checkpoint'];other=Ed25519PrivateKey.generate()
  substitution={'anchor':newer,'signature':base64.b64encode(other.sign(stable(newer).encode())).decode(),'trusted_public_key':base64.b64encode(other.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)).decode()}
  self.case.call('auditor','audit_checkpoint',substitution,error='PermissionError')
 def test_acknowledgement_replay(self):
  c=self.case;proposal,_=c.prepare('replay-probe')
  c.apply('approver','replay-probe','approve',2,{'decision_hash':proposal['decision_hash']})
  c.apply('approver','replay-probe','assign',3,{'owner':'owner','responsibilities':['fixture'],'deadline':fixture.stamp(240)})
  request=c.apply('owner','replay-probe','request',4,{'adapter':'file-outbox/v1'});c.outbox.mkdir(mode=0o700)
  c.apply('auditor','replay-probe','dispatch',5);ack=c.receipt(c.outbox/(request['id']+'.json'),'acknowledgement')
  c.apply('owner','replay-probe','acknowledge',6,ack)
  c.apply('owner','replay-probe','acknowledge',7,ack,state='DEAD')
 def test_governed_branch_units_entities_learning_duplicate_events(self):
  self.case.complete('negative-branch',entity_type='branch',negative=True)
if __name__=='__main__':unittest.main(verbosity=2)
