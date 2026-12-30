#!/usr/bin/env python3
"""Daily pull for the @ericchez (Eric Chez - AI Workflows) lane of Analytics Desk.

Writes data/ericchez-ai/latest.json and appends/replaces TODAY's entry in snapshots.json
(newest first; earlier days are carried unchanged). Read-only against YouTube.
NO vidIQ anywhere. Never prints tokens.

Run (from the repo root, needs googleapiclient):
  /workspace/ledger-and-ruin/venv/bin/python tools/ericchez_pull.py [--studio-json PATH] [--vault /workspace/eric-main-vault] [--dry-run]

Studio-only figures (exact subs, Earn watch hours, 48h CTR) cannot come from the API. The daily routine
does the Studio eyes-on and writes them to a small JSON (schema below); pass it with --studio-json:
  {"read_at":"2026-12-09T05:30:00-05:00","identity_pass":true,"subs":51,"earn_hours":6,"earn_as_of":"2026-12-06",
   "earn_target_hours":4000,"earn_target_subs":1000,
   "ctr_48h":{"JuR220Ap__k":{"pct":6.2,"impressions":1500}},"retention_30s":{"JuR220Ap__k":71.0}}
Without it, earlier Studio values are carried forward and labelled LAST-KNOWN with their as-of date.
Labels on every figure: CURRENT / LAST-KNOWN / UNVERIFIED / MISSING, each with its source.
"""
import argparse, json, os, re, sys
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

EXPECTED_ID = 'UCapWr118A30WV240rJzaELw'
TOKEN = os.environ.get('ERICCHEZ_TOKEN', '/workspace/youtube-media-manager/api/tokens/ericchez.json')
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(REPO, 'data', 'ericchez-ai')
ET = ZoneInfo('America/New_York')
VIDEOS = [  # (id, ep, kind) in Public order
    ('JuR220Ap__k', 1, 'Long'), ('386-QgZBaUo', 1, 'Short 01'), ('ZZjy0XiZJfU', 1, 'Short 02'),
    # Ep 2 active Unlisted IDs (Gemini handoff 2026-12-09); retired Private drafts were mSHHHvgs7oU, bklHDu4gtho, 91GC0xc0jNw
    ('Ns-2rJ8NAaM', 2, 'Long'), ('cpQQCQ_kXgc', 2, 'Short 01'), ('5BiAg3nPdY8', 2, 'Short 02'),
    # Ep 3 scheduled Private->Public Mon 2026-12-14 11:00 AM ET Long / 12:00 PM ET Short (Gemini GO 2026-12-12)
    ('0A8gERAJP68', 3, 'Long'), ('bVi5gXjoCmc', 3, 'Short 01'),
    # Ep 6 scheduled Private->Public Mon Jan 4 11:00 AM / Tue Jan 5 11:00 AM / Wed Jan 6 12:00 PM ET (Stage 2 PASS 2026-12-30)
    ('HVd7f8GkrmY', 6, 'Long'), ('s8uOVcSoNCo', 6, 'Short 01'), ('GP4bvSfLdwM', 6, 'Short 02')]
SPEND_CAP, SPEND_FLAG = 50, 42
REV_TARGET, WINDOW = 1000, ('2026-12-06', '2027-03-31')
SPEND_PLAN = 'ElevenLabs Creator: $11 month 1 (2026-12-06), $22/mo from 2027-01-06 (Projects/ericchez-ai/README.md)'
VAULT_ROW_SRC = 'Projects/ericchez-ai/README.md YPP & Revenue Scoreboard'


def fig(value, status, source, note=None, as_of=None):
    d = {'value': value, 'status': status, 'source': source}
    if as_of: d['as_of'] = as_of
    if note: d['note'] = note
    return d


def clients():
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from googleapiclient.discovery import build
    t = json.load(open(TOKEN))
    c = Credentials(token=t.get('token'), refresh_token=t['refresh_token'], token_uri=t['token_uri'],
                    client_id=t['client_id'], client_secret=t['client_secret'], scopes=t.get('scopes'))
    c.refresh(Request())
    scopes = t.get('scopes') or []
    return (build('youtube', 'v3', credentials=c, cache_discovery=False),
            build('youtubeAnalytics', 'v2', credentials=c, cache_discovery=False), scopes)


def iso_secs(d):
    m = re.fullmatch(r'PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?', d or '')
    return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0) if m else None


def vault_scoreboard(vault):
    """Latest row of the YPP & Revenue Scoreboard table. Returns dict or None."""
    try:
        txt = open(os.path.join(vault, 'Projects/ericchez-ai/README.md'), encoding='utf-8').read()
    except OSError:
        return None
    sec = txt.split('## YPP & Revenue Scoreboard', 1)[-1].split('\n## ', 1)[0]
    best = None
    for ln in sec.splitlines():
        cells = [c.strip() for c in ln.strip().strip('|').split('|')]
        if len(cells) >= 8 and re.fullmatch(r'\d{4}-\d\d-\d\d', cells[0]):
            money = lambda s: (lambda m: float(m.group(1).replace(',', '')) if m else None)(re.search(r'\$([\d,]+(?:\.\d+)?)', s))
            num = lambda s: (lambda m: (int(float(m.group(1))) if float(m.group(1)).is_integer() else float(m.group(1))) if m else None)(re.search(r'`?([\d,]+(?:\.\d+)?)', s.replace(',', '')))
            row = {'day': cells[0], 'subs': num(cells[1]), 'earn': num(cells[2]), 'adsense': money(cells[3]),
                   'affiliates': money(cells[4]), 'packs': money(cells[5]), 'cumulative': money(cells[6]), 'spend': money(cells[7])}
            if best is None or row['day'] > best['day']: best = row
    return best


def analytics_end(an, today):
    """Latest day the Analytics API has channel rows for (it lags ~3 days)."""
    r = an.reports().query(ids='channel==MINE', startDate=(today - timedelta(days=14)).isoformat(), endDate=today.isoformat(),
                           metrics='views,estimatedMinutesWatched', dimensions='day', sort='day').execute()
    rows = r.get('rows') or []
    return rows[-1][0] if rows else None, {x[0]: x for x in rows}


def window(an, end, days):
    start = (date.fromisoformat(end) - timedelta(days=days - 1)).isoformat()
    r = an.reports().query(ids='channel==MINE', startDate=start, endDate=end,
                           metrics='views,estimatedMinutesWatched,subscribersGained,subscribersLost').execute()
    row = (r.get('rows') or [[0, 0, 0, 0]])[0]
    return {'range': f'{start}..{end}', 'views': row[0], 'watch_hours': round(row[1] / 60, 2), 'subs_net': row[2] - row[3]}


def video_metrics(an, vid, pub_day, end_day, dur, studio):
    """Per-video Analytics API figures; empty result => MISSING (new videos lag ~3 days)."""
    src_an = f'YouTube Analytics API (video==ID; data through {end_day})'
    out = {}
    start = pub_day
    if not end_day or end_day < start:
        miss = fig(None, 'MISSING', src_an, f'No Analytics rows yet (published {start}; API channel data ends {end_day}).')
        return {'watch_hours': miss, 'avd_pct': miss, 'avd_seconds': miss, 'retention_30s_pct': miss}
    r = an.reports().query(ids='channel==MINE', startDate=start, endDate=end_day,
                           metrics='views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage',
                           filters=f'video=={vid}').execute()
    row = (r.get('rows') or [None])[0]
    if row:
        out['analytics_views'] = fig(row[0], 'CURRENT', src_an, f'{start}..{end_day}')
        out['watch_hours'] = fig(round(row[1] / 60, 3), 'CURRENT', src_an, f'{start}..{end_day}')
        out['avd_seconds'] = fig(row[2], 'CURRENT', src_an, f'{start}..{end_day}')
        out['avd_pct'] = fig(round(row[3], 2), 'CURRENT', src_an, f'{start}..{end_day}')
    else:
        miss = fig(None, 'MISSING', src_an, f'No Analytics rows yet for {vid} (published {start}; API data through {end_day}).')
        out.update(watch_hours=miss, avd_pct=miss, avd_seconds=miss)
    # 30s retention = audienceWatchRatio at the elapsedVideoTimeRatio nearest 30s/duration
    if studio.get('retention_30s', {}).get(vid) is not None:
        out['retention_30s_pct'] = fig(studio['retention_30s'][vid], 'CURRENT', 'Studio eyes-on (daily routine)', as_of=studio.get('read_at'))
    elif row and dur:
        rr = an.reports().query(ids='channel==MINE', startDate=start, endDate=end_day, metrics='audienceWatchRatio',
                                dimensions='elapsedVideoTimeRatio', filters=f'video=={vid}').execute()
        rows = rr.get('rows') or []
        if rows:
            tgt = min(1.0, 30.0 / dur)
            pt = min(rows, key=lambda x: abs(x[0] - tgt))
            out['retention_30s_pct'] = fig(round(pt[1] * 100, 1), 'CURRENT', src_an + ' audienceWatchRatio',
                                           f'nearest point elapsedVideoTimeRatio={pt[0]} to 30s/{dur}s={tgt:.3f}')
        else:
            out['retention_30s_pct'] = fig(None, 'MISSING', src_an, 'No audienceWatchRatio rows yet.')
    else:
        out['retention_30s_pct'] = fig(None, 'MISSING', src_an, 'No Analytics rows yet.')
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--studio-json'); ap.add_argument('--vault', default='/workspace/eric-main-vault')
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()
    now = datetime.now(ET); today = now.date(); day = today.isoformat()
    studio = json.load(open(a.studio_json)) if a.studio_json else {}
    prev = {}
    try: prev = json.load(open(os.path.join(OUT, 'latest.json')))
    except (OSError, ValueError): pass

    yt, an, scopes = clients()
    # HARD identity check: nothing is written unless the token is @ericchez
    ch = yt.channels().list(part='id,snippet,statistics', mine=True).execute().get('items', [])
    if len(ch) != 1 or ch[0]['id'] != EXPECTED_ID:
        sys.exit(f'IDENTITY FAIL: channels.list(mine) -> {[c["id"] for c in ch]}, expected {EXPECTED_ID}. Nothing written.')
    ch = ch[0]
    name, handle = ch['snippet']['title'], ch['snippet'].get('customUrl')
    st = ch['statistics']
    has_monetary = any('monetary' in s for s in scopes)

    vids = {i['id']: i for i in yt.videos().list(part='snippet,status,statistics,contentDetails', id=','.join(v[0] for v in VIDEOS)).execute()['items']}
    end_day, _ = analytics_end(an, today)
    an7 = window(an, end_day, 7) if end_day else None
    an28 = window(an, end_day, 28) if end_day else None
    an365 = None
    if end_day:
        r = an.reports().query(ids='channel==MINE', startDate=(date.fromisoformat(end_day) - timedelta(days=364)).isoformat(), endDate=end_day, metrics='views,estimatedMinutesWatched').execute()['rows'][0]
        an365 = {'views': r[0], 'watch_hours': round(r[1] / 60, 2), 'range': f'{(date.fromisoformat(end_day) - timedelta(days=364)).isoformat()}..{end_day}'}
    d_row = None
    if end_day:
        _, byday = analytics_end(an, today); d_row = byday.get(end_day)

    # ---- Studio-sourced / carried figures
    vb = vault_scoreboard(a.vault)
    pk = prev.get('studio_known', {})
    cands = []
    if studio.get('subs') is not None or studio.get('earn_hours') is not None:
        asof = (studio.get('earn_as_of') or (studio.get('read_at') or day)[:10])
        cands.append({'subs': studio.get('subs'), 'earn': studio.get('earn_hours'), 'as_of': (studio.get('read_at') or day)[:10], 'earn_as_of': asof,
                      'src': 'Studio eyes-on (daily routine)', 'tgt_h': studio.get('earn_target_hours'), 'tgt_s': studio.get('earn_target_subs'), 'studio': True})
    if pk: cands.append(dict(pk, studio=False))
    if vb: cands.append({'subs': vb['subs'], 'earn': vb['earn'], 'as_of': vb['day'], 'earn_as_of': vb['day'], 'src': VAULT_ROW_SRC + ' (Studio Earn figures logged by Gemini)', 'tgt_h': None, 'tgt_s': None, 'studio': False})
    cands.sort(key=lambda c: c['as_of'], reverse=True)
    known = cands[0] if cands else {}
    subs_exact = known.get('subs') if known.get('studio') and known.get('as_of') == day else None
    subs_known = known.get('subs')
    subs_known_asof = known.get('as_of')
    earn_val = known.get('earn'); earn_asof = known.get('earn_as_of')
    earn_current = bool(known.get('studio')) and known.get('as_of') == day
    tgt_h = known.get('tgt_h') or (prev.get('ypp', {}).get('watch_hours_target', {}).get('value')) or 4000
    tgt_h_status = 'CURRENT' if known.get('tgt_h') and earn_current else 'UNVERIFIED'
    tgt_s = known.get('tgt_s') or 1000
    studio_known = {'subs': subs_known, 'earn': earn_val, 'as_of': subs_known_asof, 'earn_as_of': earn_asof, 'src': known.get('src'),
                    'tgt_h': known.get('tgt_h') or prev.get('studio_known', {}).get('tgt_h'), 'tgt_s': known.get('tgt_s') or prev.get('studio_known', {}).get('tgt_s')}

    ctr_in = studio.get('ctr_48h', {})
    videos = []
    for vid, ep, kind in VIDEOS:
        v = vids.get(vid)
        if not v:
            videos.append({'id': vid, 'ep': ep, 'kind': kind, 'privacy': fig(None, 'MISSING', 'Data API videos.list', 'Video not returned.')}); continue
        priv = v['status']['privacyStatus']; secs = iso_secs(v['contentDetails']['duration'])
        pub = v['snippet']['publishedAt']
        e = {'id': vid, 'ep': ep, 'kind': kind, 'title': v['snippet']['title'], 'duration_s': secs,
             'privacy': fig(priv, 'CURRENT', f'Data API videos.list {now.isoformat(timespec="minutes")}')}
        if priv == 'public':
            pub_et = datetime.fromisoformat(pub.replace('Z', '+00:00')).astimezone(ET)
            due = pub_et + timedelta(hours=48)
            e['public_at'] = fig(pub_et.isoformat(timespec='minutes'), 'CURRENT', 'Data API snippet.publishedAt (Public time; no publishAt scheduled)')
            e['views'] = fig(int(v['statistics'].get('viewCount', 0)), 'CURRENT', f'Data API videos.list {now.isoformat(timespec="minutes")}')
            e['likes'] = fig(int(v['statistics'].get('likeCount', 0)), 'CURRENT', 'Data API videos.list')
            e['ctr_48h_due'] = due.isoformat(timespec='minutes')
            if ctr_in.get(vid, {}).get('pct') is not None:
                c = ctr_in[vid]
                e['ctr_48h_pct'] = fig(c['pct'], 'CURRENT', 'Studio eyes-on (daily routine)', f'impressions {c.get("impressions")}' if c.get('impressions') is not None else None)
            elif now < due:
                e['ctr_48h_pct'] = fig(None, 'MISSING', 'Studio only (Analytics API v2 has no impressions/CTR)', f'48h window not closed; closes {due.strftime("%Y-%m-%d %H:%M")} ET.')
            else:
                e['ctr_48h_pct'] = fig(None, 'MISSING', 'Studio only (Analytics API v2 has no impressions/CTR)', 'Window closed; daily routine must read Studio Reach and pass it via --studio-json.')
            e.update(video_metrics(an, vid, pub_et.date().isoformat() if False else pub[:10], end_day, secs, studio))
        else:
            e['note'] = f'{priv.capitalize()}, tracked once Public'
        videos.append(e)

    # ---- Pivot triggers (state only from labelled figures above)
    pub_videos = [v for v in videos if v.get('privacy', {}).get('value') == 'public']
    ctr_vals = [(v['id'], v['ctr_48h_pct']['value']) for v in pub_videos if v.get('ctr_48h_pct', {}).get('value') is not None]
    ret_ordered = sorted(pub_videos, key=lambda v: v['public_at']['value'])
    ret_vals = [v['retention_30s_pct']['value'] for v in ret_ordered if v.get('retention_30s_pct', {}).get('value') is not None]
    ret_miss = len(ret_ordered) - len(ret_vals)
    def trig_ctr():
        if not ctr_vals: return 'NOT EVALUABLE', 'MISSING', 'No 48h CTR measured yet; first window closes ' + min(v['ctr_48h_due'] for v in pub_videos)[:16].replace('T', ' ') + ' ET (Studio-only metric).'
        bad = [x for x in ctr_vals if x[1] < 5.0]
        return ('TRIGGERED' if bad else 'CLEAR'), 'CURRENT', f'{len(bad)} of {len(ctr_vals)} measured videos under 5.0%.'
    def trig_ret():
        if len(ret_vals) < 3: return 'NOT EVALUABLE', 'MISSING', f'Needs 3 consecutive measured videos; {len(ret_vals)} measured, {ret_miss} Public videos without Analytics rows yet.'
        last3 = ret_vals[-3:]
        return ('TRIGGERED' if all(x < 60 for x in last3) else 'CLEAR'), 'CURRENT', f'Last 3 (Public order): {last3}'
    def trig_h():
        due = '2027-01-10'
        if day >= due and earn_val is not None:
            return ('TRIGGERED' if earn_val < 1000 else 'CLEAR'), ('CURRENT' if earn_current else 'LAST-KNOWN'), f'Earn {earn_val} h as of {earn_asof}.'
        return 'NOT YET DUE', ('LAST-KNOWN' if earn_val is not None else 'MISSING'), (f'Due {due}. Last-known valid public watch hours {earn_val} (Studio Earn, as of {earn_asof}).' if earn_val is not None else f'Due {due}. No hours reading.')
    pivots = []
    for key, label, thr, action, fn in [
        ('ctr_48h', '48h CTR', '< 5.0%', 'Title/Thumb Option B swap (YCM) + GD audit', trig_ctr),
        ('retention_30s', '30s retention', '< 60% on 3 consecutive videos', '< 12s cold open (Gemini)', trig_ret),
        ('watch_hours', 'Valid public watch hours', '< 1,000 by 2027-01-10 (end of Wk 5)', '15-20 min search-pillar pivot (Gemini)', trig_h)]:
        s, lab, note = fn()
        pivots.append({'key': key, 'label': label, 'threshold': thr, 'action': action, 'state': s, 'label_status': lab, 'note': note})

    # ---- Revenue / spend (vault only)
    spend_val = vb['spend'] if vb else None
    same_month = bool(vb) and vb['day'][:7] == day[:7]
    spend = {
        'cap_usd': SPEND_CAP, 'flag_usd': SPEND_FLAG, 'month': day[:7], 'plan': SPEND_PLAN,
        'mtd_usd': fig(spend_val if same_month else None, 'LAST-KNOWN' if same_month else ('UNVERIFIED' if vb else 'MISSING'), VAULT_ROW_SRC,
                       (f'ElevenLabs Creator logged {vb["day"]}; no separate spend ledger exists for @ericchez in the vault (Projects/ledger-and-ruin/spend-tracker.md covers L&R only).' if vb else 'No scoreboard row.'),
                       as_of=vb['day'] if vb else None),
    }
    sv = spend['mtd_usd']['value']
    spend['state'] = ('FLAG Board-Business-Cost (>= $42)' if sv is not None and sv >= SPEND_FLAG else
                      f'OK, under ${SPEND_FLAG} flag' if sv is not None else 'UNVERIFIED')
    rev_status = 'LAST-KNOWN' if vb and vb['cumulative'] is not None else 'UNVERIFIED'
    rev_src = VAULT_ROW_SRC + (' (Studio/Awin/Gumroad not re-read this run)')
    revenue = {
        'target_usd': REV_TARGET, 'window': list(WINDOW),
        'cumulative_usd': fig(vb['cumulative'] if vb else None, rev_status, rev_src, as_of=vb['day'] if vb else None),
        'adsense_usd': fig(vb['adsense'] if vb else None, rev_status, rev_src, f'Analytics token has no yt-analytics-monetary scope; estimatedRevenue returns 401. Channel is pre-YPP.' if not has_monetary else None, as_of=vb['day'] if vb else None),
        'affiliates_usd': fig(vb['affiliates'] if vb else None, rev_status, rev_src, 'Affiliate payout dashboards (Awin, Railway, ElevenLabs) are Eric-owned and not readable here.', as_of=vb['day'] if vb else None),
        'packs_usd': fig(vb['packs'] if vb else None, rev_status, rev_src, 'Gumroad workflow-pack-ep01 is an unpublished draft (not for sale) per Projects/ericchez-ai/monetization-links.md.', as_of=vb['day'] if vb else None),
    }

    ypp = {
        'subs_target': tgt_s,
        'subs_exact': fig(subs_exact, 'CURRENT' if subs_exact is not None else 'MISSING', 'Studio exact count' if subs_exact is not None else 'Studio exact subscriber count (not available this run)', None if subs_exact is not None else 'Studio not read this run (no browser by design); daily routine passes it via --studio-json. Never falls back to the rounded API value.'),
        'subs_last_known': fig(subs_known, 'LAST-KNOWN', known.get('src') or 'none', as_of=subs_known_asof) if subs_known is not None and subs_exact is None else None,
        'subs_api_rounded': fig(int(st['subscriberCount']), 'CURRENT', f'Data API channels.list {now.isoformat(timespec="minutes")}', 'Rounded; never used as the exact count.'),
        'watch_hours_target': fig(tgt_h, tgt_h_status, 'Studio Earn meter' if tgt_h_status == 'CURRENT' else 'Brief/charter (4,000); live Earn meter target to be read by the daily Studio routine'),
        'valid_public_hours': fig(earn_val, 'CURRENT' if earn_current else ('LAST-KNOWN' if earn_val is not None else 'UNVERIFIED'),
                                  known.get('src') or 'none', ('Studio Earn qualified public watch hours.' + ('' if earn_current else ' Studio not read this run; Analytics API cannot give the Earn (public-only) figure.')), as_of=earn_asof),
        'analytics_365d': fig(an365, 'UNVERIFIED', 'YouTube Analytics API (all-visibility watch time, NOT the Earn figure)', 'Includes non-public/legacy watch time; differs from Studio Earn.') if an365 else None,
    }
    if ypp['subs_last_known'] is None: ypp.pop('subs_last_known')
    if ypp['analytics_365d'] is None: ypp.pop('analytics_365d')

    kp = {
        'subs': subs_exact, 'subs_api_rounded': int(st['subscriberCount']),
        'subs_status': 'CURRENT' if subs_exact is not None else 'MISSING',
        'subs_note': ('Studio exact count.' if subs_exact is not None else f'Studio exact subs not read this run; Data API rounded {st["subscriberCount"]} stored separately. Last-known Studio {subs_known} as of {subs_known_asof}.'),
        'subs_last_known': subs_known, 'subs_last_known_as_of': subs_known_asof,
        'earn': earn_val if earn_current else None, 'earn_status': 'CURRENT' if earn_current else 'UNVERIFIED',
        'earn_last_known': None if earn_current else earn_val, 'earn_last_known_as_of': None if earn_current else earn_asof,
        'earn_target': tgt_h, 'earn_as_of': earn_asof if earn_current else None,
        'an7': an7['watch_hours'] if an7 else None, 'views7': an7['views'] if an7 else None,
        'an28': an28['watch_hours'] if an28 else None, 'views28': an28['views'] if an28 else None,
        'an7_range': an7['range'] if an7 else None, 'an28_range': an28['range'] if an28 else None,
        'analytics_status': 'CURRENT' if end_day else 'MISSING',
        'analytics_note': f'YouTube Analytics API, data through {end_day} (API lags ~3 days; all-visibility, not cross-checked with Studio).',
        'day_views': d_row[1] if d_row else None, 'day_watch_hours': round(d_row[2] / 60, 2) if d_row else None, 'day_date': end_day,
        'channel_views': int(st['viewCount']), 'video_count': int(st['videoCount']),
        'public_video_count': len(pub_videos),
        'spend_mtd_usd': spend['mtd_usd']['value'], 'spend_cap_usd': SPEND_CAP, 'spend_flag_usd': SPEND_FLAG,
    }
    latest = {
        'day': day, 'generated_at': now.isoformat(timespec='seconds'), 'lane': 'ericchez-ai',
        'channel': handle or '@ericchez', 'channel_name_seen': name, 'channel_id': EXPECTED_ID,
        'identity': {'check': 'PASS', 'method': 'Data API channels.list(mine=true) id == ' + EXPECTED_ID, 'at': now.isoformat(timespec='seconds')},
        'kpis': kp, 'ypp': ypp, 'videos': videos, 'pivots': pivots, 'revenue': revenue, 'spend': spend,
        'studio_known': studio_known,
        'content_source': f'Data API + Analytics API (read-only token {os.path.basename(TOKEN)}; scopes incl. yt-analytics.readonly, monetary scope {"present" if has_monetary else "absent"}); vault scoreboard {VAULT_ROW_SRC}. Studio not read this run; daily routine does Studio eyes-on.',
        'content': [{'id': v['id'], 'title': v.get('title'), 'views': v.get('views', {}).get('value')} for v in videos if v.get('views')],
        'recs': [], 'no_vidiq': True,
    }
    snap = {'day': day, 'subs': subs_exact, 'subs_api_rounded': kp['subs_api_rounded'], 'subs_last_known': subs_known, 'subs_last_known_as_of': subs_known_asof,
            'earn': kp['earn'], 'earn_last_known': kp['earn_last_known'], 'earn_as_of': earn_asof,
            'an7': kp['an7'], 'views7': kp['views7'], 'an28': kp['an28'], 'views28': kp['views28'],
            'day_views': kp['day_views'], 'day_watch_hours': kp['day_watch_hours'], 'day_date': end_day,
            'public_views': {v['id']: v['views']['value'] for v in pub_videos},
            'spend_mtd_usd': kp['spend_mtd_usd'], 'cumulative_revenue_usd': revenue['cumulative_usd']['value'],
            'channel': handle or '@ericchez', 'channel_id': EXPECTED_ID, 'lane': 'ericchez-ai',
            'source': f'Data API + Analytics API (through {end_day}); Studio {"read" if studio else "not read (LAST-KNOWN carried)"}; vault scoreboard'}
    try: snaps = json.load(open(os.path.join(OUT, 'snapshots.json')))
    except (OSError, ValueError): snaps = []
    snaps = [snap] + [s for s in snaps if s.get('day') != day]
    snaps.sort(key=lambda s: s['day'], reverse=True)
    if a.dry_run:
        print(json.dumps({'latest': latest, 'snapshot': snap}, indent=1)[:6000]); return
    os.makedirs(OUT, exist_ok=True)
    json.dump(latest, open(os.path.join(OUT, 'latest.json'), 'w'), indent=2, ensure_ascii=False); open(os.path.join(OUT, 'latest.json'), 'a').write('\n')
    json.dump(snaps, open(os.path.join(OUT, 'snapshots.json'), 'w'), indent=2, ensure_ascii=False); open(os.path.join(OUT, 'snapshots.json'), 'a').write('\n')
    print(f'ok {day}: identity PASS; {len(pub_videos)} public videos; analytics through {end_day}; snapshots={len(snaps)}')


if __name__ == '__main__':
    main()
