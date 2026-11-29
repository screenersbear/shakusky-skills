"""Hand notes to Mother: one stamped <app-id>-<time>.brain.json file in her inbox, per run.

The format is ../docs/lesson-format.md ("Handing over one file"). Each run writes a new file, so nothing is ever
rewritten, and Mother takes in every .brain.json in the inbox, whatever its name. If the folder is missing or the
disk is full, the notes are simply not written: the script carries on exactly as before.

Works on the Python 3.9 macOS ships with and the 3.6 Resolve may use: standard library only.
"""
import json
import os
import re
from datetime import datetime, timezone

ACTIONS = ('keep', 'cut', 'pick', 'rate', 'change', 'move', 'add', 'remove', 'accept', 'send', 'open', 'other')
MOST_ITEM = 80
MOST_CONTEXT = 400
APP_ID = re.compile(r'^[a-z0-9][a-z0-9-]*$')


def connected_dir(env=None):
    """Mother's connected folder: $BRAIN_CONNECTED_DIR, or the usual place in Application Support."""
    env = os.environ if env is None else env
    if env.get('BRAIN_CONNECTED_DIR'):
        return env['BRAIN_CONNECTED_DIR']
    return os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'shakusky-brain', 'connected')


def now_iso(clock=None):
    """The time, as Mother reads it: ISO 8601 in UTC, to the second."""
    when = clock() if clock else datetime.now(timezone.utc)
    return when.astimezone(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def short(value, most=MOST_ITEM):
    """A plain one-line string, cut to `most` characters."""
    text = ' '.join(str(value if value is not None else '').split())
    return text[:most]


def flat_context(values):
    """A flat context: plain strings (80 max), numbers and true or false, 400 characters in all. Others are dropped."""
    out = {}
    for key, value in values.items():
        if isinstance(value, bool) or isinstance(value, (int, float)):
            out[key] = value
        elif isinstance(value, str) and value.strip():
            out[key] = short(value)
        if len(json.dumps(out)) > MOST_CONTEXT:
            out.pop(key)
            break
    return out


def action(app_id, kind, verb, item, at, context=None):
    """One line of actions.jsonl, or None when it would not pass Mother's check."""
    item = short(item)
    if verb not in ACTIONS or not item or not kind:
        return None
    line = {'v': 1, 'at': at, 'app': app_id, 'kind': kind, 'action': verb, 'item': item}
    if context:
        line['context'] = flat_context(context)
    return line


def lesson(note_id, text, topic, at, about=None):
    """One lesson line of notes.jsonl: plain words, ids Mother accepts."""
    note = {'v': 1, 'at': at, 'kind': 'lesson', 'id': re.sub(r'[^A-Za-z0-9:._-]', '-', note_id)[:80],
            'text': short(text, 240), 'topic': topic}
    if about:
        note['about'] = short(about)
    return note


def app_json(app_id, name, blurb, kinds, switches):
    """app.json: who the script is and each kind with its switch (on unless he switched it off)."""
    return {'id': app_id, 'name': name, 'blurb': blurb, 'popups': 'own',
            'kinds': [dict(kind, on=switches.get(kind['id'], True)) for kind in kinds]}


def hand_over(app, notes, actions, folder=None, clock=None):
    """Write one handover file to the inbox. Gives its path, or None when there was nothing to say or it failed.

    A kind he switched off writes nothing at all."""
    if not APP_ID.match(app['id']):
        return None
    off = {kind['id'] for kind in app['kinds'] if not kind['on']}
    notes = [note for note in notes if note and note.get('topic') not in off]
    actions = [line for line in actions if line and line['kind'] not in off]
    if not notes and not actions:
        return None
    inbox = os.path.join(folder or connected_dir(), 'inbox')
    stamp = now_iso(clock).replace(':', '').replace('-', '')
    path = os.path.join(inbox, '%s-%s.brain.json' % (app['id'], stamp))
    try:
        os.makedirs(inbox, exist_ok=True)
        part = path + '.part'
        with open(part, 'w', encoding='utf-8') as out:
            json.dump({'v': 1, 'app': app, 'notes': notes, 'actions': actions}, out, ensure_ascii=False)
        os.replace(part, path)  # Mother never sees half a file
        return path
    except OSError:
        return None


def load_json(path, fallback):
    """A small JSON file of the script's own, or the fallback when it is missing or broken."""
    try:
        with open(path, encoding='utf-8') as got:
            return json.load(got)
    except (OSError, ValueError):
        return fallback


def save_json(path, value):
    """Save one of the script's own small files. Gives True when it was written."""
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path + '.part', 'w', encoding='utf-8') as out:
            json.dump(value, out, ensure_ascii=False)
        os.replace(path + '.part', path)
        return True
    except OSError:
        return False


def own_dir(name, env=None):
    """Where a script keeps its own small files (what it saw last, its switches): never in Mother's folders."""
    env = os.environ if env is None else env
    base = env.get('SHAKUSKY_SKILLS_DIR') or os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'shakusky-skills')
    return os.path.join(base, name)
