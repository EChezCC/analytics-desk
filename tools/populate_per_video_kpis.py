#!/usr/bin/env python3
"""Populate top-level videos[] per-video KPIs in analytics-desk data/<lane>/latest.json ($0, read-only on YouTube).

Part 2 of Antigravity's handoff Handoffs/ycm/2026-12-30-wire-youtube-comment-feedback-loop-per-video-kpis-across-all.md.

Lanes chezerecta, morntide, ledger-and-ruin get a new top-level videos[] array (recent public uploads).
Lanes ericchez-ai and apogee-zero keep their existing videos[] entries and field shapes; only missing
avd_pct / retention_30s_pct values are filled from the Analytics API (existing non-null values untouched).
All other keys in latest.json are preserved.

Per video: Data API videos.list (title, publishedAt, duration, privacy, liveStreamingDetails) and
YouTube Analytics API (views, estimatedMinutesWatched, averageViewDuration, averageViewPercentage,
audienceWatchRatio by elapsedVideoTimeRatio -> retention at the point nearest 30s / duration).
CTR is never computed or invented: ctr_pct comes only from Studio figures already recorded in
latest.json or in today's studio-proof REPORT; otherwise null with status MISSING.

HARD identity check per lane (channels.list mine=True == expected id). Never prints tokens. No vidIQ.

Usage (repo root /workspace/analytics-desk):
  /workspace/ytauth-venv/bin/python tools/populate_per_video_kpis.py [--dry-run] [--limit 15] [--lanes a,b]
      [--studio-proof-root /workspace/desk-studio-pull]
"""
import argparse, json, os, re, sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')
TOKENS = '/workspace/youtube-media-manager/api/tokens/'
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LANES = {
    # lane: (expected channel id, data token, analytics token)
    'chezerecta': ('UC9HS14jsqdRpXw9tGBPckeg', 'chezerecta.json', 'chezerecta_analytics.json'),
    'morntide': ('UCjIlIYsKiIyUOVsHpItKOWA', 'morntide.json', 'morntide_analytics.json'),
    'ledger-and-ruin': ('UCS-6nTe2OvY-DCUWZW2yCog', 'wren.json', 'wren_analytics.json'),
    'apogee-zero': ('UCGMU27eYC8bXvGFJScRfgAA', 'apogee_zero.json', 'apogee_zero_analytics.json'),
    'ericchez-ai': ('UCapWr118A30WV240rJzaELw', 'ericchez.json', 'ericchez.json'),
}
NEW_ARRAY_LANES = ('chezerecta', 'morntide', 'ledger-and-ruin')
PROOF_DIR = {'chezerecta': 'chezerecta', 'morntide': 'morntide', 'ledger-and-ruin': 'ledger-and-ruin',
             'apogee-zero': 'apogee-zero', 'ericchez-ai': 'ericchez'}


def creds(fname):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    t = json.load(open(TOKENS + fname))
    c = Credentials(token=t.get('token'), refresh_token=t['refresh_token'], token_uri=t['token_uri'],
                    client_id=t['client_id'], client_secret=t['client_secret'], scopes=t.get('scopes'))
    c.refresh(Request())
    return c


def iso_secs(d):
    m = re.fullmatch(r'P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', d or '')
    if not m:
        return None
    dd, h, mi, s = (int(x) if x else 0 for x in m.groups())
    return dd * 86400 + h * 3600 + mi * 60 + s


def detect_format(raw):
    d = json.loads(raw)
    for ind in (2, 1, 4):
        for ea in (False, True):
            for nl in ('\n', ''):
                if json.dumps(d, indent=ind, ensure_ascii=ea) + nl == raw:
                    return ind, ea, nl
    return 2, False, '\n'


def num(x):
    if isinstance(x, dict):
        return x.get('value')
    return x


def r2(x):
    return None if x is None else round(float(x), 2)


# ---------------------------------------------------------------- Studio CTR (never invented)
def studio_ctr_map(lane, latest, proof_root, day):
    """video id -> {ctr_pct, impressions, window, source}. Only values recorded from Studio."""
    out = {}
    k = latest.get('kpis') or {}
    if lane == 'ledger-and-ruin':
        for e in k.get('episodes_ctr_28d_window') or []:
            v = e.get('ctr_28d_window_pct')
            if isinstance(v, (int, float)):
                out[e['video_id']] = {'ctr_pct': v, 'impressions': e.get('impressions_28d_window'),
                                      'window': e.get('window') or e.get('label'),
                                      'source': 'Studio 28d thumbnail CTR recorded in latest.json kpis.episodes_ctr_28d_window'}
    for v in latest.get('videos') or []:
        vid = v.get('id')
        for key in ('ctr_pct', 'ctr_48h_pct'):
            val = num(v.get(key))
            if vid and isinstance(val, (int, float)) and vid not in out:
                src = v.get(key)
                out[vid] = {'ctr_pct': val, 'impressions': num(v.get('impressions')),
                            'window': v.get('ctr_period') or key,
                            'source': (src.get('source') if isinstance(src, dict) else None) or f'latest.json videos[].{key} (Studio)'}
    # today's studio-proof
    pdir = os.path.join(proof_root, day.replace('-', ''), 'studio-proof', PROOF_DIR[lane])
    for fn in ('REPORT.json', 'studio.json'):
        p = os.path.join(pdir, fn)
        if not os.path.exists(p):
            continue
        try:
            rep = json.load(open(p, encoding='utf-8'))
        except Exception:
            continue
        for e in rep.get('episodes_48h_ctr') or []:
            vid = e.get('video_id') or e.get('id')
            for key, imp in (('ctr_48h', 'impressions_48h'), ('ctr_28d_thumbnail_pct', 'impressions_28d'), ('ctr_pct', 'impressions')):
                val = e.get(key)
                if vid and isinstance(val, (int, float)) and vid not in out:
                    out[vid] = {'ctr_pct': val, 'impressions': e.get(imp), 'window': e.get('label') or key,
                                'source': f'Studio proof {p} ({key})'}
        c48 = rep.get('ctr_48h')
        if isinstance(c48, dict):
            for vid, e in c48.items():
                if not isinstance(e, dict) or vid in out:
                    continue
                for key in ('pct', 'ctr_pct', 'ctr_28d_thumbnail_pct'):
                    if isinstance(e.get(key), (int, float)):
                        out[vid] = {'ctr_pct': e[key], 'impressions': e.get('impressions'),
                                    'window': e.get('window') or key, 'source': f'Studio proof {p} (ctr_48h.{key})'}
                        break
        for e in rep.get('content_top_28d') or []:
            vid = e.get('video_id') or e.get('id')
            if vid and isinstance(e.get('ctr_pct'), (int, float)) and vid not in out:
                out[vid] = {'ctr_pct': e['ctr_pct'], 'impressions': e.get('impressions'), 'window': 'content_top_28d',
                            'source': f'Studio proof {p} (content_top_28d.ctr_pct)'}
    return out


# ---------------------------------------------------------------- YouTube reads
def recent_public_uploads(yt, cid, limit):
    ch = yt.channels().list(part='contentDetails', id=cid).execute()['items'][0]
    up = ch['contentDetails']['relatedPlaylists']['uploads']
    ids, tok = [], None
    while len(ids) < limit * 4:
        r = yt.playlistItems().list(part='contentDetails', playlistId=up, maxResults=50, pageToken=tok).execute()
        ids += [i['contentDetails']['videoId'] for i in r.get('items', [])]
        tok = r.get('nextPageToken')
        if not tok:
            break
    vids = []
    for i in range(0, len(ids), 50):
        vids += yt.videos().list(part='snippet,contentDetails,status,statistics,liveStreamingDetails',
                                 id=','.join(ids[i:i + 50])).execute().get('items', [])
    pub = [v for v in vids if v['status'].get('privacyStatus') == 'public'
           and v['snippet'].get('liveBroadcastContent', 'none') == 'none']
    pub.sort(key=lambda v: v['snippet']['publishedAt'], reverse=True)
    return pub[:limit]


def video_details(yt, ids):
    out = []
    for i in range(0, len(ids), 50):
        out += yt.videos().list(part='snippet,contentDetails,status,statistics,liveStreamingDetails',
                                id=','.join(ids[i:i + 50])).execute().get('items', [])
    return {v['id']: v for v in out}


def kind_of(v, dur):
    if v.get('liveStreamingDetails'):
        return 'Live'
    if dur is not None and dur <= 180:
        return 'Short'
    return 'Long'


def analytics_for(ya, cid, vid, start, end, dur):
    res = {'views': None, 'watch_hours': None, 'avd_s': None, 'avd_pct': None, 'retention_30s_pct': None,
           'retention_note': None, 'range': f'{start}..{end}'}
    try:
        q = ya.reports().query(ids='channel==' + cid, startDate=start, endDate=end,
                               metrics='views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage',
                               filters='video==' + vid).execute()
        rows = q.get('rows') or []
        if rows:
            views, mins, avd, avdp = rows[0]
            res['views'] = int(views)
            res['watch_hours'] = round(float(mins) / 60, 3)
            res['avd_s'] = int(avd)
            res['avd_pct'] = r2(avdp)
    except Exception as e:
        res['error'] = 'analytics ' + type(e).__name__
    try:
        q = ya.reports().query(ids='channel==' + cid, startDate=start, endDate=end, metrics='audienceWatchRatio',
                               dimensions='elapsedVideoTimeRatio', filters='video==' + vid).execute()
        rows = q.get('rows') or []
        if rows and dur:
            target = min(1.0, 30.0 / dur)
            best = min(rows, key=lambda r: abs(float(r[0]) - target))
            res['retention_30s_pct'] = round(float(best[1]) * 100, 2)
            res['retention_note'] = f'nearest point elapsedVideoTimeRatio={float(best[0]):.2f} to 30s/{dur}s={30.0 / dur:.3f}'
        else:
            res['retention_note'] = 'No audienceWatchRatio rows yet.'
    except Exception as e:
        res['retention_note'] = 'retention query ' + type(e).__name__
    return res


def plausible_avd(avdp, kind):
    # Shorts can legitimately exceed 100% (loops); anything wildly off is unusable.
    if avdp is None:
        return False
    return 0 <= avdp <= (300 if kind == 'Short' else 100.5)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true')
    ap.add_argument('--limit', type=int, default=15)
    ap.add_argument('--lanes', default=','.join(LANES))
    ap.add_argument('--studio-proof-root', default='/workspace/desk-studio-pull')
    a = ap.parse_args()
    from googleapiclient.discovery import build

    now = datetime.now(ET)
    stamp = now.replace(microsecond=0).isoformat()
    end = (now.date() - timedelta(days=1)).isoformat()
    report = {}
    for lane in [x.strip() for x in a.lanes.split(',') if x.strip()]:
        cid, dtok, atok = LANES[lane]
        path = os.path.join(REPO, 'data', lane, 'latest.json')
        raw = open(path, encoding='utf-8').read()
        ind, ea, nl = detect_format(raw)
        latest = json.loads(raw)
        before_keys = list(latest.keys())
        st = {'identity': None, 'videos': 0, 'avd_pct_non_null': 0, 'retention_30s_pct_non_null': 0,
              'ctr_pct_non_null': 0, 'written': False}
        report[lane] = st
        try:
            yt = build('youtube', 'v3', credentials=creds(dtok), cache_discovery=False)
            ids = [i['id'] for i in yt.channels().list(part='id', mine=True).execute().get('items', [])]
        except Exception as e:
            st['identity'] = 'ERROR ' + type(e).__name__
            continue
        if ids != [cid]:
            st['identity'] = 'MISMATCH'
            continue
        st['identity'] = 'OK ' + cid
        ya = build('youtubeAnalytics', 'v2', credentials=creds(atok), cache_discovery=False)
        day = latest.get('day') or now.date().isoformat()
        ctrs = studio_ctr_map(lane, latest, a.studio_proof_root, day)
        st['studio_ctr_ids'] = sorted(ctrs)

        if lane in NEW_ARRAY_LANES:
            vids = recent_public_uploads(yt, cid, a.limit)
            arr = []
            for v in vids:
                vid = v['id']
                dur = iso_secs(v['contentDetails'].get('duration'))
                kind = kind_of(v, dur)
                pub = v['snippet']['publishedAt']
                start = datetime.fromisoformat(pub.replace('Z', '+00:00')).astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
                an = analytics_for(ya, cid, vid, start, max(end, start), dur)
                avdp = an['avd_pct'] if plausible_avd(an['avd_pct'], kind) else None
                c = ctrs.get(vid)
                row = {
                    'id': vid, 'title': v['snippet']['title'], 'kind': kind, 'publishedAt': pub, 'duration_s': dur,
                    'views': int(v['statistics'].get('viewCount', 0)),
                    'views_source': 'Data API videos.list statistics.viewCount',
                    'analytics_views': an['views'],
                    'watch_hours': an['watch_hours'],
                    'avd_seconds': an['avd_s'],
                    'ctr_pct': c['ctr_pct'] if c else None,
                    'ctr_status': 'CURRENT' if c else 'MISSING',
                    'ctr_source': c['source'] if c else 'No Studio CTR recorded for this video in latest.json or studio-proof; not estimated',
                    'avd_pct': avdp,
                    'avd_status': 'CURRENT' if avdp is not None else 'MISSING',
                    'retention_30s_pct': an['retention_30s_pct'],
                    'retention_30s_status': 'CURRENT' if an['retention_30s_pct'] is not None else 'MISSING',
                    'retention_note': an['retention_note'],
                    'analytics_source': f"YouTube Analytics API (video==ID; lifetime since publish, {an['range']}; UNVERIFIED vs Studio)",
                }
                if c:
                    row['impressions'] = c.get('impressions')
                    row['ctr_window'] = c.get('window')
                if avdp is None and an['avd_pct'] is not None:
                    row['avd_note'] = f"averageViewPercentage {an['avd_pct']} not usable; not recorded"
                arr.append(row)
            latest['videos'] = arr
            latest['videos_source'] = (f'YCM tools/populate_per_video_kpis.py {stamp}: {len(arr)} most recent Public uploads '
                                       '(Data API) + YouTube Analytics API; CTR only from recorded Studio figures.')
        else:
            arr = latest.get('videos') or []
            ids_ = [v['id'] for v in arr if v.get('id')]
            det = video_details(yt, ids_)
            for v in arr:
                d = det.get(v['id'])
                if not d:
                    continue
                dur = v.get('duration_s') or iso_secs(d['contentDetails'].get('duration'))
                kind = 'Short' if str(v.get('kind', '')).startswith('Short') else kind_of(d, dur)
                pub = d['snippet']['publishedAt']
                start = datetime.fromisoformat(pub.replace('Z', '+00:00')).astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
                an = analytics_for(ya, cid, v['id'], start, max(end, start), dur)
                avdp = an['avd_pct'] if plausible_avd(an['avd_pct'], kind) else None
                if lane == 'ericchez-ai':
                    cur = v.get('avd_pct')
                    if isinstance(cur, dict) and cur.get('value') is None and avdp is not None:
                        v['avd_pct'] = {'value': avdp, 'status': 'CURRENT', 'source': f'YouTube Analytics API (video==ID) {stamp}'}
                    cur = v.get('retention_30s_pct')
                    if isinstance(cur, dict) and cur.get('value') is None and an['retention_30s_pct'] is not None:
                        v['retention_30s_pct'] = {'value': an['retention_30s_pct'], 'status': 'CURRENT',
                                                  'source': f'YouTube Analytics API (video==ID) audienceWatchRatio {stamp}',
                                                  'note': an['retention_note']}
                    if 'ctr_pct' not in v:
                        c48 = num(v.get('ctr_48h_pct'))
                        v['ctr_pct'] = c48 if isinstance(c48, (int, float)) else None
                else:  # apogee-zero: flat fields
                    if v.get('avd_pct') is None and avdp is not None:
                        v['avd_pct'] = avdp
                    if 'retention_30s_pct' not in v or v.get('retention_30s_pct') is None:
                        if v.get('retention_30s') is not None:
                            v['retention_30s_pct'] = v['retention_30s']
                        elif an['retention_30s_pct'] is not None:
                            v['retention_30s_pct'] = an['retention_30s_pct']
                            v['retention_30s_note'] = an['retention_note'] + f' (Analytics API {stamp})'
                        else:
                            v['retention_30s_pct'] = None
                    if 'watch_hours' not in v and v.get('watch_time_hours') is not None:
                        v['watch_hours'] = v['watch_time_hours']
                    if 'duration_s' not in v and dur:
                        v['duration_s'] = dur
                    if v.get('ctr_pct') is None and v['id'] in ctrs:
                        v['ctr_pct'] = ctrs[v['id']]['ctr_pct']
            latest['videos'] = arr

        arr = latest['videos']
        st['videos'] = len(arr)
        st['avd_pct_non_null'] = sum(1 for v in arr if isinstance(num(v.get('avd_pct')), (int, float)))
        st['retention_30s_pct_non_null'] = sum(1 for v in arr if isinstance(num(v.get('retention_30s_pct', v.get('retention_30s'))), (int, float)))
        st['ctr_pct_non_null'] = sum(1 for v in arr if isinstance(num(v.get('ctr_pct', v.get('ctr_48h_pct'))), (int, float))
                                     or isinstance(num(v.get('ctr_48h_pct')), (int, float)))
        st['kinds'] = {}
        for v in arr:
            st['kinds'][v.get('kind')] = st['kinds'].get(v.get('kind'), 0) + 1
        lost = [k for k in before_keys if k not in latest]
        st['lost_keys'] = lost
        if not a.dry_run and not lost:
            tmp = path + '.tmp'
            with open(tmp, 'w', encoding='utf-8') as f:
                f.write(json.dumps(latest, indent=ind, ensure_ascii=ea) + nl)
            os.replace(tmp, path)
            st['written'] = True
        st['rows'] = [{'id': v.get('id'), 'kind': v.get('kind'), 'views': num(v.get('views', v.get('views_data_api'))),
                       'ctr_pct': num(v.get('ctr_pct')) if v.get('ctr_pct') is not None else num(v.get('ctr_48h_pct')),
                       'avd_pct': num(v.get('avd_pct')),
                       'retention_30s_pct': num(v.get('retention_30s_pct', v.get('retention_30s')))} for v in arr]
    print(json.dumps({'ts': stamp, 'dry_run': a.dry_run, 'lanes': report}, ensure_ascii=False, indent=1))


if __name__ == '__main__':
    main()
