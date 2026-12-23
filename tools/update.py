"""Read-only updater. For each channel in channels.json writes data/<slug>/tracking.json from
public YouTube pages (yt-dlp), the Studio reading already in data/<slug>/latest.json, and the
DistroKid registry CSV (UNVERIFIED Spotify links left out). No keys, no writes anywhere else.
  python3 tools/update.py [--only morntide] [--registry PATH] [--dry-run]
DistroKid was retired on Dec 23, 2026. If the registry CSV is missing, unreadable, or older than
STALE_DAYS (7) by file mtime, the releases step is skipped with a WARNING and each channel keeps the
releases already in its data/<slug>/tracking.json. --dry-run computes everything but writes nothing."""
import json, csv, argparse, subprocess, datetime, os
p = argparse.ArgumentParser()
p.add_argument('--only'); p.add_argument('--dry-run', action='store_true'); p.add_argument('--registry', default='/workspace/registry/distrokid_streaming_registry.csv')
a = p.parse_args()
STALE_DAYS = 7
LINKS = ['Spotify URL', 'Apple Music URL', 'YouTube Music URL', 'Amazon Music URL']

def tab(ch_id, t):
    r = subprocess.run(['yt-dlp', '--flat-playlist', '-J', f'https://www.youtube.com/channel/{ch_id}/{t}'],
                       capture_output=True, text=True)
    return json.loads(r.stdout) if r.returncode == 0 else {"entries": []}

def releases(artist):
    out = []
    for r in csv.DictReader(open(a.registry, encoding='utf-8')):
        if r['Artist/Channel'] != artist: continue
        st = {c.split()[0]: r[c] for c in LINKS if r[c].startswith('http')}  # skips UNVERIFIED
        for part in r['Other (Tidal/Deezer)'].split('|'):
            n, _, u = part.strip().partition(': ')
            if u.startswith('http'): st[n.split()[0]] = u
        out.append({"title": r['Release title'], "type": r['Type'], "date": r['Release date'],
                    "status": r['Distro status'], "stores": st, "checked": r['Last checked (ET)']})
    return sorted(out, key=lambda r: r['date'], reverse=True)

def registry_status():
    """None if the DistroKid CSV is usable, else a reason string."""
    if not os.path.isfile(a.registry):
        return f"missing ({a.registry})"
    age = (datetime.datetime.now().timestamp() - os.path.getmtime(a.registry)) / 86400
    if age > STALE_DAYS:
        return f"stale ({a.registry} last modified {age:.1f} days ago, limit {STALE_DAYS} days)"
    try:
        with open(a.registry, encoding='utf-8') as f:
            cols = csv.DictReader(f).fieldnames or []
        need = ['Artist/Channel', 'Release title', 'Type', 'Release date', 'Distro status',
                'Other (Tidal/Deezer)', 'Last checked (ET)'] + LINKS
        miss = [c for c in need if c not in cols]
        if miss:
            return f"unreadable ({a.registry} lacks columns {miss})"
    except (OSError, UnicodeDecodeError, csv.Error) as e:
        return f"unreadable ({a.registry}: {e})"
    return None

REG_SKIP = registry_status()
if REG_SKIP:
    print(f"WARNING: DistroKid registry {REG_SKIP}; skipping DistroKid releases, keeping existing releases in tracking.json")

row = lambda e: {"id": e['id'], "title": e.get('title'), "views": e.get('view_count'),
                 "duration": e.get('duration'), "live": e.get('live_status')}
for c in json.load(open('channels.json')):
    if c.get('web_only') or (a.only and c['slug'] != a.only): continue
    if not c.get('channel_id'):  # non-YouTube lanes (e.g. la-libreta app/web) have no channel_id
        print(c['slug'], 'skipped: no channel_id (not a YouTube channel)'); continue
    path = f"data/{c['slug']}"
    L = json.load(open(f'{path}/latest.json')); k = L.get('kpis', {})
    prev = json.load(open(f'{path}/tracking.json')) if os.path.exists(f'{path}/tracking.json') else {}
    V, S = tab(c['channel_id'], 'videos'), tab(c['channel_id'], 'streams')
    streams = [row(e) for e in S['entries']]
    tag = (c.get('live_tag') or '').lower()
    for s in streams: s['tag'] = c['live_tag'] if tag and tag.split()[-1] in (s['title'] or '').lower() else None
    d = {"fetched": datetime.datetime.now().astimezone().isoformat(timespec='minutes'),
         "subs_public": V.get('channel_follower_count'), "studio_day": L.get('day'),
         "subs_studio": k.get('subs'), "earn": k.get('earn'),
         "uploads": [row(e) for e in V['entries']], "streams": streams,
         "releases": releases(c['artist']) if not REG_SKIP else prev.get('releases', []),
         "sources": {"youtube": "yt-dlp public /videos and /streams tabs",
                     "hours": f"YouTube Studio Earn reading in {path}/latest.json ({L.get('day')})",
                     "releases": "DistroKid Streaming Link Registry CSV"}}
    if not a.dry_run:
        json.dump(d, open(f'{path}/tracking.json', 'w'), ensure_ascii=False, indent=1)
    print(c['slug'], 'subs', d['subs_public'], 'uploads', len(d['uploads']), 'lives', len(streams),
          'tagged', sum(1 for s in streams if s['tag']), 'releases', len(d['releases']),
          '(kept, DistroKid skipped)' if REG_SKIP else '', '(dry-run, not written)' if a.dry_run else '')
