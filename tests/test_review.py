import json
import subprocess
import sys
from pathlib import Path

from tests.support import HTTPFixture, note


class ReviewTests(HTTPFixture):
    def _completed_change(self):
        original, candidate = self.fixtures('compatible')
        session = self.open(original)
        first = self.beat(session, 1)
        self.change(session, candidate)
        second = self.beat(session, 2)
        self.beat(session, 3)
        self.beat(session, 4)
        return session, original, candidate, first, second

    def test_original_report(self):
        session, original, candidate, first, second = self._completed_change()
        report = self.finish(session)
        self.assertEqual(report['initial_edition_id'], original)
        self.assertEqual(report['final_edition_id'], candidate)
        self.assertEqual(report['session_id'], session)
        same = self.client.post('/close', session_id=session)
        self.assertEqual(same['report_id'], report['report_id'])
        self.assertEqual(self.client.get('/report', report_id=report['report_id']), report)
        attacks = [event['data'] for event in report['events'] if event['kind'] == 'attack']
        self.assertEqual([a['touch_id'] for a in attacks], [first['attacks'][0]['touch_id'], second['attacks'][0]['touch_id']])
        self.assertEqual([a['origin'] for a in attacks], [
            {'edition_id': original, 'note_id': 'P', 'attack_beat': 1},
            {'edition_id': candidate, 'note_id': 'Q', 'attack_beat': 2},
        ])
        beat_three = next(event['data'] for event in report['events'] if event['kind'] == 'frame' and event['beat'] == 3)
        self.assertEqual([(v['note_id'], v['bend_cents'], v['origin']['edition_id']) for v in beat_three['voices']], [
            ('P', 20, original), ('Q', -20, candidate),
        ])

    def test_actual_order(self):
        original = self.freeze(note('P', 1, 20, 20, 20))
        candidate = self.freeze(note('Q', 2, -20))
        session = self.open(original)
        first = self.beat(session, 1)
        self.change(session, candidate)
        second = self.beat(session, 2)
        touch = first['attacks'][0]['touch_id']
        late_stop = self.release(session, touch)
        third = self.beat(session, 3)
        report = self.finish(session)
        events = report['events']
        self.assertEqual([(e['beat'], e['kind']) for e in events], [
            (1, 'attack'), (1, 'frame'), (2, 'attack'), (2, 'frame'), (2, 'release'), (3, 'release'), (3, 'frame'),
        ])
        sequences = [event['sequence'] for event in events]
        self.assertEqual(sequences, sorted(set(sequences)))
        self.assertLess(second['frame']['sequence'], late_stop['sequence'])
        self.assertEqual(events[4]['data']['origin']['edition_id'], original)
        self.assertEqual(events[5]['data']['origin']['edition_id'], candidate)
        self.assertEqual(events[4]['data']['reason'], 'manual')
        self.assertEqual(events[5]['data']['reason'], 'natural')
        self.assertEqual(third['attacks'], [])
        self.assertEqual(events[-1]['data']['voices'], [])
        self.assertEqual(events[-1]['data']['channels'], {})

    def test_reopen_report(self):
        session, _, _, _, _ = self._completed_change()
        expected = self.finish(session)
        program = (
            'import json, sys\n'
            'from demo import local_server\n'
            'with local_server(sys.argv[1]) as client:\n'
            '    print(json.dumps(client.get("/report", report_id=int(sys.argv[2]))))\n'
        )
        with self.subTest(report_id=expected['report_id']):
            child = subprocess.run(
                [sys.executable, '-B', '-c', program, str(self.path), str(expected['report_id'])],
                cwd=Path(__file__).resolve().parent.parent,
                capture_output=True, text=True, timeout=30, check=True,
            )
            self.assertEqual(json.loads(child.stdout), expected)

    def test_unknown_report(self):
        self.assert_api_error(404, 'report_not_found', '/report', report_id=999)

    def test_open_voice(self):
        session = self.open(self.freeze(note('P', 1, 20, 20, 20)))
        self.beat(session, 1)
        sustain = self.beat(session, 2)
        self.assertEqual(sustain['attacks'], [])
        self.assertEqual(sustain['frame']['channels'], {'1': 20})
        failure = self.assert_api_error(409, 'voices_still_sounding', '/close', session_id=session)
        self.assertNotIn('report_id', failure)
        self.assert_api_error(404, 'report_not_found', '/report', report_id=1)
        self.beat(session, 3)
        fourth = self.beat(session, 4)
        self.assertEqual(fourth['frame']['channels'], {})
        self.assertEqual(self.finish(session)['report_id'], 1)

    def test_after_stop(self):
        session = self.open(self.freeze(note('P', 1, 30, 30)))
        touch = self.beat(session, 1)['attacks'][0]['touch_id']
        self.beat(session, 2)
        self.assert_api_error(409, 'voices_still_sounding', '/close', session_id=session)
        release = self.release(session, touch)
        report = self.finish(session)
        final_event = report['events'][-1]
        self.assertEqual((final_event['kind'], final_event['sequence']), ('release', release['sequence']))
        self.assertEqual(final_event['data']['touch_id'], touch)
        self.assertEqual(final_event['data']['reason'], 'manual')
        self.assert_api_error(409, 'session_closed', '/beat', session_id=session, beat=3)

    def test_unplayed_starts_prevent_close(self):
        session = self.open(self.freeze(note('Q', 2, -20)))
        self.beat(session, 1)
        self.assert_api_error(409, 'playback_unfinished', '/close', session_id=session)
        self.beat(session, 2)
        self.beat(session, 3)
        self.assertEqual(self.finish(session)['session_id'], session)
