"""capture_one_brain.py: the three checks every plugin passes (docs/lesson-format.md), and the parts in between.

    python3 -m unittest discover -s capture-one/tests
"""
import glob
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import capture_one_brain as c1  # noqa: E402

CLOCK = lambda: datetime(2026, 11, 29, 10, 0, 0, tzinfo=timezone.utc)  # noqa: E731
LATER = lambda: datetime(2026, 11, 29, 11, 0, 0, tzinfo=timezone.utc)  # noqa: E731
BLANK = [''] * len(c1.FIELDS)


def row(vid, name, rating=0, color=0, pick=False, styles='', cells=None):
    return '\t'.join([vid, name, str(rating), str(color), 'true' if pick else 'false', styles] + (cells or BLANK))


def edit(exposure='0,5', contrast='12', temperature='5600'):
    cells = list(BLANK)
    cells[0], cells[1], cells[8], cells[15], cells[16] = exposure, contrast, temperature, 'Auto', '/Library/ICC/Sony A7IV Generic.icm'
    return cells


class Folders(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {'BRAIN_CONNECTED_DIR': os.path.join(self.tmp.name, 'connected'), 'SHAKUSKY_SKILLS_DIR': os.path.join(self.tmp.name, 'own')}
        os.makedirs(self.env['BRAIN_CONNECTED_DIR'])

    def tearDown(self):
        self.tmp.cleanup()

    def run_with(self, rows, clock=CLOCK, collection='Wedding / All Images'):
        tsv = os.path.join(self.tmp.name, 'in.tsv')
        with open(tsv, 'w', encoding='utf-8') as out:
            out.write('\n'.join(rows))
        return c1.run_read(tsv, collection, self.env, clock)

    def handed(self, path):
        with open(path, encoding='utf-8') as got:
            return json.load(got)


class TestParse(unittest.TestCase):
    def test_reads_every_column_and_commas_as_decimal_points(self):
        got = c1.parse(row('v1', 'A_001.CR3', 4, 2, True, 'Warm, Film', edit()))
        one = got['v1']
        self.assertEqual((one['name'], one['rating'], one['color'], one['pick'], one['styles']), ('A_001.CR3', 4, 2, True, 'Warm, Film'))
        self.assertEqual(one['settings']['Exposure'], 0.5)
        self.assertEqual(one['settings']['WhiteBalanceTemperature'], 5600)
        self.assertEqual(one['settings']['ICCProfile'], 'Sony A7IV Generic.icm')  # the file name only, never a path
        self.assertNotIn('Brightness', one['settings'])

    def test_frames_not_selected_have_no_settings_and_bad_lines_are_skipped(self):
        got = c1.parse('\n'.join([row('v1', 'A.CR3'), 'too\tshort', '\t\t\t\t\t', '\t'.join(['v2', 'B.CR3', 'x', '', 'no', ''] + BLANK)]))
        self.assertEqual(sorted(got), ['v1', 'v2'])
        self.assertIsNone(got['v1']['settings'])
        self.assertEqual((got['v2']['rating'], got['v2']['color'], got['v2']['pick']), (0, 0, False))


class TestRuns(Folders):
    def test_first_run_only_takes_note_then_sends_what_changed(self):
        self.assertIsNone(self.run_with([row('v1', 'A.CR3', 3), row('v2', 'B.CR3')]))
        self.assertEqual(glob.glob(os.path.join(self.env['BRAIN_CONNECTED_DIR'], 'inbox', '*')), [])
        path = self.run_with([row('v1', 'A.CR3', 5, 1), row('v2', 'B.CR3', 0, 0, True, 'Warm', edit()), row('v3', 'C.CR3', 2)], LATER)
        self.assertTrue(path.endswith('capture-one-20261129T110000Z.brain.json'))
        got = self.handed(path)
        self.assertEqual(got['v'], 1)
        self.assertEqual(got['app']['id'], 'capture-one')
        self.assertTrue(all(kind['on'] for kind in got['app']['kinds']))
        said = [(a['kind'], a['action'], a['item'], a.get('context')) for a in got['actions']]
        self.assertIn(('ratings', 'rate', 'A.CR3', {'stars': 5}), said)
        self.assertIn(('colors', 'change', 'A.CR3', {'color': 1}), said)
        self.assertIn(('picks', 'pick', 'B.CR3', None), said)
        self.assertIn(('ratings', 'rate', 'C.CR3', {'stars': 2}), said)  # a frame new to a collection it knows
        edits = [a for a in got['actions'] if a['kind'] == 'edits']
        self.assertEqual(edits[0]['context'], {'Exposure': 0.5, 'Contrast': 12, 'WhiteBalanceTemperature': 5600, 'FilmCurve': 'Auto', 'ICCProfile': 'Sony A7IV Generic.icm', 'styles': 'Warm'})
        self.assertEqual(got['notes'][0]['text'], 'Rated 2 frames in Capture One on 2026-11-29: 1 final (5 stars), 1 behind the scenes (2 stars).')
        for line in got['actions']:
            self.assertEqual(set(line) - {'context'}, {'v', 'at', 'app', 'kind', 'action', 'item'})

    def test_names_are_kept_for_the_report_card(self):
        self.run_with([row('v1', 'A.CR3', 3, 1)])
        with open(os.path.join(self.env['SHAKUSKY_SKILLS_DIR'], 'capture-one', 'seen.json'), encoding='utf-8') as got:
            seen = json.load(got)
        self.assertEqual(seen['Wedding / All Images']['v1'], {'name': 'A.CR3', 'rating': 3, 'color': 1, 'pick': False, 'sent': None})

    def test_marks_cull_assist_set_are_not_sent_as_his(self):
        marks = os.path.join(self.tmp.name, 'cull')
        os.makedirs(marks)
        with open(os.path.join(marks, 'star_state.json'), 'w', encoding='utf-8') as out:
            json.dump({'/s/Capture/A.CR3': True, '/s/Capture/D.CR3': True}, out)
        with open(os.path.join(marks, 'tag_state.json'), 'w', encoding='utf-8') as out:
            json.dump({'/s/Capture/B.CR3': 7}, out)
        self.env['CULL_ASSIST_DIR'] = marks
        self.run_with([row('v1', 'A.CR3'), row('v2', 'B.CR3'), row('v3', 'C.CR3'), row('v4', 'D.CR3', 0, 0)])
        path = self.run_with([row('v1', 'A.CR3', 1), row('v2', 'B.CR3', 0, 7), row('v3', 'C.CR3', 1, 5), row('v4', 'D.CR3', 4, 0)], LATER)
        said = [(a['kind'], a['item'], a.get('context')) for a in self.handed(path)['actions']]
        self.assertEqual(said, [('ratings', 'C.CR3', {'stars': 1}), ('colors', 'C.CR3', {'color': 5}), ('ratings', 'D.CR3', {'stars': 4})])
        self.assertEqual(self.handed(path)['notes'][0]['text'], 'Rated 2 frames in Capture One on 2026-11-29: 1 wild card (4 stars), 1 proof from his cull (1 star).')
        self.assertEqual(c1.cull_marks({'CULL_ASSIST_DIR': os.path.join(self.tmp.name, 'none')}), {'stars': set(), 'tags': {}})
        self.assertEqual(c1.star_words(3, 2), '2 knocked down or the raw of a TIFF (3 stars)')

    def test_nothing_changed_sends_nothing_and_the_same_edit_is_sent_once(self):
        self.run_with([row('v1', 'A.CR3')])
        self.assertIsNotNone(self.run_with([row('v1', 'A.CR3', 0, 0, False, '', edit())], LATER))
        self.assertIsNone(self.run_with([row('v1', 'A.CR3', 0, 0, False, '', edit())], LATER))
        self.assertIsNone(self.run_with([row('v1', 'A.CR3')], LATER))  # not selected now: what it sent is kept
        self.assertIsNotNone(self.run_with([row('v1', 'A.CR3', 0, 0, False, '', edit(exposure='1'))], LATER))

    def test_check_2_a_kind_switched_off_writes_nothing_the_others_carry_on(self):
        self.assertEqual(c1.run_switch('ratings', False, self.env), 'ratings is off.')
        self.assertIn('off  Ratings', c1.kinds_text(self.env))
        self.run_with([row('v1', 'A.CR3')])
        got = self.handed(self.run_with([row('v1', 'A.CR3', 4, 3)], LATER))
        self.assertEqual([a['kind'] for a in got['actions']], ['colors'])
        self.assertEqual(got['notes'], [])
        self.assertFalse([k for k in got['app']['kinds'] if k['id'] == 'ratings'][0]['on'])
        self.assertIn('No kind called looks', c1.run_switch('looks', True, self.env))

    def test_check_3_with_mother_absent_it_carries_on(self):
        env = dict(self.env, BRAIN_CONNECTED_DIR='/dev/null/nowhere')
        tsv = os.path.join(self.tmp.name, 'in.tsv')
        with open(tsv, 'w', encoding='utf-8') as out:
            out.write(row('v1', 'A.CR3'))
        self.assertIsNone(c1.run_read(tsv, 'X', env, CLOCK))
        with open(tsv, 'w', encoding='utf-8') as out:
            out.write(row('v1', 'A.CR3', 5))
        self.assertIsNone(c1.run_read(tsv, 'X', env, LATER))  # could not write: no crash
        self.assertIsNone(c1.run_read(os.path.join(self.tmp.name, 'missing.tsv'), 'X', env, LATER))

    def test_main(self):
        self.assertEqual(c1.main(['switch', 'edits', 'off'], self.env), 0)
        self.assertEqual(c1.main(['kinds'], self.env), 0)
        self.assertEqual(c1.main(['nonsense'], self.env), 2)
        tsv = os.path.join(self.tmp.name, 'in.tsv')
        with open(tsv, 'w', encoding='utf-8') as out:
            out.write(row('v1', 'A.CR3'))
        self.assertEqual(c1.main(['read', tsv, 'X'], self.env), 0)


if __name__ == '__main__':
    unittest.main()
