#!/usr/bin/env python3
"""YouTube viewer-comment feedback loop for Eric's 5 channels ($0, read-only on YouTube).

Part 1 of Antigravity's handoff Handoffs/ycm/2026-12-30-wire-youtube-comment-feedback-loop-per-video-kpis-across-all.md
(Workflows/Customer Feedback Loop.md).

For each lane: HARD identity check (channels.list mine=True == expected channel id), then
commentThreads.list(allThreadsRelatedToChannelId=<id>, order=time, maxResults=50) (+ inline replies and
any remaining replies via comments.list). Comments written by the channel itself are skipped.
Every viewer comment is scrubbed (URLs -> [link], emails, phone numbers, @handles, bare domains,
street addresses; author name / author channel id / profile image / raw comment id never written),
classified into one of the 6 comment patterns, deduplicated by
id = fb-yt-cmt-<lane>-<sha1(comment_id)[:12]> against shared/learning-log.jsonl, and new lines are
appended with stream="youtube_feedback", source="youtube-comments", pii_scrubbed=true.

New factual_or_link_issue (p0) lines -> PII-free triage note in Handoffs/antigravity/.

Never prints tokens. Never edits YouTube. No vidIQ. $0.

Usage (repo root /workspace/analytics-desk):
  /workspace/ytauth-venv/bin/python tools/youtube_comment_feedback.py [--dry-run] [--pages 1]
      [--lanes chezerecta,morntide,...] [--vault /workspace/eric-main-vault] [--since-days N] [--self-test]
"""
import argparse, hashlib, json, os, re, sys, unicodedata
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ET = ZoneInfo('America/New_York')
TOKENS = '/workspace/youtube-media-manager/api/tokens/'
VAULT = '/workspace/eric-main-vault'
LANES = {
    # lane: (expected channel id, data token, handle)
    'chezerecta': ('UC9HS14jsqdRpXw9tGBPckeg', 'chezerecta.json', '@DJChezerecta'),
    'morntide': ('UCjIlIYsKiIyUOVsHpItKOWA', 'morntide.json', '@morntidemusic'),
    'ledger-and-ruin': ('UCS-6nTe2OvY-DCUWZW2yCog', 'wren.json', '@FilingZero'),
    'apogee-zero': ('UCGMU27eYC8bXvGFJScRfgAA', 'apogee_zero.json', '@ApogeeZero'),
    'ericchez-ai': ('UCapWr118A30WV240rJzaELw', 'ericchez.json', '@ericchez'),
}
PATTERNS = {
    'factual_or_link_issue': ('p0', 'open'),
    'audio_or_voice_feedback': ('p1', 'open'),
    'visual_or_pacing_feedback': ('p1', 'open'),
    'dialect_or_cultural_feedback': ('p1', 'open'),
    'audience_topic_request': ('p2', 'open'),
    'audience_praise_theme': ('p2', 'logged'),
}
MAXLEN = 220


# ---------------------------------------------------------------- scrubber
URL_RE = re.compile(r'(?:https?://|www\.)\S+|\b[\w-]+\.(?:com|net|org|io|do|co|me|tv|app|ly|link|xyz|info|ai)\b(?:/\S*)?', re.I)
EMAIL_RE = re.compile(r'[\w.+-]+\s?(?:@|\[at\]|\(at\))\s?[\w-]+\.[\w.]+', re.I)
HANDLE_RE = re.compile(r'(?<!/)@[\w.\-]*[\w\-]', re.U)
PHONE_RE = re.compile(r'(?<![\w:/-])\+?\(?\d(?:[\s().-]*\d){6,14}(?![\w/-])')
ISO_DATE_RE = re.compile(r'\d{4}-\d{2}-\d{2}')
ADDRESS_RE = re.compile(r'\b\d{1,5}\s+(?:[A-Z][\w.]*\s+){1,3}(?:street|st|avenue|ave|road|rd|blvd|boulevard|drive|dr|lane|ln|calle|avenida)\b\.?', re.I)
ID_RE = re.compile(r'\b(?:UC[\w-]{22}|Ug[\w-]{20,})\b')


def scrub(text):
    s = unicodedata.normalize('NFC', text or '')
    s = s.replace('\r', ' ').replace('\n', ' ').replace('\u200b', '')
    s = EMAIL_RE.sub('[email]', s)
    s = URL_RE.sub('[link]', s)
    s = HANDLE_RE.sub('[handle]', s)
    s = PHONE_RE.sub(lambda m: m.group(0) if ISO_DATE_RE.search(m.group(0)) else '[phone]', s)
    s = ADDRESS_RE.sub('[address]', s)
    s = ID_RE.sub('[id]', s)
    s = re.sub(r'\s+', ' ', s).strip()
    if len(s) > MAXLEN:
        s = s[:MAXLEN - 1].rstrip() + '\u2026'
    return s


def pii_hits(s):
    """Return labels of PII patterns still present (used as a post-scrub gate)."""
    hits = []
    if re.search(r'https?://|www\.', s, re.I): hits.append('url')
    if EMAIL_RE.search(s): hits.append('email')
    if HANDLE_RE.search(s): hits.append('handle')
    if ID_RE.search(s): hits.append('id')
    return hits


# ---------------------------------------------------------------- classifier
def fold(s):
    s = unicodedata.normalize('NFKD', s.lower())
    return ''.join(c for c in s if not unicodedata.combining(c))

FACTUAL = [
    r'\b(?:broken|dead)\s+link', r'\blink\s+(?:is\s+)?(?:broken|dead|not working|doesn.?t work|does not work)',
    r'\benlace\s+(?:roto|no funciona|caido)', r'\blink\s+roto', r'\b404\b',
    r'\bwrong\s+(?:number|fact|figure|date|year|song|track|timestamp|name|title|info|information|link|company|data)',
    r'\b(?:incorrect|inaccurate|false|not true|not correct|mistaken)\b', r'\b(?:dato|numero|cifra|fecha|nombre)\s+(?:incorrecto|equivocado|erroneo)',
    r'\b(?:cancion|tema)\s+equivocad[oa]', r'\bthat(?:\'s| is) not\b', r'\beso no es\b', r'\bno es (?:esa|ese|la cancion|el tema)\b',
    r'\b(?:missing|no|without|sin)\s+(?:captions?|subtitles?|subtitulos|cc)\b', r'\b(?:audio|sound)\s+(?:error|missing|is missing|cut|cuts out|gone|problem)',
    r'\b(?:sin|no hay|no tiene)\s+(?:audio|sonido)', r'\berror\b.*\b(?:link|enlace|timestamp|minuto)',
    r'\btimestamp(?:s)?\s+(?:wrong|off|incorrect)',
    r'\blinks?\b.{0,60}\b(?:broken|dead|not working|doesn.?t work|does not work|down)\b',
    r'\b(?:enlace|link)s?\b.{0,40}\b(?:roto|rotos|no funciona|caido)\b',
    r'\btimestamps?\b.{0,40}\b(?:wrong|off|incorrect|equivocad)\w*',
    r'\b(?:wrong|incorrect)\b.{0,30}\b(?:timestamp|track|song|link)\b', r'\bminutos?\s+(?:mal|equivocad)',
]
AUDIO = [
    r'\bmezclas?\b', r'\bmix(?:es|ing)?\b(?! of)', r'\bvolume[n]?\b', r'\bvolumen\b', r'\bloud\b', r'\bquiet\b', r'\bbajo el volumen',
    r'\baudio\b', r'\bsound\b', r'\bsonido\b', r'\bvoice\b', r'\bvoz\b', r'\bnarrat', r'\blocuci', r'\breverb', r'\becho\b', r'\beco\b',
    r'\bcrowd\b', r'\bmultitud\b', r'\baplausos?\b', r'\bapplause\b', r'\blyrics?\b', r'\bletras?\b', r'\bsubtit', r'\bcaptions?\b',
    r'\bsync', r'\bdesincron', r'\bdistorsi', r'\bclipping\b', r'\blufs\b', r'\bmusic (?:is )?too', r'\bmusica (?:muy|esta muy) (?:alta|baja|fuerte)',
    r'\btransition', r'\btransicion',
]
VISUAL = [
    r'\bthumbnail', r'\bminiatura', r'\bvisual', r'\bvideo\b', r'\bimagen(?:es)?\b', r'\bgraphics?\b', r'\bgraficos?\b',
    r'\bpacing\b', r'\britmo visual', r'\btimer\b', r'\btemporizador', r'\btoo (?:fast|slow)', r'\b(?:muy|demasiado) (?:rapido|lento)',
    r'\bfast\b', r'\bslow\b', r'\bblurry\b', r'\bborros', r'\bpixel', r'\bresoluci', r'\b4k\b', r'\bai looks\b', r'\blooks? (?:trashy|cheap|bad)',
    r'\bb-?roll\b', r'\bescenas?\b', r'\bscenes?\b', r'\btext (?:is )?(?:too )?(?:small|hard)', r'\bletra pequena', r'\bfootage\b',
]
DIALECT = [
    r'\baccento?\b', r'\bacent\w*', r'\bdialect\w*', r'\bdominican\w* (?:spanish|accent|slang)', r'\b(?:jerga|modismos?)\b',
    r'\b(?:puertorriquen|cuban|boricua|carib)\w* (?:accent|spanish|dialect)', r'\bpronunc', r'\btranslat\w*', r'\btraduc\w*',
    r'\bcultur\w*', r'\bspanglish\b', r'\bslang\b', r'\bregionalism',
]
AUDIO_ISSUE = [r'\bvolumen?\b', r'\bvolume\b', r'\bloud\b', r'\bquiet\b', r'\breverb', r'\becho\b', r'\bsync', r'\bdistorsi', r'\bclipping\b', r'\bsubtit', r'\bcaptions?\b', r'\btoo (?:loud|quiet|low|high)\b', r'\b(?:muy|demasiado) (?:alto|bajo|fuerte)\b']
REQUEST = [
    r'\bplease (?:make|do|upload|post|add|play|include|bring)', r'\b(?:can|could) (?:you|u) (?:make|do|upload|post|add|play|include)',
    r'\bpor favor\b', r'\bpls\b', r'\bplz\b', r'\bhaz(?:me|nos)? (?:un|una|otro|otra)', r'\bhagan (?:un|una|otro|otra)', r'\bsube (?:un|una|mas)',
    r'\b(?:sugiero|sugerencia|suggest)', r'\b(?:request|pido|quisiera que|me gustaria que|ojala (?:hagas|subas|pongas))',
    r'\b(?:hubiera|habria) (?:colocado|puesto|incluido|agregado)', r'\b(?:podria|deberia)s? (?:ser|incluir|agregar|poner|considerar)',
    r'\b(?:podria|puede) ser considerad', r'\b(?:ampliar|agregar|anadir|incluir|poner|falta|falto|faltaron)\b.*\b(?:lista|cancion|tema|mix|artista)',
    r'\b(?:what|whats|what\'s|wats|wat)\b.*\b(?:song|track)\b', r'\b(?:name|nombre|titulo) (?:of|de) (?:the |la |el )?(?:song|cancion|tema|track)',
    r'\bcomo se llama\b', r'\bque cancion\b', r'\b(?:more|mas) (?:of|de|videos|mixes|mezclas|canciones|episod)', r'\bnext (?:video|episode|mix)',
    r'\bparte 2\b', r'\bpart 2\b', r'\bsegunda parte\b', r'\b(?:primero|primero)\b.*\bluego\b', r'\bdeberia\b', r'\bshould (?:be|have)\b',
    r'\bde \w+ \w+ yo\b',
]
PRAISE = [
    r'\bexcelen\w*', r'\bexelente\b', r'\bexcellent\b', r'\bgreat\b', r'\bbuen[oa]?s?\b', r'\bbuenisim\w*', r'\bmejor(?:es)?\b', r'\bbest\b',
    r'\b(?:me )?encant\w*', r'\b(?:me )?gusta\w*', r'\bmegusta\b', r'\blove\w*', r'\bamo+\b', r'\bgracias\b', r'\bthanks?\b', r'\bthank you\b',
    r'\bfelicidad\w*', r'\bfelicit\w*', r'\bhermosa?s?\b', r'\bbonit[oa]s?\b', r'\bbell[oa]s?\b', r'\blove\b', r'\bgorgeous\b', r'\bbeautiful\b',
    r'\bbrutal\b', r'\btop\b', r'\bmaxim[oa]\b', r'\bwow\b', r'\bgenia\w*', r'\binolvidable\b', r'\binnovidable\b', r'\brecuerdos?\b',
    r'\bsaludos?\b', r'\bgreetings?\b', r'\bdesde\b', r'\bfrom\b', r'\bviva\b', r'\bbendicion\w*', r'\bbless', r'\btemazo\b', r'\bsuperb?\b',
    r'\bamazing\b', r'\bawesome\b', r'\bperfect\w*', r'\bfabulos\w*', r'\bfantastic\w*', r'\bmaravill\w*', r'\blindo?s?\b', r'\bexitos?\b',
    r'\bgreat job\b', r'\bgr\w*at j\w*b\b', r'\brespect\b', r'\bcrack\b', r'\bduro\b', r'\brompiendo\b', r'\b❤|♥|😍|🥰|👏|🔥|👍|🙌|🎉',
]
NEG = [r'\bmala?s?\b', r'\bfe[ai]sim\w*', r'\bbad\b', r'\btrash\w*', r'\bhorrible\b', r'\bterrible\b', r'\bawful\b', r'\bpeor\b', r'\bworst\b',
       r'\bno (?:me )?gusta\b', r'\bdislike', r'\bboring\b', r'\baburrid', r'\bshit\w*', r'\buseless\b', r'\bpaquete\b', r'\bno sabes\b',
       r'\blo quite\b', r'\bdejen? de\b', r'\bstop\b']


def _hit(pats, s):
    return any(re.search(p, s) for p in pats)


def classify(text):
    """Return one of the 6 pattern names. Priority: P0 factual/link > audio > visual > dialect > request > praise."""
    s = fold(text or '')
    if _hit(FACTUAL, s):
        return 'factual_or_link_issue'
    if _hit(AUDIO, s) and not (_hit(PRAISE, s) and not _hit(NEG, s) and not _hit(AUDIO_ISSUE, s)):
        return 'audio_or_voice_feedback'
    if _hit(VISUAL, s):
        return 'visual_or_pacing_feedback'
    if _hit(DIALECT, s):
        return 'dialect_or_cultural_feedback'
    if _hit(REQUEST, s):
        return 'audience_topic_request'
    return 'audience_praise_theme'


def sentiment(text):
    s = fold(text or '')
    if _hit(NEG, s):
        return 'negative'
    if _hit(PRAISE, s):
        return 'positive'
    return 'neutral'


# ---------------------------------------------------------------- youtube
def creds(fname):
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    t = json.load(open(TOKENS + fname))
    c = Credentials(token=t.get('token'), refresh_token=t['refresh_token'], token_uri=t['token_uri'],
                    client_id=t['client_id'], client_secret=t['client_secret'], scopes=t.get('scopes'))
    c.refresh(Request())  # in memory only; token file is not rewritten
    return c


def yt_client(fname):
    from googleapiclient.discovery import build
    return build('youtube', 'v3', credentials=creds(fname), cache_discovery=False)


def identity_ok(yt, expected):
    items = yt.channels().list(part='id', mine=True).execute().get('items', [])
    ids = [i['id'] for i in items]
    return ids == [expected], ids


def fetch_comments(yt, cid, pages):
    """Yield (comment_id, snippet, video_id, is_reply) for threads + replies, newest first."""
    tok, n = None, 0
    out = []
    while n < pages:
        r = yt.commentThreads().list(part='snippet,replies', allThreadsRelatedToChannelId=cid, maxResults=50,
                                     order='time', textFormat='plainText', pageToken=tok).execute()
        n += 1
        for th in r.get('items', []):
            sn = th['snippet']
            top = sn['topLevelComment']
            vid = sn.get('videoId')
            out.append((top['id'], top['snippet'], vid, False))
            inline = th.get('replies', {}).get('comments', [])
            total = sn.get('totalReplyCount', 0)
            if total > len(inline):
                inline, rtok = [], None
                while True:
                    rr = yt.comments().list(part='snippet', parentId=top['id'], maxResults=100,
                                            textFormat='plainText', pageToken=rtok).execute()
                    inline += rr.get('items', [])
                    rtok = rr.get('nextPageToken')
                    if not rtok:
                        break
            for c in inline:
                out.append((c['id'], c['snippet'], vid, True))
        tok = r.get('nextPageToken')
        if not tok:
            break
    return out


def parse_ts(s):
    try:
        return datetime.fromisoformat(s.replace('Z', '+00:00'))
    except Exception:
        return None


# ---------------------------------------------------------------- log
def existing_ids(path):
    ids = set()
    if not os.path.exists(path):
        return ids
    with open(path, encoding='utf-8') as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ids.add(json.loads(line).get('id'))
            except Exception:
                continue
    return ids


def fb_id(lane, comment_id):
    return f"fb-yt-cmt-{lane}-{hashlib.sha1(comment_id.encode('utf-8')).hexdigest()[:12]}"


def self_test():
    cases = [
        ('check the link in the description, it is broken https://example.com/x?token=abc', 'factual_or_link_issue'),
        ('the timestamp for track 3 is wrong', 'factual_or_link_issue'),
        ('Buena selección musical pero muy mala mezcla', 'audio_or_voice_feedback'),
        ('Feisimas esas mezclas', 'audio_or_voice_feedback'),
        ('the voice is too quiet and there is reverb', 'audio_or_voice_feedback'),
        ('Dude. Get good. Ai looks trashy.', 'visual_or_pacing_feedback'),
        ('the thumbnail text is too small', 'visual_or_pacing_feedback'),
        ('ese acento no suena dominicano', 'dialect_or_cultural_feedback'),
        ('what the name of this song pls', 'audience_topic_request'),
        ('sugiero ampliar la lista, mi mundo con Luis Enrique podría ser considerado', 'audience_topic_request'),
        ('Excelente mix, saludos desde Venezuela', 'audience_praise_theme'),
        ('❤❤❤', 'audience_praise_theme'),
    ]
    bad = 0
    for text, want in cases:
        got = classify(text)
        ok = got == want
        bad += not ok
        print(('ok  ' if ok else 'FAIL'), want, '<-', got, '|', text[:60])
    scrubs = [
        ('hola @SomeViewer mira https://youtu.be/abc?si=tok y escribe a fan@example.com o llama +1 (809) 555-1234',
         'hola [handle] mira [link] y escribe a [email] o llama [phone]'),
        ('0:20 y 1:22 1:23', '0:20 y 1:22 1:23'),
        ('visit www.djchezerecta.com now', 'visit [link] now'),
    ]
    for src, want in scrubs:
        got = scrub(src)
        ok = got == want
        bad += not ok
        print(('ok  ' if ok else 'FAIL'), 'scrub', '|', got)
    long = scrub('palabra ' * 80)
    ok = len(long) <= MAXLEN
    bad += not ok
    print(('ok  ' if ok else 'FAIL'), 'truncate', len(long))
    print('self-test', 'PASS' if not bad else f'FAIL ({bad})')
    return bad == 0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--dry-run', action='store_true', help='classify and print; write nothing')
    ap.add_argument('--pages', type=int, default=1, help='commentThreads pages of 50 per channel (default 1)')
    ap.add_argument('--lanes', default=','.join(LANES))
    ap.add_argument('--vault', default=VAULT)
    ap.add_argument('--since-days', type=int, default=None, help='only comments published within N days')
    ap.add_argument('--self-test', action='store_true')
    a = ap.parse_args()
    if a.self_test:
        sys.exit(0 if self_test() else 1)

    log_path = os.path.join(a.vault, 'shared', 'learning-log.jsonl')
    seen = existing_ids(log_path)
    now = datetime.now(ET)
    ts = now.replace(microsecond=0).isoformat()
    cutoff = (datetime.now(timezone.utc) - timedelta(days=a.since_days)) if a.since_days else None
    report, new_lines, new_p0, failures = {}, [], [], []

    for lane in [x.strip() for x in a.lanes.split(',') if x.strip()]:
        cid, tokf, handle = LANES[lane]
        st = {'identity': None, 'threads_and_replies': 0, 'owner_skipped': 0, 'viewer_scanned': 0,
              'empty_skipped': 0, 'already_logged': 0, 'new': 0, 'new_by_pattern': {}, 'pii_gate_blocked': 0}
        report[lane] = st
        try:
            yt = yt_client(tokf)
            ok, ids = identity_ok(yt, cid)
        except Exception as e:
            st['identity'] = 'ERROR ' + type(e).__name__
            failures.append(lane)
            continue
        if not ok:
            st['identity'] = 'MISMATCH'
            failures.append(lane)
            continue
        st['identity'] = 'OK ' + cid
        try:
            rows = fetch_comments(yt, cid, max(1, a.pages))
        except Exception as e:
            st['error'] = 'comments ' + type(e).__name__ + ': ' + str(e)[:160]
            failures.append(lane)
            continue
        st['threads_and_replies'] = len(rows)
        for comment_id, sn, vid, is_reply in rows:
            if (sn.get('authorChannelId') or {}).get('value') == cid:
                st['owner_skipped'] += 1
                continue
            pub = parse_ts(sn.get('publishedAt', ''))
            if cutoff and pub and pub < cutoff:
                continue
            st['viewer_scanned'] += 1
            raw = sn.get('textOriginal') or sn.get('textDisplay') or ''
            text = scrub(raw)
            if not text:
                st['empty_skipped'] += 1
                continue
            fid = fb_id(lane, comment_id)
            if fid in seen:
                st['already_logged'] += 1
                continue
            pattern = classify(text)
            sev, status = PATTERNS[pattern]
            where = 'reply' if is_reply else 'comment'
            day = pub.astimezone(ET).date().isoformat() if pub else 'unknown date'
            summary = scrub(f'{handle.lstrip("@")} viewer {where} ({day}{", video " + vid if vid else ""}): "{text}"')
            if len(summary) > MAXLEN + 80:
                summary = summary[:MAXLEN + 79] + '\u2026'
            if pii_hits(summary):
                st['pii_gate_blocked'] += 1
                continue
            line = {'id': fid, 'stream': 'youtube_feedback', 'lane': lane, 'severity': sev, 'pattern': pattern,
                    'summary': summary, 'status': status, 'source': 'youtube-comments', 'pii_scrubbed': True, 'ts': ts}
            new_lines.append(line)
            seen.add(fid)
            st['new'] += 1
            st['new_by_pattern'][pattern] = st['new_by_pattern'].get(pattern, 0) + 1
            if sev == 'p0':
                new_p0.append(line)

    p0_note = None
    if not a.dry_run and new_lines:
        needs_nl = os.path.exists(log_path) and os.path.getsize(log_path) > 0
        with open(log_path, 'a', encoding='utf-8') as f:
            if needs_nl:
                with open(log_path, 'rb') as g:
                    g.seek(-1, 2)
                    if g.read(1) != b'\n':
                        f.write('\n')
            for line in new_lines:
                f.write(json.dumps(line, ensure_ascii=False) + '\n')
        if new_p0:
            p0_note = os.path.join(a.vault, 'Handoffs', 'antigravity', f'{now.date().isoformat()}-ycm-youtube-p0-comment-feedback.md')
            exists = os.path.exists(p0_note)
            with open(p0_note, 'a' if exists else 'w', encoding='utf-8') as f:
                if not exists:
                    f.write('---\nto: antigravity\nfrom: ycm\nstatus: open\n'
                            f'created: {now.strftime("%Y-%m-%d %H:%M")} ET\ntags:\n  - type/handoff\n  - status/active\n  - agent/shared\n---\n'
                            '# YouTube P0 viewer-comment feedback (factual or link issue)\n\n'
                            'PII-free triage list from tools/youtube_comment_feedback.py (stream=youtube_feedback, source=youtube-comments). '
                            'SLA: triage within 24h. No viewer names, handles, or comment ids are recorded.\n')
                f.write(f'\n## Run {ts}\n')
                for l in new_p0:
                    f.write(f"- {l['id']} | {l['lane']} | {l['pattern']} | {l['summary']}\n")

    out = {'ts': ts, 'dry_run': a.dry_run, 'pages': a.pages, 'lanes': report, 'new_lines': len(new_lines),
           'new_p0': len(new_p0), 'p0_note': p0_note, 'failures': failures}
    if a.dry_run:
        out['preview'] = [{k: l[k] for k in ('id', 'lane', 'severity', 'pattern', 'status', 'summary')} for l in new_lines]
    print(json.dumps(out, ensure_ascii=False, indent=1))
    sys.exit(1 if failures else 0)


if __name__ == '__main__':
    main()
