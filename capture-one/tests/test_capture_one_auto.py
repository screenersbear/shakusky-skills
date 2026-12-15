"""capture_one_auto.py: Notes for Mother on its own. What each tick does, the switch, and what it reports.

    python3 -m unittest discover -s capture-one/tests
"""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import capture_one_auto as auto  # noqa: E402
import capture_one_brain as c1  # noqa: E402

NOW = datetime(2026, 11, 30, 12, 0, 0, tzinfo=timezone.utc)
ON = {'on': True, 'minutes': 5}


def at(minutes_ago):
    return (NOW - timedelta(minutes=minutes_ago)).strftime('%Y-%m-%dT%H:%M:%SZ')


class Decide(unittest.TestCase):
    def test_closed_does_nothing_and_closes_a_session_once(self):
        self.assertEqual(auto.decide({}, ON, NOW, False, None, False), 'idle')
        self.assertEqual(auto.decide({'open': True}, ON, NOW, False, None, False), 'end')
        self.assertEqual(auto.decide({'open': False}, ON, NOW, False, None, False), 'idle')

    def test_off_reads_nothing_but_still_closes_a_session(self):
        off = {'on': False, 'minutes': 5}
        self.assertEqual(auto.decide({}, off, NOW, True, 1.0, False), 'off')
        self.assertEqual(auto.decide({'open': True}, off, NOW, False, None, False), 'end')
        self.assertEqual(auto.decide({'open': True}, off, NOW, True, None, False), 'off')

    def test_open_runs_once_an_interval(self):
        self.assertEqual(auto.decide({}, ON, NOW, True, 3.0, False), 'pass')
        self.assertEqual(auto.decide({'last_pass': at(2)}, ON, NOW, True, 3.0, False), 'wait')
        self.assertEqual(auto.decide({'last_pass': at(5)}, ON, NOW, True, 3.0, False), 'pass')
        self.assertEqual(auto.decide({'last_pass': at(4.95)}, ON, NOW, True, 3.0, False), 'pass')  # launchd's minute drifts
        self.assertEqual(auto.decide({'last_pass': at(-3)}, ON, NOW, True, 3.0, False), 'pass')  # clock went back
        self.assertEqual(auto.decide({'last_pass': 'broken'}, ON, NOW, True, None, False), 'pass')
        self.assertEqual(auto.decide({'last_pass': at(1)}, {'on': True, 'minutes': 1}, NOW, True, 3.0, False), 'pass')

    def test_never_while_busy_or_still_running(self):
        self.assertEqual(auto.decide({}, ON, NOW, True, 3.0, True), 'locked')
        self.assertEqual(auto.decide({}, ON, NOW, True, auto.BUSY_CPU, False), 'busy')
        self.assertEqual(auto.decide({}, ON, NOW, True, auto.BUSY_CPU - 1, False), 'pass')


class Switch(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = {'BRAIN_CONNECTED_DIR': os.path.join(self.dir, 'connected'), 'SHAKUSKY_SKILLS_DIR': os.path.join(self.dir, 'skills')}

    def test_on_every_five_minutes_to_start(self):
        self.assertEqual(auto.read_settings(self.env), {'on': True, 'minutes': 5})

    def test_mothers_file_and_the_command_line_share_it(self):
        os.makedirs(os.path.dirname(auto.settings_path(self.env)))
        with open(auto.settings_path(self.env), 'w') as out:
            json.dump({'on': False, 'minutes': 12}, out)
        self.assertEqual(auto.read_settings(self.env), {'on': False, 'minutes': 12})
        self.assertEqual(c1.main(['auto', 'on', '3'], self.env), 0)
        self.assertEqual(auto.read_settings(self.env), {'on': True, 'minutes': 3})
        self.assertEqual(c1.main(['auto', 'off'], self.env), 0)
        self.assertEqual(auto.read_settings(self.env), {'on': False, 'minutes': 3})
        self.assertEqual(c1.main(['auto', 'maybe'], self.env), 2)

    def test_bad_values_fall_back(self):
        for bad in (0, 61, 'x', None, 2.5):
            self.assertEqual(auto.clean_minutes(bad), 5 if bad != 2.5 else 2)
        with open(os.path.join(self.dir, 'bad.json'), 'w') as out:
            out.write('[1]')
        os.makedirs(os.path.dirname(auto.settings_path(self.env)))
        with open(auto.settings_path(self.env), 'w') as out:
            out.write('[1, 2]')
        self.assertEqual(auto.read_settings(self.env), {'on': True, 'minutes': 5})
        self.assertEqual(auto.write_settings(env=self.env), {'on': True, 'minutes': 5})


class Tick(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self.env = {'BRAIN_CONNECTED_DIR': os.path.join(self.dir, 'connected'), 'SHAKUSKY_SKILLS_DIR': os.path.join(self.dir, 'skills')}
        self.own = os.path.join(self.dir, 'skills', 'capture-one')
        self.passes = 0
        self.graded = 0

    def grader(self):
        self.graded += 1
        return True

    def passer(self):
        self.passes += 1
        self.assertTrue(os.path.exists(os.path.join(self.own, 'pass.lock')))  # held while it runs
        return True

    def tick(self, running, cpu=5.0, when=NOW):
        return auto.tick(self.env, lambda: when, lambda: (running, cpu), self.passer, alive=lambda pid: True, grader=self.grader)

    def status(self):
        with open(auto.status_path(self.env)) as got:
            return json.load(got)

    def test_closed_writes_nothing_at_all(self):
        self.assertEqual(self.tick(False), 'idle')
        self.assertEqual(self.passes, 0)
        self.assertFalse(os.path.exists(self.own))
        self.assertFalse(os.path.exists(os.path.join(self.dir, 'connected')))

    def test_a_session_passes_waits_and_closes(self):
        self.assertEqual(self.tick(True), 'pass')
        self.assertTrue(os.path.exists(os.path.join(self.own, auto.MARKER)))
        self.assertFalse(os.path.exists(os.path.join(self.own, 'pass.lock')))
        self.assertEqual(self.status(), {'v': 1, 'checked': at(0), 'did': 'pass', 'on': True, 'minutes': 5, 'last_pass': at(0), 'last_note': '', 'open': True})
        self.assertEqual(self.tick(True, when=NOW + timedelta(minutes=1)), 'wait')
        self.assertEqual(self.tick(True, cpu=400.0, when=NOW + timedelta(minutes=6)), 'busy')
        self.assertEqual(self.status()['did'], 'busy')
        self.assertEqual(self.tick(True, when=NOW + timedelta(minutes=6)), 'pass')
        self.assertEqual(self.passes, 2)
        self.assertEqual(self.graded, 0)
        self.assertEqual(self.tick(False, when=NOW + timedelta(minutes=7)), 'end')
        self.assertEqual(self.graded, 1)  # the report card grades the session once it closes
        self.assertFalse(os.path.exists(os.path.join(self.own, auto.MARKER)))
        self.assertEqual(self.status()['open'], False)
        self.assertEqual(self.tick(False, when=NOW + timedelta(minutes=8)), 'idle')
        self.assertEqual(self.graded, 1)

    def test_the_last_note_is_reported(self):
        os.makedirs(self.own)
        with open(os.path.join(self.own, 'last-note.json'), 'w') as out:
            json.dump({'at': at(1)}, out)
        self.tick(True)
        self.assertEqual(self.status()['last_note'], at(1))
        self.assertIn('Last note: %s' % at(1), auto.status_text(self.env))

    def test_a_pass_still_running_is_left_alone(self):
        os.makedirs(self.own)
        with open(os.path.join(self.own, 'pass.lock'), 'w') as out:
            out.write('12345')
        self.assertEqual(self.tick(True), 'locked')
        self.assertEqual(self.passes, 0)
        self.assertTrue(auto.lock_held(os.path.join(self.own, 'pass.lock'), lambda pid: pid == 12345))
        self.assertFalse(auto.lock_held(os.path.join(self.own, 'pass.lock'), lambda pid: False))
        self.assertFalse(auto.lock_held(os.path.join(self.own, 'none.lock')))
        self.assertTrue(auto._alive(os.getpid()))

    def test_a_failed_pass_still_releases_the_lock(self):
        def boom():
            raise RuntimeError('osascript fell over')
        with self.assertRaises(RuntimeError):
            auto.tick(self.env, lambda: NOW, lambda: (True, 1.0), boom, alive=lambda pid: True)
        self.assertFalse(os.path.exists(os.path.join(self.own, 'pass.lock')))

    def test_status_words(self):
        self.assertEqual(auto.status_text(self.env), 'Automatic, every 5 minutes. Last pass: none yet. Last note: none yet.')
        auto.write_settings(on=True, minutes=1, env=self.env)
        self.assertTrue(auto.status_text(self.env).startswith('Automatic, every 1 minute.'))
        auto.write_settings(on=False, env=self.env)
        self.assertTrue(auto.status_text(self.env).startswith('Off: runs only from the Scripts menu.'))
        self.assertEqual(auto.main(['status'], self.env), 0)
        self.assertEqual(auto.main(['nope'], self.env), 2)

    def test_probe_and_pass_on_this_mac_never_open_capture_one(self):
        running, cpu = auto.probe()
        self.assertIsInstance(running, bool)
        self.assertFalse(auto.run_pass(os.path.join(self.dir, 'missing.scpt')))


class LastNote(unittest.TestCase):
    def test_a_sent_note_is_stamped(self):
        work = tempfile.mkdtemp()
        env = {'BRAIN_CONNECTED_DIR': os.path.join(work, 'connected'), 'SHAKUSKY_SKILLS_DIR': os.path.join(work, 'skills')}
        tsv = os.path.join(work, 'c.tsv')
        blank = [''] * len(c1.FIELDS)
        with open(tsv, 'w') as out:
            out.write('\t'.join(['1', 'a.jpg', '0', '0', 'false', ''] + blank))
        c1.run_read(tsv, 'Cat / All', env)  # first sight: notes nothing
        stamp = os.path.join(work, 'skills', 'capture-one', 'last-note.json')
        self.assertFalse(os.path.exists(stamp))
        with open(tsv, 'w') as out:
            out.write('\t'.join(['1', 'a.jpg', '4', '0', 'false', ''] + blank))
        self.assertTrue(c1.run_read(tsv, 'Cat / All', env))
        with open(stamp) as got:
            self.assertRegex(json.load(got)['at'], r'^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$')


class ReportCard(unittest.TestCase):
    def test_not_started_without_cull_assist(self):
        self.assertFalse(auto.start_report_card([os.path.join(tempfile.mkdtemp(), 'no-such-python')]))

    def test_started_in_the_background_without_waiting(self):
        out = os.path.join(tempfile.mkdtemp(), 'ran')
        self.assertTrue(auto.start_report_card(['/bin/sh', '-c', 'echo yes > "%s"' % out]))
        for _ in range(50):
            if os.path.exists(out):
                break
            time.sleep(0.05)
        self.assertTrue(os.path.exists(out))


if __name__ == '__main__':
    unittest.main()
