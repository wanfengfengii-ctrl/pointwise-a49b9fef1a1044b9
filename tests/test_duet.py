import json
import sqlite3
import subprocess
import sys
from pathlib import Path

from demo import sample
from tests.support import HTTPFixture, note


class DuetContractTests(HTTPFixture):
    def freeze_group(self, name):
        group = sample('duet.json')[name]
        left_id = self.client.post(
            '/freeze', title=group['left']['title'], notes=group['left']['notes'],
        )['edition_id']
        right_id = self.client.post(
            '/freeze', title=group['right']['title'], notes=group['right']['notes'],
        )['edition_id']
        anchors = group['anchor_beats']
        return left_id, right_id, anchors['left'], anchors['right']

    def open_group(self, name='offset', request_id=1):
        left_edition, right_edition, la, ra = self.freeze_group(name)
        opened = self.client.post(
            '/duet', request_id=request_id,
            left={'edition_id': left_edition, 'anchor_beat': la},
            right={'edition_id': right_edition, 'anchor_beat': ra},
        )
        return opened, (la, ra), (left_edition, right_edition)

    def duet_post_error(self, status, code, body):
        actual, payload = self.client.call('/duet', body=body)
        self.assertEqual(actual, status, payload)
        self.assertEqual(payload['error']['code'], code, payload)
        return payload

    def duet_get_raw(self, query):
        return self.client.call('/duet', query=query)

    def drive(self, duet_id):
        """Follow advanceable until finished; return anchor frame, final view, responses."""
        anchor = None
        responses = []
        while True:
            view = self.client.get('/duet', duet_id=duet_id)
            if view['finished']:
                return anchor, view, responses
            step = view['advanceable'][0]
            response = self.client.post(
                '/beat', session_id=step['session_id'], beat=step['beat'],
            )
            responses.append((step, response))
            current = self.client.get('/duet', duet_id=duet_id)
            if anchor is None and current['anchor'] is not None:
                anchor = current['anchor']

    def test_offset_worked_example(self):
        opened, (la, ra), (left_edition, right_edition) = self.open_group(
            'offset', request_id=101,
        )
        self.assertEqual(set(opened), {'duet_id', 'left_session_id', 'right_session_id'})
        duet_id = opened['duet_id']
        left = opened['left_session_id']
        right = opened['right_session_id']

        view = self.client.get('/duet', duet_id=duet_id)
        self.assertEqual(view['left_beat'], 0)
        self.assertEqual(view['right_beat'], 0)
        self.assertFalse(view['finished'])
        self.assertEqual(view['policy'], 'fixed')
        self.assertIsNone(view['anchor'])
        self.assertEqual(len(view['schedule']), 6)
        self.assertEqual(view['advanceable'], [{'session_id': right, 'beat': 1}])
        self.assertEqual(
            [(e['session_id'], e['beat']) for e in view['schedule']],
            [(right, 1), (right, 2), (left, 1), (left, 2), (left, 3), (right, 3)],
        )

        # The left seat requesting its beat 1 first is not released -> 409, no movement.
        self.assert_api_error(
            409, 'duet_step_not_authorized', '/beat', session_id=left, beat=1,
        )
        view = self.client.get('/duet', duet_id=duet_id)
        self.assertEqual((view['left_beat'], view['right_beat']), (0, 0))
        self.assertEqual(view['advanceable'], [{'session_id': right, 'beat': 1}])

        # An out-of-order beat on the released seat is the original next-beat error.
        self.assert_api_error(
            409, 'next_beat_required', '/beat', session_id=right, beat=2,
        )

        anchor, final, _responses = self.drive(duet_id)
        self.assertEqual((anchor['left_beat'], anchor['right_beat']), (la, ra))
        by_touch = {(v['session_id'], v['note_id']): v for v in anchor['voices']}
        p = by_touch[(left, 'P')]
        q = by_touch[(right, 'Q')]
        r = by_touch[(left, 'R')]
        self.assertEqual((p['edition_id'], p['channel'], p['bend_cents']),
                         (left_edition, 1, 0))
        self.assertEqual((q['edition_id'], q['channel'], q['bend_cents']),
                         (right_edition, 1, 0))
        self.assertEqual((r['edition_id'], r['channel'], r['bend_cents']),
                         (left_edition, 2, 20))
        self.assertEqual(anchor['channels'], {'1': 0, '2': 20})
        for voice in anchor['voices']:
            self.assertEqual(set(voice), {
                'session_id', 'touch_id', 'edition_id', 'note_id', 'channel', 'bend_cents',
            })

        self.assertTrue(final['finished'])
        self.assertEqual(final['advanceable'], [])
        self.assertEqual((final['left_beat'], final['right_beat']), (3, 3))
        self.assertEqual(final['anchor'], anchor)
        # Querying never advances.
        again = self.client.get('/duet', duet_id=duet_id)
        self.assertEqual(again, final)

        # No further beat is accepted once the duet is complete, sessions still open.
        self.assert_api_error(409, 'duet_step_not_authorized', '/beat',
                             session_id=left, beat=4)

        left_receipt = self.client.post('/close', session_id=left)
        right_receipt = self.client.post('/close', session_id=right)
        left_report = self.client.get('/report', report_id=left_receipt['report_id'])
        right_report = self.client.get('/report', report_id=right_receipt['report_id'])
        self.assertEqual(self.client.post('/close', session_id=left)['report_id'],
                         left_receipt['report_id'])
        self.assertEqual(self.client.get('/report', report_id=left_receipt['report_id']),
                         left_report)
        left_attacks = [(e['data']['note_id'], e['data']['channel'])
                        for e in left_report['events'] if e['kind'] == 'attack']
        right_attacks = [(e['data']['note_id'], e['data']['channel'])
                         for e in right_report['events'] if e['kind'] == 'attack']
        self.assertEqual(left_attacks, [('P', 1), ('R', 2)])
        self.assertEqual(right_attacks, [('Q', 1)])
        left_stops = [(e['data']['note_id'], e['data']['reason'], e['beat'])
                      for e in left_report['events'] if e['kind'] == 'release']
        right_stops = [(e['data']['note_id'], e['data']['reason'], e['beat'])
                       for e in right_report['events'] if e['kind'] == 'release']
        self.assertEqual(left_stops, [('P', 'natural', 3), ('R', 'natural', 3)])
        self.assertEqual(right_stops, [('Q', 'natural', 3)])

    def test_idempotent_open_and_request_conflict(self):
        opened, (la, ra), (left_edition, right_edition) = self.open_group(
            'offset', request_id=202,
        )
        replay = self.client.post(
            '/duet', request_id=202,
            left={'edition_id': left_edition, 'anchor_beat': la},
            right={'edition_id': right_edition, 'anchor_beat': ra},
        )
        self.assertEqual(replay, opened)

        self.duet_post_error(409, 'duet_request_conflict', {
            'request_id': 202,
            'left': {'edition_id': left_edition, 'anchor_beat': 1},
            'right': {'edition_id': right_edition, 'anchor_beat': ra},
        })
        self.duet_post_error(409, 'duet_request_conflict', {
            'request_id': 202,
            'left': {'edition_id': left_edition + 100000, 'anchor_beat': la},
            'right': {'edition_id': right_edition, 'anchor_beat': ra},
        })

        other, _, _ = self.open_group('offset', request_id=203)
        self.assertNotEqual(other['duet_id'], opened['duet_id'])
        self.assertNotEqual(other['left_session_id'], opened['left_session_id'])

    def test_impossible_opens_nothing(self):
        left_id, right_id, la, ra = self.freeze_group('impossible')
        payload = {
            'request_id': 303,
            'left': {'edition_id': left_id, 'anchor_beat': la},
            'right': {'edition_id': right_id, 'anchor_beat': ra},
        }
        self.duet_post_error(409, 'duet_no_completion', payload)
        conn = sqlite3.connect(self.path)
        try:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM duets').fetchone()[0], 0)
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM sessions').fetchone()[0], 0)
        finally:
            conn.close()
        # A retried request number after a failed opening fails the same way.
        self.duet_post_error(409, 'duet_no_completion', payload)

    def test_diverging_keeps_fixed_routes(self):
        opened, (la, ra), _ = self.open_group('diverging', request_id=404)
        duet_id = opened['duet_id']
        left = opened['left_session_id']
        right = opened['right_session_id']
        anchor, final, _ = self.drive(duet_id)
        self.assertEqual((anchor['left_beat'], anchor['right_beat']), (la, ra))
        routes = {(v['session_id'], v['note_id']): (v['channel'], v['bend_cents'])
                  for v in anchor['voices']}
        self.assertEqual(routes[(left, 'P')], (1, 0))
        self.assertEqual(routes[(right, 'Q')], (2, 20))
        self.assertTrue(final['finished'])

        left_receipt = self.client.post('/close', session_id=left)
        right_receipt = self.client.post('/close', session_id=right)
        left_report = self.client.get('/report', report_id=left_receipt['report_id'])
        right_report = self.client.get('/report', report_id=right_receipt['report_id'])
        for report, note_id, expected_channel in (
            (left_report, 'P', 1), (right_report, 'Q', 2),
        ):
            channels = {
                voice['channel']
                for event in report['events'] if event['kind'] == 'frame'
                for voice in event['data']['voices'] if voice['note_id'] == note_id
            }
            self.assertEqual(channels, {expected_channel})

    def test_duet_seat_endpoints_are_locked(self):
        opened, _, _ = self.open_group('offset', request_id=505)
        left = opened['left_session_id']
        right = opened['right_session_id']
        self.assert_api_error(409, 'duet_seat_locked', '/release',
                              session_id=left, touch_id=1)
        self.assert_api_error(409, 'duet_seat_locked', '/change',
                              session_id=left, edition_id=1, beat=2)
        self.assert_api_error(409, 'duet_not_finished', '/close', session_id=left)
        self.assert_api_error(409, 'duet_not_finished', '/close', session_id=right)
        view = self.client.get('/duet', duet_id=opened['duet_id'])
        self.assertEqual((view['left_beat'], view['right_beat']), (0, 0))

    def test_unknown_and_malformed_references(self):
        status, payload = self.duet_get_raw({'duet_id': 9090})
        self.assertEqual(status, 404, payload)
        self.assertEqual(payload['error']['code'], 'duet_not_found')
        status, payload = self.duet_get_raw({'duet_id': 'abc'})
        self.assertEqual(status, 400)
        self.assertEqual(payload['error']['code'], 'invalid_request')

        left_id, right_id, _, _ = self.freeze_group('offset')
        right_seat = {'edition_id': right_id, 'anchor_beat': 2}
        left_seat = {'edition_id': left_id, 'anchor_beat': 2}

        bad = {'request_id': 606, 'left': left_seat, 'right': right_seat}
        del bad['request_id']
        self.duet_post_error(400, 'invalid_request', bad)

        self.duet_post_error(400, 'invalid_request', {
            'request_id': 607, 'left': ['not', 'object'], 'right': right_seat,
        })
        self.duet_post_error(400, 'invalid_request', {
            'request_id': '608', 'left': left_seat, 'right': right_seat,
        })
        self.duet_post_error(400, 'invalid_duet_score', {
            'request_id': 609,
            'left': {'edition_id': left_id, 'anchor_beat': 5},
            'right': right_seat,
        })
        short_edition = self.freeze(note('S', 1, 0))
        self.duet_post_error(400, 'invalid_duet_score', {
            'request_id': 610,
            'left': {'edition_id': short_edition, 'anchor_beat': 2},
            'right': right_seat,
        })
        crowded = self.freeze(*[note(f'N{i}', 1, 0) for i in range(5)])
        self.duet_post_error(400, 'invalid_duet_score', {
            'request_id': 611,
            'left': {'edition_id': crowded, 'anchor_beat': 1},
            'right': right_seat,
        })
        long_note = note('L', 1, 0, 0, 0, 0, 0)  # start 1, end 6
        long_edition = self.freeze(long_note)
        self.duet_post_error(400, 'invalid_duet_score', {
            'request_id': 612,
            'left': {'edition_id': long_edition, 'anchor_beat': 1},
            'right': right_seat,
        })
        self.duet_post_error(404, 'edition_not_found', {
            'request_id': 613,
            'left': {'edition_id': 999999, 'anchor_beat': 1},
            'right': right_seat,
        })

    def test_reopen_database_reads_anchor_and_continues(self):
        opened, _, _ = self.open_group('offset', request_id=707)
        duet_id = opened['duet_id']
        left = opened['left_session_id']
        right = opened['right_session_id']

        anchor = None
        view = None
        while True:
            view = self.client.get('/duet', duet_id=duet_id)
            if view['anchor'] is not None:
                anchor = view['anchor']
                break
            step = view['advanceable'][0]
            self.client.post('/beat', session_id=step['session_id'], beat=step['beat'])
        self.assertIsNotNone(anchor)
        remaining = self.client.get('/duet', duet_id=duet_id)['advanceable']
        self.assertEqual(remaining, [{'session_id': left, 'beat': 3}])

        program = (
            'import json, sys\n'
            'from demo import local_server\n'
            'with local_server(sys.argv[1]) as client:\n'
            '    did = int(sys.argv[2])\n'
            '    view = client.get("/duet", duet_id=did)\n'
            '    saved_anchor = view["anchor"]\n'
            '    while not view["finished"]:\n'
            '        step = view["advanceable"][0]\n'
            '        client.post("/beat", session_id=step["session_id"], beat=step["beat"])\n'
            '        view = client.get("/duet", duet_id=did)\n'
            '    print(json.dumps({"anchor": saved_anchor, "final": view}))\n'
        )
        child = subprocess.run(
            [sys.executable, '-B', '-c', program, str(self.path), str(duet_id)],
            cwd=Path(__file__).resolve().parent.parent,
            capture_output=True, text=True, timeout=30, check=True,
        )
        reopened = json.loads(child.stdout.strip().splitlines()[-1])
        self.assertEqual(reopened['anchor'], anchor)
        self.assertTrue(reopened['final']['finished'])
        self.assertEqual((reopened['final']['left_beat'], reopened['final']['right_beat']), (3, 3))

        final_view = self.client.get('/duet', duet_id=duet_id)
        self.assertEqual(final_view['anchor'], anchor)
        self.assertTrue(final_view['finished'])
        report_id = self.client.post('/close', session_id=left)['report_id']
        self.client.post('/close', session_id=right)
        report = self.client.get('/report', report_id=report_id)
        self.assertEqual(
            [e['data']['note_id'] for e in report['events'] if e['kind'] == 'attack'],
            ['P', 'R'],
        )

    def test_solo_practice_and_review_still_work(self):
        edition = self.freeze(note('Solo', 1, 10, 20))
        session = self.open(edition)
        first = self.beat(session, 1)
        self.assertEqual(first['frame']['channels'], {'1': 10})
        touch = first['attacks'][0]['touch_id']
        stop = self.release(session, touch)
        self.assertEqual(stop['reason'], 'manual')
        self.assertEqual(stop['beat'], 1)
        second = self.beat(session, 2)
        self.assertEqual(second['stops'], [])
        report = self.finish(session)
        self.assertEqual(report['session_id'], session)
        self.assertEqual(
            [e['kind'] for e in report['events']],
            ['attack', 'frame', 'release', 'frame'],
        )
