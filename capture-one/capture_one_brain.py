"""Capture One, as you work: what changed since the last run, handed to Mother's inbox.

capture-one-brain.applescript (Capture One's Scripts menu) reads the current collection and passes it here as a
tab-separated file, one variant a line:

    id, name, rating, color tag, pick, styles, then the adjustments in FIELDS order (empty when not read)

Ratings, colour tags and picks are read for every variant; adjustments only for the selected ones (what he is
working on), so a big collection stays quick. This file keeps what it saw last in its own folder and sends only
what changed. The first time it sees a collection it only takes note of where things stand.

Reads only. Nothing is ever changed in Capture One.

    python3 capture_one_brain.py read <file.tsv> <collection name>
    python3 capture_one_brain.py kinds
    python3 capture_one_brain.py switch <kind> on|off
    python3 capture_one_brain.py auto on|off [minutes]   runs on its own while Capture One is open (capture_one_auto.py)
"""
import os
import sys
from collections import Counter

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shared'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # installed: brain_inbox.py sits beside this file
import brain_inbox as inbox  # noqa: E402

APP_ID = 'capture-one'
NAME = 'Capture One'
BLURB = 'Notes the ratings, colour tags, picks and edits you make in Capture One, on its own while it is open.'
KINDS = [
    {'id': 'ratings', 'name': 'Ratings', 'says': 'The star rating you give a frame, and the frame’s file name.'},
    {'id': 'colors', 'name': 'Colour tags', 'says': 'The colour tag you give a frame (1 red to 7 purple).'},
    {'id': 'picks', 'name': 'Picks', 'says': 'Which variant of an image you pick.'},
    {'id': 'edits', 'name': 'Edits', 'says': 'The adjustment numbers and style names on the frames you have selected.'},
]
# Capture One's AppleScript names, in the order the AppleScript writes them, and the names Mother reads catalogs by.
FIELDS = [
    ('exposure', 'Exposure'), ('contrast', 'Contrast'), ('brightness', 'Brightness'), ('saturation', 'Saturation'),
    ('highlight recovery', 'HighlightRecovery'), ('shadow recovery', 'ShadowRecovery'),
    ('white recovery', 'WhiteRecovery'), ('black recovery', 'BlackRecovery'),
    ('temperature', 'WhiteBalanceTemperature'), ('tint', 'WhiteBalanceTint'),
    ('clarity amount', 'Clarity'), ('clarity structure', 'ClarityStructure'), ('dehaze amount', 'Dehaze'),
    ('vignetting amount', 'Vignetting'), ('film grain impact', 'FilmGrain'),
    ('film curve', 'FilmCurve'), ('color profile', 'ICCProfile'),
]
TEXT_FIELDS = {'FilmCurve', 'ICCProfile'}
FIRST = 6  # columns before the adjustments


def number(text):
    """A number as AppleScript wrote it (some Macs write 0,5 for 0.5), or None."""
    try:
        return float(str(text).strip().replace(',', '.'))
    except ValueError:
        return None


def parse(text):
    """The AppleScript's lines, as {id: {name, rating, color, pick, styles, settings or None}}."""
    out = {}
    for raw in text.splitlines():
        cols = raw.split('\t')
        if len(cols) < FIRST or not cols[0].strip():
            continue
        rest = cols[FIRST:]
        settings = None
        if any(value.strip() for value in rest):
            settings = {}
            for (_, field), value in zip(FIELDS, rest):
                if field in TEXT_FIELDS:
                    if value.strip():
                        settings[field] = inbox.short(os.path.basename(value.strip()))
                else:
                    got = number(value)
                    if got is not None:
                        settings[field] = round(got, 2)
        out[cols[0].strip()] = {
            'name': inbox.short(cols[1]), 'rating': int(number(cols[2]) or 0), 'color': int(number(cols[3]) or 0),
            'pick': cols[4].strip().lower() == 'true', 'styles': inbox.short(cols[5]), 'settings': settings,
        }
    return out


def edit_context(settings, styles):
    """What goes with an edit: the adjustments that are not at zero, and the styles applied."""
    context = {key: value for key, value in settings.items() if value not in (0, 0.0, '')}
    if styles:
        context['styles'] = styles
    return context


def cull_marks(env=None):
    """The marks Cull Assist set (rating-guide.md): { 'stars': names it gave 1 star, 'tags': {name: colour} }.
    They are Mother's own suggestions, not his choices, so they are never handed to her as his."""
    where = (env or os.environ).get('CULL_ASSIST_DIR') or os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'Cull Assist')
    tags = inbox.load_json(os.path.join(where, 'tag_state.json'), {})
    stars = inbox.load_json(os.path.join(where, 'star_state.json'), {})
    return {'stars': {os.path.basename(path) for path in stars}, 'tags': {os.path.basename(path): tag for path, tag in tags.items()}}


def changes(seen, now, at, known, marks=None):
    """The action lines for what changed between what it saw last and now.

    known: whether this collection was seen before. If not, nothing is sent (it only takes note).
    marks: cull_marks(); a 1 star or a colour Cull Assist set is not his, so it is not sent."""
    marks = marks or {'stars': set(), 'tags': {}}
    lines = []
    if not known:
        return lines
    for vid, one in now.items():
        was = seen.get(vid)
        if was is None:
            was = {'rating': 0, 'color': 0, 'pick': False, 'sent': None}
        hers = (one['rating'] == 1 and was['rating'] == 0 and one['name'] in marks['stars'],
                one['color'] and marks['tags'].get(one['name']) == one['color'])
        if one['rating'] != was['rating'] and not hers[0]:
            lines.append(inbox.action(APP_ID, 'ratings', 'rate', one['name'], at, {'stars': one['rating']}))
        if one['color'] != was['color'] and not hers[1]:
            lines.append(inbox.action(APP_ID, 'colors', 'change', one['name'], at, {'color': one['color']}))
        if one['pick'] and not was['pick']:
            lines.append(inbox.action(APP_ID, 'picks', 'pick', one['name'], at))
        if one['settings'] is not None:
            context = edit_context(one['settings'], one['styles'])
            if context and context != was.get('sent'):
                lines.append(inbox.action(APP_ID, 'edits', 'change', one['name'], at, context))
    return [line for line in lines if line]


def remember(seen, now):
    """What it saw, kept for next time; an edit is kept as what was sent. The name is kept for Cull Assist's report
    card, which matches his stars to her marks by file name."""
    out = dict(seen)
    for vid, one in now.items():
        sent = edit_context(one['settings'], one['styles']) if one['settings'] is not None else (seen.get(vid) or {}).get('sent')
        out[vid] = {'name': one['name'], 'rating': one['rating'], 'color': one['color'], 'pick': one['pick'], 'sent': sent}
    return out


# What each star means in his rating guide (rating-guide.md).
STAR_WORDS = {5: ('final', 'finals'), 4: ('wild card', 'wild cards'), 3: ('knocked down or the raw of a TIFF',) * 2,
              2: ('behind the scenes',) * 2, 1: ('proof from his cull', 'proofs from his cull'), 0: ('unrated',) * 2}


def star_words(stars, count):
    return '%d %s (%d star%s)' % (count, STAR_WORDS[stars][0 if count == 1 else 1], stars, '' if stars == 1 else 's')


def session_lessons(lines, at):
    """One lesson for the run's ratings, in plain words by his rating guide: how many frames got how many stars."""
    stars = Counter(line['context']['stars'] for line in lines if line['kind'] == 'ratings')
    if not stars:
        return []
    parts = ', '.join(star_words(s, n) for s, n in sorted(stars.items(), reverse=True) if s in STAR_WORDS)
    return [inbox.lesson('ratings:%s' % at[:10], 'Rated %d frames in Capture One on %s: %s.' % (sum(stars.values()), at[:10], parts), 'ratings', at)]


def run_read(tsv, collection, env=None, clock=None):
    """One run: read the AppleScript's file, send what changed, keep what it saw. Gives the inbox file or None."""
    own = inbox.own_dir('capture-one', env)
    state = inbox.load_json(os.path.join(own, 'seen.json'), {})
    switches = inbox.load_json(os.path.join(own, 'switches.json'), {})
    try:
        with open(tsv, encoding='utf-8') as got:
            now = parse(got.read())
    except OSError:
        return None
    key = inbox.short(collection) or 'collection'
    at = inbox.now_iso(clock)
    lines = changes(state.get(key, {}), now, at, key in state, cull_marks(env))
    state[key] = remember(state.get(key, {}), now)
    inbox.save_json(os.path.join(own, 'seen.json'), state)
    app = inbox.app_json(APP_ID, NAME, BLURB, KINDS, switches)
    sent = inbox.hand_over(app, session_lessons(lines, at), lines, inbox.connected_dir(env), clock)
    if sent:  # when the last note went, for Mother's Settings > Learning (capture_one_auto.py reports it)
        inbox.save_json(os.path.join(own, 'last-note.json'), {'at': at})
    return sent


def run_switch(kind, on, env=None):
    """Flip one kind on or off. Gives the words to show, or an error."""
    if kind not in [one['id'] for one in KINDS]:
        return 'No kind called %s. Kinds: %s.' % (kind, ', '.join(one['id'] for one in KINDS))
    path = os.path.join(inbox.own_dir('capture-one', env), 'switches.json')
    switches = inbox.load_json(path, {})
    switches[kind] = on
    inbox.save_json(path, switches)
    return '%s is %s.' % (kind, 'on' if on else 'off')


def kinds_text(env=None):
    """Every kind it records, in plain words, with its switch."""
    switches = inbox.load_json(os.path.join(inbox.own_dir('capture-one', env), 'switches.json'), {})
    return '\n'.join('%s  %s: %s' % ('on ' if switches.get(k['id'], True) else 'off', k['name'], k['says']) for k in KINDS)


def main(argv, env=None):
    if len(argv) == 3 and argv[0] == 'read':
        run_read(argv[1], argv[2], env)
        return 0
    if argv == ['kinds']:
        print(kinds_text(env))
        return 0
    if len(argv) == 3 and argv[0] == 'switch' and argv[2] in ('on', 'off'):
        print(run_switch(argv[1], argv[2] == 'on', env))
        return 0
    if len(argv) in (2, 3) and argv[0] == 'auto' and argv[1] in ('on', 'off'):
        import capture_one_auto as auto
        auto.write_settings(on=argv[1] == 'on', minutes=argv[2] if len(argv) == 3 else None, env=env)
        print(auto.status_text(env))
        return 0
    print('Use: read <file.tsv> <collection> | kinds | switch <kind> on|off | auto on|off [minutes]')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
