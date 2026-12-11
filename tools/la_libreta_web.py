#!/usr/bin/env python3
"""La Libreta web funnel. Writes ONLY data/la-libreta/web.json. Aggregates only; no user-level data.
Sources (read-only, seo-reader service account via GOOGLE_APPLICATION_CREDENTIALS):
  1. GA4 DJ Chezerecta Website (558598980): outbound clicks to the La Libreta Play listing, by day and utm_source.
  2. Search Console sc-domain:datavisualsolutions.com, pages under /apps/la-libreta/ (PENDING until the service account is added)."""
import json, os, sys, urllib.parse
sys.path.insert(0, os.environ.get("SEO_API_DIR", "/workspace/seo-api"))
from report import creds, rng, err
from googleapiclient.discovery import build
from google.analytics.data_v1beta import BetaAnalyticsDataClient
from google.analytics.data_v1beta.types import RunReportRequest, DateRange, Metric, Dimension, OrderBy, FilterExpression, Filter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GA4_PROPERTY = "558598980"
PLAY_ID = "com.datavisualsolutions.lalibreta"
GSC_PROPERTY = "sc-domain:datavisualsolutions.com"
GSC_GRANT = "Add seo-reader@voltaic-flag-511502-i7.iam.gserviceaccount.com to the Search Console property sc-domain:datavisualsolutions.com (Restricted is enough)."

def ga_outbound(cl, s, e):
    flt = FilterExpression(filter=Filter(field_name="linkUrl", string_filter=Filter.StringFilter(match_type=Filter.StringFilter.MatchType.CONTAINS, value=PLAY_ID)))
    run = lambda dims, order: cl.run_report(RunReportRequest(property=f"properties/{GA4_PROPERTY}", date_ranges=[DateRange(start_date=s, end_date=e)],
        dimensions=[Dimension(name=d) for d in dims], metrics=[Metric(name="eventCount")], dimension_filter=flt, order_bys=order, limit=1000)).rows
    by_day = {}
    for r in run(["date"], [OrderBy(dimension=OrderBy.DimensionOrderBy(dimension_name="date"))]):
        d = r.dimension_values[0].value; by_day[f"{d[:4]}-{d[4:6]}-{d[6:]}"] = int(float(r.metric_values[0].value))
    by_src = {}
    for r in run(["linkUrl"], []):
        q = urllib.parse.parse_qs(urllib.parse.urlparse(r.dimension_values[0].value).query)
        ref = urllib.parse.parse_qs(q.get("referrer", [""])[0])
        src = (ref.get("utm_source") or ["(none)"])[0]
        by_src[src] = by_src.get(src, 0) + int(float(r.metric_values[0].value))
    return {"status": "CURRENT", "property": GA4_PROPERTY, "clicks_28d": sum(by_day.values()),
            "daily": [{"day": k, "clicks": v} for k, v in by_day.items()],
            "by_utm_source": [{"source": k, "clicks": v} for k, v in sorted(by_src.items(), key=lambda kv: -kv[1])],
            "note": "GA4 outbound-click events on djchezerecta.com whose link goes to the La Libreta Play listing. Counts started 2026-12-11 when the callout went live."}

def gsc_pages(sc, s, e):
    sites = {x["siteUrl"] for x in sc.sites().list().execute().get("siteEntry", [])}
    if GSC_PROPERTY not in sites: return {"status": "PENDING", "blocker": GSC_GRANT}
    body = {"startDate": s, "endDate": e, "dimensions": ["page"], "rowLimit": 25,
            "dimensionFilterGroups": [{"filters": [{"dimension": "page", "operator": "contains", "expression": "/apps/la-libreta"}]}]}
    rows = sc.searchanalytics().query(siteUrl=GSC_PROPERTY, body=body).execute().get("rows", [])
    return {"status": "CURRENT", "property": GSC_PROPERTY, "clicks": int(sum(r["clicks"] for r in rows)), "impressions": int(sum(r["impressions"] for r in rows)),
            "pages": [{"page": r["keys"][0], "clicks": int(r["clicks"]), "impressions": int(r["impressions"])} for r in rows[:10]]}

def main():
    c = creds(); s, e = rng(28)
    out = {"range": {"start": s, "end": e}}
    try: out["djchezerecta_outbound"] = ga_outbound(BetaAnalyticsDataClient(credentials=c), s, e)
    except Exception as x: out["djchezerecta_outbound"] = {"status": "UNVERIFIED", "error": err(x)}
    try: out["gsc"] = gsc_pages(build("searchconsole", "v1", credentials=c, cache_discovery=False), s, e)
    except Exception as x: out["gsc"] = {"status": "UNVERIFIED", "error": err(x)}
    out["ga4_datavisualsolutions"] = {"status": "PENDING", "blocker": "datavisualsolutions.com has no GA4 tag or property. Search Console covers its search traffic."}
    path = os.path.join(ROOT, "data", "la-libreta", "web.json"); os.makedirs(os.path.dirname(path), exist_ok=True)
    json.dump(out, open(path, "w"), indent=1); print("wrote", os.path.relpath(path, ROOT))

if __name__ == "__main__": main()
