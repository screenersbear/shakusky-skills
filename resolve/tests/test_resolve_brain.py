"""resolve_brain.py against a stand-in Resolve: the three plugin checks and the parts in between.

    python3 -m unittest discover -s resolve/tests
"""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, '..'))
import resolve_brain as rb  # noqa: E402

CLOCK = lambda: datetime(2026, 11, 29, 10, 0, 0, tzinfo=timezone.utc)  # noqa: E731


class Graph:
    def __init__(self, nodes, lut=''):
        self.nodes, self.lut = nodes, lut

    def GetNumNodes(self):
        return self.nodes

    def GetLUT(self, index):
        return self.lut if index == self.nodes else ''


class Item:
    def __init__(self, name, start, frames, nodes=0, lut='', graph=True):
        self.name, self.start, self.frames = name, start, frames
        self.graph = Graph(nodes, lut) if graph else None
        self.nodes, self.lut = nodes, lut

    def GetName(self):
        return self.name

    def GetStart(self):
        return self.start

    def GetDuration(self):
        return self.frames

    def GetNodeGraph(self):
        if self.graph is None:
            raise AttributeError('older Resolve')
        return self.graph

    def GetNumNodes(self):  # older Resolve: on the item itself
        return self.nodes

    def GetLUT(self, index):
        return self.lut


class Timeline:
    def __init__(self, name, tracks, markers=None, fps='24'):
        self.name, self.tracks, self.markers, self.fps = name, tracks, markers or {}, fps

    def GetName(self):
        return self.name

    def GetSetting(self, key):
        return self.fps

    def GetTrackCount(self, kind):
        return len(self.tracks) if kind == 'video' else 0

    def GetItemListInTrack(self, kind, index):
        return self.tracks[index - 1]

    def GetMarkers(self):
        return self.markers


class Project:
    def __init__(self, timelines):
        self.timelines = timelines

    def GetName(self):
        return 'Lookbook'

    def GetSetting(self, key):
        return '25'

    def GetTimelineCount(self):
        return len(self.timelines)

    def GetTimelineByIndex(self, index):
        return self.timelines[index - 1]


class Resolve:
    def __init__(self, project):
        self.project = project

    def GetProjectManager(self):
        return self

    def GetCurrentProject(self):
        return self.project


def cut():
    return Timeline('Cut 3', [[Item('A001.mov', 0, 48, 3, 'LUTs/Film/Kodak 2383.cube'), Item('A002.mov', 48, 24, 2)],
                              [Item('B-roll.mov', 10, 30, graph=False)]],
                    {'12': {'color': 'Red', 'name': 'Fix', 'note': 'too long'}, '60.0': {'color': 'Blue', 'name': '', 'note': ''}})


class TestResolve(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = {'BRAIN_CONNECTED_DIR': os.path.join(self.tmp.name, 'connected'), 'SHAKUSKY_SKILLS_DIR': os.path.join(self.tmp.name, 'own')}

    def tearDown(self):
        self.tmp.cleanup()

    def handed(self, path):
        with open(path, encoding='utf-8') as got:
            return json.load(got)

    def test_check_1_every_timeline_shot_marker_and_grade_lands(self):
        got = self.handed(rb.run(Resolve(Project([cut(), Timeline('Empty', [])])), self.env, CLOCK))
        self.assertEqual(got['app']['id'], 'resolve')
        said = [(a['kind'], a['action'], a['item']) for a in got['actions']]
        self.assertEqual(said[0], ('timelines', 'open', 'Cut 3'))
        self.assertEqual(got['actions'][0]['context'], {'fps': 24.0, 'shots': 3, 'seconds': 4, 'average_shot': 1.4})
        self.assertEqual([s[2] for s in said if s[0] == 'cuts'], ['A001.mov', 'B-roll.mov', 'A002.mov'])  # in timeline order
        grades = [a['context'] for a in got['actions'] if a['kind'] == 'grades']
        self.assertEqual(grades, [{'timeline': 'Cut 3', 'nodes': 3, 'lut': 'Kodak 2383.cube'}, {'timeline': 'Cut 3', 'nodes': 2}])
        markers = [(a['item'], a['context']) for a in got['actions'] if a['kind'] == 'markers']
        self.assertEqual(markers, [('Fix', {'timeline': 'Cut 3', 'frame': 12, 'color': 'Red', 'note': 'too long'}),
                                   ('Blue', {'timeline': 'Cut 3', 'frame': 60, 'color': 'Blue'})])
        texts = [n['text'] for n in got['notes']]
        self.assertEqual(texts, ['Cut 3: 3 shots, about 1.4 s each, 4 s in all, at 24.0 fps.',
                                 'Cut 3: 2 of 3 shots graded, 2.5 nodes on average. LUTs: Kodak 2383.cube.',
                                 'Cut 3: markers 1 blue, 1 red.'])
        self.assertIn(('timelines', 'open', 'Empty'), said)

    def test_a_timeline_is_sent_again_only_when_it_changed(self):
        project = Project([cut()])
        self.assertIsNotNone(rb.run(Resolve(project), self.env, CLOCK))
        self.assertIsNone(rb.run(Resolve(project), self.env, CLOCK))
        project.timelines[0].tracks[0].append(Item('A003.mov', 72, 12))
        got = self.handed(rb.run(Resolve(project), self.env, CLOCK))
        self.assertEqual(got['actions'][0]['context']['shots'], 4)
        self.assertEqual([n['text'] for n in got['notes']][1], 'Cut 3: 2 of 4 shots graded, 2.5 nodes on average. LUTs: Kodak 2383.cube.')

    def test_check_2_a_kind_switched_off_writes_nothing(self):
        self.assertEqual(rb.run_switch('grades', False, self.env), 'grades is off.')
        self.assertEqual(rb.run_switch('markers', False, self.env), 'markers is off.')
        self.assertIn('off  Grades', rb.kinds_text(self.env))
        got = self.handed(rb.run(Resolve(Project([cut()])), self.env, CLOCK))
        self.assertEqual(sorted({a['kind'] for a in got['actions']}), ['cuts', 'timelines'])
        self.assertEqual([n['topic'] for n in got['notes']], ['timelines'])
        self.assertIn('No kind called looks', rb.run_switch('looks', True, self.env))

    def test_check_3_no_mother_no_project_and_odd_values(self):
        env = dict(self.env, BRAIN_CONNECTED_DIR='/dev/null/nowhere')
        self.assertIsNone(rb.run(Resolve(Project([cut()])), env, CLOCK))
        self.assertIsNone(rb.run(Resolve(None), self.env, CLOCK))
        odd = Timeline('Odd', [[Item('X.mov', 0, 0)]], fps='')
        self.assertEqual(rb.fps_of(odd, Project([])), 25.0)
        self.assertEqual(rb.fps_of(Timeline('T', [], fps='23.976 DF'), None), 23.976)
        self.assertEqual(rb.fps_of(Timeline('T', [], fps='abc'), None), 24.0)
        self.assertEqual(rb.call(object(), 'Nope', default=7), 7)
        lines, notes = rb.lines_for({'name': 'Odd', 'fps': 0, 'shots': [], 'markers': []}, '2026-11-29T10:00:00Z')
        self.assertEqual(lines[0]['context']['shots'], 0)
        self.assertEqual(notes, [])

    def test_finding_resolve_and_main(self):
        r = Resolve(Project([cut()]))
        self.assertIs(rb.get_resolve({'resolve': r}), r)

        class Bmd:
            def GetResolve(self):
                return r
        self.assertIs(rb.get_resolve({'app': Bmd()}), r)
        self.assertIsNone(rb.get_resolve({}))  # no scripting module here
        self.assertEqual(rb.main(['kinds'], {}, self.env), 0)
        self.assertEqual(rb.main(['switch', 'cuts', 'on'], {}, self.env), 0)
        self.assertEqual(rb.main([], {}, self.env), 2)
        self.assertEqual(rb.main([], {'resolve': r}, self.env), 0)


if __name__ == '__main__':
    unittest.main()
