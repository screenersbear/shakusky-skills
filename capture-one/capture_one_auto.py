"""Notes for Mother, on its own: the helper launchd runs every minute (install.sh puts it in place).

auto-tick.sh stops at once, with no Python, unless Capture One is open or a session was open at the last tick. Then
this decides what one tick does:

    off     his switch is off (Mother's Settings > Learning, or `capture_one_brain.py auto off`): nothing
    idle    Capture One is not open and no session was open: nothing
    end     Capture One closed since the last tick: the session is closed (what was read last is already sent), and
            Cull Assist's report card grades her marks against his stars, in the background
    locked  the last pass is still running: skip
    busy    Capture One is working hard (exporting, processing): skip, so he never waits on it
    wait    the last pass was less than the interval ago: skip
    pass    run the same read-only pass as the Scripts menu item (Notes for Mother.scpt)

The switch lives in Mother's connected folder (capture-one/auto.json: { "on": true, "minutes": 5 }), so Mother's
Settings and this script share it. What the helper did last goes beside it (capture-one/helper.json), for Mother's
Settings > Learning. Reads only: nothing in Capture One is ever changed, and nothing here pops up.

    python3 capture_one_auto.py tick
    python3 capture_one_auto.py status
"""
import json
import os
import subprocess
import sys
from datetime import datetime, timezone

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'shared'))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))  # installed: brain_inbox.py sits beside this file
import brain_inbox as inbox  # noqa: E402

PROCESS = 'Capture One'
MINUTES = 5            # the interval to start with
MOST_MINUTES = 60
BUSY_CPU = 150.0       # Capture One above this much CPU (percent of one core) is exporting or processing
PASS_SECONDS = 180     # a pass that runs longer than this is stopped; the next tick tries again
MARKER = 'session-open'  # auto-tick.sh looks for this file to know a session was open


def settings_path(env=None):
    return os.path.join(inbox.connected_dir(env), 'capture-one', 'auto.json')


def status_path(env=None):
    return os.path.join(inbox.connected_dir(env), 'capture-one', 'helper.json')


def clean_minutes(value):
    """The interval as a whole number of minutes, 1 to MOST_MINUTES; anything else is the usual 5."""
    try:
        got = int(value)
    except (TypeError, ValueError):
        return MINUTES
    return got if 1 <= got <= MOST_MINUTES else MINUTES


def read_settings(env=None):
    """His switch: { on, minutes }. On, every 5 minutes, until he says otherwise."""
    got = inbox.load_json(settings_path(env), {})
    got = got if isinstance(got, dict) else {}
    return {'on': got.get('on', True) is not False, 'minutes': clean_minutes(got.get('minutes', MINUTES))}


def write_settings(on=None, minutes=None, env=None):
    """Change the switch, the interval or both. Gives the settings now."""
    now = read_settings(env)
    if on is not None:
        now['on'] = bool(on)
    if minutes is not None:
        now['minutes'] = clean_minutes(minutes)
    inbox.save_json(settings_path(env), now)
    return now


def seconds_since(iso, now):
    """Seconds from an ISO time to now (a datetime), or None when there is no time."""
    try:
        then = datetime.strptime(iso, '%Y-%m-%dT%H:%M:%SZ').replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None
    return (now - then).total_seconds()


def decide(state, settings, now, running, cpu, locked):
    """What this tick does (see the top of this file). state: what the helper kept; now: a datetime."""
    if not settings['on']:
        return 'end' if state.get('open') and not running else 'off'
    if not running:
        return 'end' if state.get('open') else 'idle'
    if locked:
        return 'locked'
    if cpu is not None and cpu >= BUSY_CPU:
        return 'busy'
    since = seconds_since(state.get('last_pass'), now)
    if since is not None and 0 <= since < settings['minutes'] * 60 - 5:
        return 'wait'
    return 'pass'


def probe():
    """Whether Capture One is open, and how hard it is working: (running, cpu or None)."""
    try:
        pids = subprocess.run(['/usr/bin/pgrep', '-x', PROCESS], capture_output=True, text=True, timeout=10).stdout.split()
    except (OSError, subprocess.SubprocessError):
        return False, None
    if not pids:
        return False, None
    try:
        got = subprocess.run(['/bin/ps', '-o', '%cpu=', '-p', pids[0]], capture_output=True, text=True, timeout=10).stdout
        return True, float(got.strip().replace(',', '.'))
    except (OSError, subprocess.SubprocessError, ValueError):
        return True, None


def menu_script():
    return os.path.join(os.path.expanduser('~'), 'Library', 'Scripts', 'Capture One Scripts', 'Notes for Mother.scpt')


def run_pass(script=None):
    """The Scripts menu item's own pass, run in the background. Gives True when it finished."""
    try:
        done = subprocess.run(['/usr/bin/osascript', script or menu_script()], capture_output=True, timeout=PASS_SECONDS)
        return done.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def report_card_command():
    """Cull Assist's report card, with Cull Assist's own Python, or None when Cull Assist is not installed."""
    home = os.path.join(os.path.expanduser('~'), 'Library', 'Application Support', 'Cull Assist')
    python, script = os.path.join(home, 'venv', 'bin', 'python'), os.path.join(home, 'app', 'report_card.py')
    if os.path.isfile(python) and os.path.isfile(script):
        return ['/usr/bin/nice', '-n', '15', python, script]
    return None


def start_report_card(command=None):
    """When a session closes: grade Cull Assist's marks against his stars, in the background, without waiting.
    Gives True when it started. It reads only and never pops up."""
    command = command or report_card_command()
    if not command:
        return False
    try:
        subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def lock_held(path, alive=None):
    """Whether another pass holds the lock: its file names a process that is still running."""
    try:
        with open(path, encoding='utf-8') as got:
            pid = int(got.read().strip())
    except (OSError, ValueError):
        return False
    alive = alive or (lambda one: _alive(one))
    return alive(pid)


def _alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def tick(env=None, clock=None, look=probe, passer=run_pass, alive=None, grader=None):
    """One tick. Gives what it did (see decide)."""
    own = inbox.own_dir('capture-one', env)
    state_file = os.path.join(own, 'auto-state.json')
    state = inbox.load_json(state_file, {})
    state = state if isinstance(state, dict) else {}
    settings = read_settings(env)
    now = clock() if clock else datetime.now(timezone.utc)
    at = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    running, cpu = look()
    lock = os.path.join(own, 'pass.lock')
    did = decide(state, settings, now, running, cpu, lock_held(lock, alive))
    grader = grader or start_report_card
    if did == 'end':
        state.update({'open': False, 'closed': at})
        _drop(os.path.join(own, MARKER))
        grader()
    elif did == 'pass':
        os.makedirs(own, exist_ok=True)
        with open(lock, 'w', encoding='utf-8') as out:
            out.write(str(os.getpid()))
        try:
            finished = passer()
        finally:
            _drop(lock)
        state.update({'open': True, 'last_pass': at, 'passes': int(state.get('passes', 0)) + 1, 'last_ok': finished})
        with open(os.path.join(own, MARKER), 'w', encoding='utf-8') as out:
            out.write(at)
    if did in ('end', 'pass', 'busy'):
        inbox.save_json(state_file, state)
        report(state, settings, did, at, env)
    return did


def _drop(path):
    try:
        os.remove(path)
    except OSError:
        pass


def report(state, settings, did, at, env=None):
    """What the helper did last, for Mother's Settings > Learning (no names, no paths)."""
    last_note = inbox.load_json(os.path.join(inbox.own_dir('capture-one', env), 'last-note.json'), {}).get('at', '')
    inbox.save_json(status_path(env), {
        'v': 1, 'checked': at, 'did': did, 'on': settings['on'], 'minutes': settings['minutes'],
        'last_pass': state.get('last_pass', ''), 'last_note': last_note, 'open': bool(state.get('open')),
    })


def status_text(env=None):
    """The switch and what the helper did last, in plain words."""
    settings = read_settings(env)
    got = inbox.load_json(status_path(env), {})
    head = 'Automatic, every %d minute%s.' % (settings['minutes'], '' if settings['minutes'] == 1 else 's') if settings['on'] else 'Off: runs only from the Scripts menu.'
    last = got.get('last_note') or 'none yet'
    return '%s Last pass: %s. Last note: %s.' % (head, got.get('last_pass') or 'none yet', last)


def main(argv, env=None):
    if argv == ['tick']:
        tick(env)
        return 0
    if argv == ['status']:
        print(status_text(env))
        return 0
    print('Use: tick | status')
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
