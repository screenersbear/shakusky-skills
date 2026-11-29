"""DaVinci Resolve: the current project's timelines, cuts, markers and grades, handed to Mother's inbox.

Run it from Resolve: Workspace > Scripts > Utility > resolve-brain. It reads only (the project, footage, renders and
grades are never changed) and sends a timeline again only when it changed since the last run.

What it sends, per timeline: its name, frame rate, how many shots and how long they run on average; each shot's
clip name and length; each marker's frame, colour and note; each shot's grade (how many nodes, and the LUT's
file name if there is one). Never footage, a still, a transcript or a path.

    python3 resolve_brain.py kinds
    python3 resolve_brain.py switch <kind> on|off
"""
import hashlib
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(globals().get('__file__') or '.'))  # Resolve's menu may not set __file__
SUPPORT = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'shakusky-skills')
for folder in (os.path.join(HERE, '..', 'shared'), HERE, SUPPORT):  # the repo, or where install.sh put brain_inbox.py
    sys.path.insert(0, folder)
import brain_inbox as inbox  # noqa: E402

APP_ID = 'resolve'
NAME = 'DaVinci Resolve'
BLURB = 'Notes your timelines, cuts, markers and grades in Resolve, each time you run the script.'
KINDS = [
    {'id': 'timelines', 'name': 'Timelines', 'says': 'Each timeline’s name, frame rate, number of shots and average shot length.'},
    {'id': 'cuts', 'name': 'Cuts', 'says': 'Each shot’s clip name and how many frames you kept.'},
    {'id': 'markers', 'name': 'Markers', 'says': 'Each marker’s frame, colour, name and your short note.'},
    {'id': 'grades', 'name': 'Grades', 'says': 'How many colour nodes each shot has, and the LUT’s file name if any.'},
]
MOST_SHOTS = 300  # shots sent per timeline, to keep a file small


def call(thing, method, *args, default=None):
    """Ask Resolve for one thing; an older Resolve without that call gives the default."""
    try:
        got = getattr(thing, method)(*args)
        return default if got is None else got
    except Exception:  # Resolve's bridge raises its own kinds
        return default


def fps_of(timeline, project):
    value = call(timeline, 'GetSetting', 'timelineFrameRate') or call(project, 'GetSetting', 'timelineFrameRate') or 24
    try:
        return round(float(str(value).split()[0]), 3)
    except ValueError:
        return 24.0


def grade_of(item):
    """{nodes, lut} of one shot's grade."""
    graph = call(item, 'GetNodeGraph')
    source = graph if graph is not None else item
    nodes = int(call(source, 'GetNumNodes', default=0) or 0)
    lut = ''
    for index in range(1, nodes + 1):
        lut = call(source, 'GetLUT', index, default='') or ''
        if lut:
            break
    return {'nodes': nodes, 'lut': inbox.short(os.path.basename(str(lut).replace('\\', '/')))}


def timeline_record(timeline, project):
    """Everything it reads from one timeline, as plain values."""
    shots = []
    for track in range(1, int(call(timeline, 'GetTrackCount', 'video', default=0)) + 1):
        for item in call(timeline, 'GetItemListInTrack', 'video', track, default=[]) or []:
            shots.append({'clip': inbox.short(call(item, 'GetName', default='')), 'track': track,
                          'start': int(call(item, 'GetStart', default=0) or 0), 'frames': int(call(item, 'GetDuration', default=0) or 0),
                          'grade': grade_of(item)})
    shots.sort(key=lambda one: (one['start'], one['track']))
    markers = []
    for frame, info in sorted((call(timeline, 'GetMarkers', default={}) or {}).items(), key=lambda pair: float(pair[0])):
        info = info or {}
        markers.append({'frame': int(float(frame)), 'color': inbox.short(info.get('color', '')),
                        'name': inbox.short(info.get('name', '')), 'note': inbox.short(info.get('note', ''))})
    return {'name': inbox.short(call(timeline, 'GetName', default='Timeline')), 'fps': fps_of(timeline, project), 'shots': shots, 'markers': markers}


def fingerprint(record):
    return hashlib.sha1(json.dumps(record, sort_keys=True).encode('utf-8')).hexdigest()


def lines_for(record, at):
    """The action lines and lessons for one timeline."""
    name, fps, shots = record['name'], record['fps'] or 24, record['shots']
    seconds = sum(one['frames'] for one in shots) / fps
    average = round(seconds / len(shots), 1) if shots else 0
    actions = [inbox.action(APP_ID, 'timelines', 'open', name, at, {'fps': fps, 'shots': len(shots), 'seconds': round(seconds), 'average_shot': average})]
    for one in shots[:MOST_SHOTS]:
        actions.append(inbox.action(APP_ID, 'cuts', 'keep', one['clip'], at, {'timeline': name, 'frames': one['frames'], 'track': one['track']}))
        if one['grade']['nodes']:
            context = {'timeline': name, 'nodes': one['grade']['nodes']}
            if one['grade']['lut']:
                context['lut'] = one['grade']['lut']
            actions.append(inbox.action(APP_ID, 'grades', 'change', one['clip'], at, context))
    for marker in record['markers']:
        actions.append(inbox.action(APP_ID, 'markers', 'add', marker['name'] or marker['color'] or 'marker', at,
                                    {'timeline': name, 'frame': marker['frame'], 'color': marker['color'], 'note': marker['note']}))
    notes = []
    if shots:
        notes.append(inbox.lesson('timeline:%s:pace' % name, '%s: %d shots, about %s s each, %d s in all, at %s fps.' % (name, len(shots), average, round(seconds), fps), 'timelines', at, name))
    graded = [one['grade'] for one in shots if one['grade']['nodes']]
    if graded:
        luts = sorted({one['lut'] for one in graded if one['lut']})
        lut_words = ' LUTs: %s.' % ', '.join(luts[:3]) if luts else ' No LUTs.'
        notes.append(inbox.lesson('timeline:%s:grades' % name, '%s: %d of %d shots graded, %.1f nodes on average.%s' % (
            name, len(graded), len(shots), sum(one['nodes'] for one in graded) / len(graded), lut_words), 'grades', at, name))
    if record['markers']:
        colors = {}
        for marker in record['markers']:
            colors[marker['color'] or 'no colour'] = colors.get(marker['color'] or 'no colour', 0) + 1
        notes.append(inbox.lesson('timeline:%s:markers' % name, '%s: markers %s.' % (name, ', '.join('%d %s' % (n, c.lower()) for c, n in sorted(colors.items()))), 'markers', at, name))
    return [line for line in actions if line], notes


def get_resolve(namespace):
    """The running Resolve: the one Resolve hands a menu script, or through its scripting module."""
    if namespace.get('resolve') is not None:
        return namespace['resolve']
    if namespace.get('app') is not None:
        return call(namespace['app'], 'GetResolve')
    try:
        import DaVinciResolveScript as dvr  # noqa: E402 (only when run outside Resolve)
        return dvr.scriptapp('Resolve')
    except Exception:
        return None


def run(resolve, env=None, clock=None):
    """One run over the current project. Gives the inbox file, or None (nothing new, no project, or no Mother)."""
    project = call(call(resolve, 'GetProjectManager'), 'GetCurrentProject')
    if project is None:
        return None
    own = inbox.own_dir('resolve', env)
    seen = inbox.load_json(os.path.join(own, 'seen.json'), {})
    switches = inbox.load_json(os.path.join(own, 'switches.json'), {})
    at = inbox.now_iso(clock)
    project_name = inbox.short(call(project, 'GetName', default='Project'))
    actions, notes = [], []
    for index in range(1, int(call(project, 'GetTimelineCount', default=0)) + 1):
        timeline = call(project, 'GetTimelineByIndex', index)
        if timeline is None:
            continue
        record = timeline_record(timeline, project)
        key = '%s / %s' % (project_name, record['name'])
        print_ = fingerprint(record)
        if seen.get(key) == print_:
            continue
        seen[key] = print_
        more, lessons = lines_for(record, at)
        actions += more
        notes += lessons
    inbox.save_json(os.path.join(own, 'seen.json'), seen)
    return inbox.hand_over(inbox.app_json(APP_ID, NAME, BLURB, KINDS, switches), notes, actions, inbox.connected_dir(env), clock)


def run_switch(kind, on, env=None):
    if kind not in [one['id'] for one in KINDS]:
        return 'No kind called %s. Kinds: %s.' % (kind, ', '.join(one['id'] for one in KINDS))
    path = os.path.join(inbox.own_dir('resolve', env), 'switches.json')
    switches = inbox.load_json(path, {})
    switches[kind] = on
    inbox.save_json(path, switches)
    return '%s is %s.' % (kind, 'on' if on else 'off')


def kinds_text(env=None):
    switches = inbox.load_json(os.path.join(inbox.own_dir('resolve', env), 'switches.json'), {})
    return '\n'.join('%s  %s: %s' % ('on ' if switches.get(k['id'], True) else 'off', k['name'], k['says']) for k in KINDS)


def main(argv, namespace, env=None):
    if argv == ['kinds']:
        print(kinds_text(env))
        return 0
    if len(argv) == 3 and argv[0] == 'switch' and argv[2] in ('on', 'off'):
        print(run_switch(argv[1], argv[2] == 'on', env))
        return 0
    resolve = get_resolve(namespace)
    if resolve is None:
        print('Run this from Resolve: Workspace > Scripts > Utility > resolve-brain.')
        return 2
    path = run(resolve, env)
    print('Notes for Mother: %s' % ('handed over.' if path else 'nothing new.'))
    return 0


if __name__ == '__main__' or globals().get('resolve') is not None or globals().get('app') is not None:
    main(sys.argv[1:] if __name__ == '__main__' else [], globals())
