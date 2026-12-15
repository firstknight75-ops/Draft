"""Versioned, immutable, company-scoped enterprise context and ERP field maps."""
from datetime import datetime, timezone
import json
from .data import fingerprint, stable
from .entitlement import utc

DIMENSIONS={"company","organization","role","product","customer","supplier","branch","warehouse","budget","plan","objective","kpi","policy"}
def _text(v,n,limit=128):
    if not isinstance(v,str) or not v.strip() or len(v)>limit: raise ValueError("invalid "+n)
    return v.strip()
def _now(): return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00","Z")
def _time(v,n):
    _text(v,n,64); return utc(v).isoformat().replace("+00:00","Z")

class EnterpriseContext:
    def __init__(self,brain): self.brain=brain
    def _company(self,c):
        if not self.brain.company or c!=self.brain.company: raise PermissionError("company boundary")
        return c
    def _scope(self,d,t,i):
        _text(d,"dimension")
        if d not in DIMENSIONS: raise ValueError("unsupported context dimension")
        t="" if t is None else _text(t,"entity_type"); i="" if i is None else _text(i,"entity_id")
        if bool(t)!=bool(i): raise ValueError("entity_type and entity_id must be supplied together")
        return t,i
    def _event(self,c,company,sid,action,actor,expected,reason,created):
        p=c.execute("SELECT event_hash FROM enterprise_context_events WHERE company=? ORDER BY sequence DESC LIMIT 1",(company,)).fetchone()
        previous=p["event_hash"] if p else "0"*64
        body={"company":company,"snapshot_id":sid,"action":action,"actor":actor,"expected_revision":expected,"reason":reason,"previous_hash":previous,"created_at":created}
        digest=fingerprint(["enterprise-context-event/v1",body])
        c.execute("INSERT INTO enterprise_context_events(company,snapshot_id,action,actor,expected_revision,reason,previous_hash,event_hash,created_at) VALUES(?,?,?,?,?,?,?,?,?)",(company,sid,action,actor,expected,reason,previous,digest,created))
    def create(self,actor,company,dimension,body,*,entity_type=None,entity_id=None,valid_from=None,valid_to=None,expected_revision=None,reason):
        self.brain.require(actor,"operator","reviewer"); company=self._company(company)
        t,i=self._scope(dimension,entity_type,entity_id); start=_time(valid_from or _now(),"valid_from")
        end=_time(valid_to,"valid_to") if valid_to is not None else None
        if end and utc(end)<=utc(start): raise ValueError("invalid validity interval")
        reason=_text(reason,"reason",1000)
        if not isinstance(body,dict) or not body: raise ValueError("context body must be a non-empty object")
        encoded=stable(body)
        if len(encoded.encode("utf-8"))>1048576: raise ValueError("context body exceeds size limit")
        with self.brain.db.transaction() as c:
            current=c.execute("SELECT COALESCE(MAX(revision),0) revision FROM enterprise_context_snapshots WHERE company=? AND dimension=? AND entity_type=? AND entity_id=?",(company,dimension,t,i)).fetchone()["revision"]
            if expected_revision is not None and (type(expected_revision) is not int or expected_revision!=current): raise ValueError("stale context revision")
            revision=current+1; digest=fingerprint(body); sid=fingerprint(["enterprise-context/v1",company,dimension,t,i,revision,start,end,encoded]); now=_now()
            c.execute("INSERT INTO enterprise_context_snapshots VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",(sid,company,dimension,t,i,revision,start,end,encoded,digest,actor,now))
            self._event(c,company,sid,"CREATED",actor,revision,reason,now)
            return {"snapshot_id":sid,"revision":revision,"content_hash":digest,"state":"CREATED"}
    def approve(self,actor,company,snapshot_id,*,reason):
        self.brain.require(actor,"reviewer"); company=self._company(company); reason=_text(reason,"reason",1000)
        with self.brain.db.transaction() as c:
            row=c.execute("SELECT * FROM enterprise_context_snapshots WHERE company=? AND id=?",(company,snapshot_id)).fetchone()
            if row is None: raise ValueError("unknown company-scoped context snapshot")
            h=c.execute("SELECT action,actor FROM enterprise_context_events WHERE company=? AND snapshot_id=? ORDER BY sequence",(company,snapshot_id)).fetchall()
            if h[-1]["action"]!="CREATED" or actor==row["created_by"]: raise PermissionError("independent reviewer approval required")
            self._event(c,company,snapshot_id,"APPROVED",actor,row["revision"],reason,_now())
            return {"snapshot_id":snapshot_id,"state":"APPROVED"}
    def publish(self,actor,company,snapshot_id,*,expected_active_revision,reason):
        self.brain.require(actor,"auditor"); company=self._company(company); reason=_text(reason,"reason",1000)
        with self.brain.db.transaction() as c:
            row=c.execute("SELECT * FROM enterprise_context_snapshots WHERE company=? AND id=?",(company,snapshot_id)).fetchone()
            if row is None: raise ValueError("unknown company-scoped context snapshot")
            h=c.execute("SELECT action,actor FROM enterprise_context_events WHERE company=? AND snapshot_id=? ORDER BY sequence",(company,snapshot_id)).fetchall()
            if h[-1]["action"]!="APPROVED" or actor in {row["created_by"],h[-1]["actor"]}: raise PermissionError("independent publication authority required")
            active=c.execute("SELECT revision FROM active_enterprise_context WHERE company=? AND dimension=? AND entity_type=? AND entity_id=?",(company,row["dimension"],row["entity_type"],row["entity_id"])).fetchone()
            actual=active["revision"] if active else 0
            if type(expected_active_revision) is not int or expected_active_revision!=actual: raise ValueError("stale active context revision")
            if row["revision"]!=actual+1: raise ValueError("context revisions must be contiguous")
            now=_now()
            c.execute("INSERT INTO active_enterprise_context VALUES(?,?,?,?,?,?,?) ON CONFLICT(company,dimension,entity_type,entity_id) DO UPDATE SET revision=excluded.revision,snapshot_id=excluded.snapshot_id,activated_at=excluded.activated_at",(company,row["dimension"],row["entity_type"],row["entity_id"],row["revision"],snapshot_id,now))
            self._event(c,company,snapshot_id,"PUBLISHED",actor,actual,reason,now)
            c.execute("INSERT INTO context_revisions(company,dimension,entity_type,entity_id,revision,event_id,reason,created_at) VALUES(?,?,?,?,?,?,?,?)",(company,row["dimension"],row["entity_type"],row["entity_id"],row["revision"],snapshot_id,reason,now))
            self.brain.event(c,actor,"context_version_published",snapshot_id,{"company":company,"dimension":row["dimension"],"revision":row["revision"],"previous_revision":actual})
            return {"snapshot_id":snapshot_id,"state":"PUBLISHED","revision":row["revision"],"previous_revision":actual}
    def get(self,actor,company,dimension,*,entity_type=None,entity_id=None,revision=None,as_of=None):
        self.brain.require(actor,"operator","reviewer","auditor"); company=self._company(company); t,i=self._scope(dimension,entity_type,entity_id)
        instant=_time(as_of,"as_of") if as_of else _now()
        with self.brain.db.transaction() as c:
            if revision is None:
                row=c.execute("SELECT s.* FROM active_enterprise_context a JOIN enterprise_context_snapshots s ON s.company=a.company AND s.id=a.snapshot_id WHERE a.company=? AND a.dimension=? AND a.entity_type=? AND a.entity_id=?",(company,dimension,t,i)).fetchone()
                if row is None: raise ValueError("no published context snapshot")
                if utc(instant)<utc(row["valid_from"]) or (row["valid_to"] and utc(instant)>=utc(row["valid_to"])): raise ValueError("context snapshot outside validity interval")
            else:
                if type(revision) is not int or revision<1: raise ValueError("invalid revision")
                row=c.execute("SELECT * FROM enterprise_context_snapshots WHERE company=? AND dimension=? AND entity_type=? AND entity_id=? AND revision=?",(company,dimension,t,i,revision)).fetchone()
                if row is None: raise ValueError("unknown historical context revision")
            state=c.execute("SELECT action FROM enterprise_context_events WHERE company=? AND snapshot_id=? ORDER BY sequence DESC LIMIT 1",(company,row["id"])).fetchone()["action"]
            return {"snapshot_id":row["id"],"company":company,"dimension":dimension,"entity_type":t,"entity_id":i,"revision":row["revision"],"valid_from":row["valid_from"],"valid_to":row["valid_to"],"content_hash":row["content_hash"],"body":json.loads(row["body"]),"state":state,"created_by":row["created_by"]}
    def create_mapping(self,actor,company,source_system,profile_name,mapping,*,reason):
        self.brain.require(actor,"operator","reviewer"); company=self._company(company)
        source_system=_text(source_system,"source_system"); profile_name=_text(profile_name,"profile_name"); _text(reason,"reason",1000)
        if not isinstance(mapping,dict) or not mapping: raise ValueError("mapping must be a non-empty object")
        normalized={}; targets=set()
        for src,dst in mapping.items():
            src=_text(src,"source field"); dst=_text(dst,"canonical field")
            if dst in targets: raise ValueError("ambiguous source mapping target")
            targets.add(dst); normalized[src]=dst
        encoded=stable(normalized)
        with self.brain.db.transaction() as c:
            n=c.execute("SELECT COALESCE(MAX(revision),0)+1 revision FROM source_mapping_profiles WHERE company=? AND source_system=? AND profile_name=?",(company,source_system,profile_name)).fetchone()["revision"]
            pid=fingerprint(["source-mapping/v1",company,source_system,profile_name,n,encoded]); now=_now()
            c.execute("INSERT INTO source_mapping_profiles VALUES(?,?,?,?,?,?,?,?,?)",(pid,company,source_system,profile_name,n,encoded,fingerprint(normalized),actor,now))
            self.brain.event(c,actor,"source_mapping_profile_created",pid,{"company":company,"source_system":source_system,"profile_name":profile_name,"revision":n,"reason":reason})
            return {"profile_id":pid,"revision":n,"mapping_hash":fingerprint(normalized)}
    def get_mapping(self,actor,company,source_system,profile_name,*,revision=None):
        self.brain.require(actor,"operator","reviewer","auditor"); company=self._company(company)
        with self.brain.db.transaction() as c:
            if revision is None: row=c.execute("SELECT * FROM source_mapping_profiles WHERE company=? AND source_system=? AND profile_name=? ORDER BY revision DESC LIMIT 1",(company,source_system,profile_name)).fetchone()
            else: row=c.execute("SELECT * FROM source_mapping_profiles WHERE company=? AND source_system=? AND profile_name=? AND revision=?",(company,source_system,profile_name,revision)).fetchone()
            if row is None: raise ValueError("unknown company-scoped mapping profile")
            mapping=json.loads(row["mapping"])
            if fingerprint(mapping)!=row["mapping_hash"]: raise ValueError("mapping integrity failure")
            return {"profile_id":row["id"],"company":company,"source_system":source_system,"profile_name":profile_name,"revision":row["revision"],"mapping":mapping,"mapping_hash":row["mapping_hash"]}
