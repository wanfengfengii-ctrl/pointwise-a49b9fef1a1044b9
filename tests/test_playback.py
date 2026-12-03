from demo import voice_bends
from tests.support import HTTPFixture, note


class PlaybackTests(HTTPFixture):
    def test_share(self):
        session = self.open(self.freeze(note('P', 1, 0, 15), note('Q', 1, 0, 15)))
        first = self.beat(session, 1)
        self.assertEqual(first['frame']['channels'], {'1': 0})
        self.assertEqual([(attack['note_id'], attack['channel']) for attack in first['attacks']], [('P', 1), ('Q', 1)])
        second = self.beat(session, 2)
        self.assertEqual(second['attacks'], [])
        self.assertEqual(voice_bends(second['frame']), {'P': [1, 15], 'Q': [1, 15]})

    def test_empty_beat(self):
        session = self.open(self.freeze(note('P', 1, 0), note('Q', 3, 5)))
        first = self.beat(session, 1)
        gap = self.beat(session, 2)
        self.assertEqual(gap['attacks'], [])
        self.assertEqual(gap['frame']['channels'], {})
        self.assertEqual(gap['frame']['voices'], [])
        self.assertEqual(gap['stops'][0]['touch_id'], first['attacks'][0]['touch_id'])
        self.assertEqual(self.beat(session, 3)['attacks'][0]['note_id'], 'Q')

    def test_half_open(self):
        session = self.open(self.freeze(note('P', 1, 20), note('Q', 2, -20)))
        self.beat(session, 1)
        boundary = self.beat(session, 2)
        self.assertEqual(boundary['stops'][0]['reason'], 'natural')
        self.assertLess(boundary['stops'][0]['sequence'], boundary['attacks'][0]['touch_id'])
        self.assertEqual(voice_bends(boundary['frame']), {'Q': [1, -20]})

    def test_next_beat(self):
        original, candidate = self.fixtures('compatible')
        session = self.open(original)
        change = self.change(session, candidate)
        self.assert_api_error(409, 'next_beat_required', '/beat', session_id=session, beat=2)
        self.assertEqual(self.status(change)['status'], 'pending')
        self.assertEqual(self.beat(session, 1)['frame']['edition_id'], original)
        self.assertEqual(self.beat(session, 2)['frame']['edition_id'], candidate)
        self.assertEqual(self.status(change)['status'], 'applied')

    def test_sustain(self):
        original, candidate = self.fixtures('compatible')
        session = self.open(original)
        first = self.beat(session, 1)
        touch = first['attacks'][0]['touch_id']
        self.assertEqual(voice_bends(first['frame']), {'P': [1, 20]})
        change = self.change(session, candidate)
        second = self.beat(session, 2)
        self.assertEqual([(a['note_id'], a['channel']) for a in second['attacks']], [('Q', 2)])
        third = self.beat(session, 3)
        self.assertEqual(third['attacks'], [])
        self.assertEqual(voice_bends(third['frame']), {'P': [1, 20], 'Q': [2, -20]})
        self.assertEqual(third['frame']['channels'], {'1': 20, '2': -20})
        continued = next(voice for voice in third['frame']['voices'] if voice['note_id'] == 'P')
        self.assertEqual((continued['touch_id'], continued['edition_id']), (touch, original))
        self.assertEqual(self.status(change)['status'], 'applied')

    def test_offer_curves(self):
        original, candidate = self.fixtures('same_start')
        session = self.open(original)
        self.beat(session, 1)
        change = self.change(session, candidate)
        staged = self.beat(session, 2)
        self.assertEqual([(a['note_id'], a['channel']) for a in staged['attacks']], [('Q', 2), ('R', 1)])
        self.assertEqual(voice_bends(self.beat(session, 3)['frame']), {'P': [1, 20], 'Q': [2, -20], 'R': [1, 20]})
        self.assertEqual(self.status(change)['status'], 'applied')

    def test_elapsed(self):
        original, candidate = self.fixtures('compatible')
        session = self.open(original)
        self.beat(session, 1)
        self.beat(session, 2)
        failure = self.assert_api_error(409, 'elapsed_beat', '/change', session_id=session, edition_id=candidate, beat=2)
        self.assertNotIn('change_id', failure)
        third = self.beat(session, 3)
        self.assertEqual(third['frame']['edition_id'], original)
        self.assertEqual([a['note_id'] for a in third['attacks']], ['O'])

    def test_unknown_request(self):
        self.assert_api_error(404, 'change_not_found', '/status', change_id=999)

    def test_pending_until_boundary(self):
        original, candidate = self.fixtures('immediate_conflict')
        session = self.open(original)
        self.beat(session, 1)
        change = self.change(session, candidate)
        self.assertEqual(change['status'], 'pending')
        pending = self.status(change)
        self.assertEqual(pending['status'], 'pending')
        self.assertIsNone(pending['decision_sequence'])
        self.assertIsNone(pending['effective_edition_id'])
        self.beat(session, 2)
        self.assertEqual(self.status(change)['status'], 'rejected')

    def _assert_refused_and_old_score(self, replacement):
        original, candidate = self.fixtures(replacement)
        reference = self.open(original)
        for index in (1, 2, 3):
            regular = self.beat(reference, index)
        self.assertEqual(voice_bends(regular['frame']), {'P': [1, 20], 'O': [1, 20]})

        session = self.open(original)
        self.beat(session, 1)
        change = self.change(session, candidate)
        boundary = self.beat(session, 2)
        status = self.status(change)
        self.assertEqual(status['status'], 'rejected')
        self.assertEqual(status['reason'], 'no_channel_assignment')
        self.assertEqual(status['effective_edition_id'], original)
        self.assertEqual(boundary['change']['sequence'], status['decision_sequence'])
        self.assertEqual(boundary['frame']['edition_id'], original)
        self.assertEqual(boundary['attacks'], [])
        resumed = self.beat(session, 3)
        self.assertEqual(voice_bends(resumed['frame']), voice_bends(regular['frame']))
        self.assertEqual([(a['note_id'], a['edition_id']) for a in resumed['attacks']], [('O', original)])
        self.beat(session, 4)
        report = self.finish(session)
        self.assertEqual([event['data']['note_id'] for event in report['events'] if event['kind'] == 'attack'], ['P', 'O'])
        self.assertEqual(report['final_edition_id'], original)

    def test_incompatible(self):
        self._assert_refused_and_old_score('immediate_conflict')

    def test_later_conflict_keeps_old_score(self):
        self._assert_refused_and_old_score('later_conflict')

    def test_release_order(self):
        original, candidate = self.fixtures('later_conflict')
        for before in (True, False):
            with self.subTest(before=before):
                session = self.open(original)
                first = self.beat(session, 1)
                touch = first['attacks'][0]['touch_id']
                change = self.change(session, candidate)
                if before:
                    stop = self.release(session, touch)
                boundary = self.beat(session, 2)
                if not before:
                    stop = self.release(session, touch)
                decision = self.status(change)
                self.assertEqual(stop['reason'], 'manual')
                self.assertEqual(stop['beat'], 1 if before else 2)
                self.assertEqual(stop['sequence'] < decision['decision_sequence'], before)
                following = self.beat(session, 3)
                if before:
                    self.assertEqual(decision['status'], 'applied')
                    self.assertEqual(boundary['frame']['edition_id'], candidate)
                    self.assertEqual(voice_bends(following['frame']), {'Q': [1, -20], 'R': [2, 40]})
                else:
                    self.assertEqual(decision['status'], 'rejected')
                    self.assertEqual(boundary['frame']['edition_id'], original)
                    self.assertEqual(voice_bends(boundary['frame']), {'P': [1, 20]})
                    self.assertEqual(voice_bends(following['frame']), {'O': [1, 20]})
                self.assertEqual(self.status(change), decision)

    def test_unknown_touch(self):
        edition = self.freeze(note('P', 1, 10, 10))
        first_session = self.open(edition)
        second_session = self.open(edition)
        foreign_touch = self.beat(first_session, 1)['attacks'][0]['touch_id']
        second_touch = self.beat(second_session, 1)['attacks'][0]['touch_id']
        self.assert_api_error(409, 'voice_not_active', '/release', session_id=second_session, touch_id=foreign_touch)
        self.assertEqual(self.beat(second_session, 2)['frame']['voices'][0]['touch_id'], second_touch)
        self.release(second_session, second_touch)
        self.assert_api_error(409, 'voice_not_active', '/release', session_id=second_session, touch_id=second_touch)
        self.assertEqual(voice_bends(self.beat(first_session, 2)['frame']), {'P': [1, 10]})

    def test_cutover_uses_natural_stop_and_skips_earlier_starts(self):
        original = self.freeze(note('P', 1, 20), note('O', 2, 20))
        candidate = self.freeze(note('Earlier', 1, 80, 80), note('Q', 2, -20), note('R', 2, 40))
        session = self.open(original)
        old_touch = self.beat(session, 1)['attacks'][0]['touch_id']
        self.change(session, candidate)
        boundary = self.beat(session, 2)
        stop = boundary['stops'][0]
        self.assertEqual(stop['touch_id'], old_touch)
        self.assertLess(stop['sequence'], boundary['change']['sequence'])
        self.assertEqual(boundary['change']['status'], 'applied')
        self.assertEqual(voice_bends(boundary['frame']), {'Q': [1, -20], 'R': [2, 40]})
