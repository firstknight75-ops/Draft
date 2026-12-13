"""Entity-aware, period-complete quantitative management observations."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, localcontext

from .authority import require_authority
from .entitlement import utc
from .intelligence import number

ENTITIES = {"product","customer","supplier","branch","warehouse","department","employee",
            "role","sales_team","route","service","business_unit","company"}
PLAN_FIELDS = {"entity_type","currency","aggregation"}


def validate_plan(plan):
    if (plan["entity_type"] not in ENTITIES or plan["aggregation"] not in ("sum","mean","last")
            or not isinstance(plan["currency"],str)
            or (plan["currency"]!="NONE" and (len(plan["currency"])!=3 or not plan["currency"].isascii()
                                               or not plan["currency"].isalpha() or not plan["currency"].isupper()))):
        raise ValueError("invalid entity-aware measurement plan")


def collect(brain, conn, plan, supplied, company, corroboration_at):
    if not isinstance(supplied,list) or not 1 <= len(supplied) <= 366 or any(
            not isinstance(key,str) for key in supplied) or len(set(supplied))!=len(supplied):
        raise ValueError("distinct measurement evidence is required")
    start = date.fromisoformat(plan["start"])
    end = date.fromisoformat(plan["end"])
    if not 0 <= (end-start).days < 366:
        raise ValueError("invalid inclusive measurement period")
    days = set()
    observations=[]
    for key in supplied:
        row=brain.evidence(conn,key,"entity_observation")
        require_authority(brain,conn,row,"entity_observation")
        data=row["data"]
        expected=(company,plan["entity_type"],plan["subject"],plan["metric"],plan["unit"],plan["currency"])
        if tuple(data[x] for x in ("company","entity_type","entity_id","metric","unit","currency"))!=expected:
            raise ValueError("observation must match company, entity, metric, unit and currency")
        at=utc(data["observed_at"])
        if not utc(corroboration_at)<=at<=datetime.now(timezone.utc) or at.date().isoformat()!=data["day"]:
            raise ValueError("observation is outside execution chronology")
        observed=at.date()
        if not start<=observed<=end or observed in days:
            raise ValueError("duplicate or outside-plan observation day")
        days.add(observed)
        observations.append({"evidence_id":key,"day":data["day"],"observed_at":data["observed_at"],
                             "value":data["observed_value"],"lineage":row["lineage"]})
    required={start+timedelta(days=i) for i in range((end-start).days+1)}
    if days!=required:
        raise ValueError("incomplete observation period; no impact calculated")
    observations.sort(key=lambda row:row["day"])
    values=[number(row["value"],signed=True) for row in observations]
    with localcontext() as context:
        context.prec=64
        if plan["aggregation"]=="sum":
            value=sum(values,Decimal(0))
        elif plan["aggregation"]=="mean":
            value=sum(values,Decimal(0))/len(values)
        else:
            value=values[-1]
    return value,observations


def validate_evidence(brain,conn,artifact):
    ids=artifact.get("evidence_ids") or [artifact["evidence_id"]]
    kind=artifact.get("evidence_kind","business_actual")
    for identifier in ids:
        row=brain.evidence(conn,identifier,kind)
        brain.check_company(row["data"]["company"])
        require_authority(brain,conn,row,kind)
