from desk.storage import RehearsalStore
from tests.support import HTTPFixture, note


class ScoreTests(HTTPFixture):
    def test_freeze_and_open(self):
        score = note('P', 1, 20, 0, -20)
        frozen = self.client.post('/freeze', title='第一段', notes=[score])
        self.assertEqual(frozen['proof'], {
            'title': '第一段', 'first_sounding_beat': 1, 'last_sounding_beat': 3, 'notes': [score],
        })
        opened = self.client.post('/open', edition_id=frozen['edition_id'])
        self.assertEqual(opened['edition_id'], frozen['edition_id'])
        self.assertEqual(opened['first_beat'], 1)
        frame = self.beat(opened['session_id'], 1)['frame']
        self.assertEqual(frame['edition_id'], frozen['edition_id'])
        self.assertEqual(frame['channels'], {'1': 20})
        self.assertEqual(self.beat(opened['session_id'], 2)['frame']['channels'], {'1': 0})

    def test_immutable_edition(self):
        draft = note('P', 1, 20)
        a = self.freeze(draft, title='同一草稿')
        draft['bends']['1'] = -20
        b = self.freeze(draft, title='同一草稿')
        self.assertNotEqual(a, b)
        for edition, bend in ((a, 20), (b, -20)):
            opened = self.client.post('/open', edition_id=edition)
            self.assertEqual(opened['edition_id'], edition)
            output = self.beat(opened['session_id'], 1)
            self.assertEqual(output['attacks'][0]['edition_id'], edition)
            self.assertEqual(output['frame']['channels'], {'1': bend})

    def test_unfrozen(self):
        failure = self.assert_api_error(404, 'edition_not_found', '/open', edition_id=902)
        self.assertNotIn('session_id', failure)
        edition = self.freeze(note('P', 1, 20))
        self.assertEqual(self.open(edition), 1)

    def test_reinitialize(self):
        original, candidate = self.fixtures('compatible')
        session = self.open(original)
        self.beat(session, 1)
        request = self.change(session, candidate)
        RehearsalStore(self.path).initialize()
        RehearsalStore(self.path).initialize()
        self.assertEqual(self.status(request)['status'], 'pending')
        self.assertEqual(self.beat(session, 2)['frame']['edition_id'], candidate)
        self.assertEqual(self.beat(session, 3)['frame']['channels'], {'1': 20, '2': -20})
        second_session = self.open(original)
        self.assertEqual(self.beat(second_session, 1)['frame']['channels'], {'1': 20})

    def test_missing_bend(self):
        broken = note('P', 1, 20, 20, 20)
        del broken['bends']['2']
        result = self.assert_api_error(400, 'invalid_score', '/freeze', title='缺中拍', notes=[broken])
        self.assertNotIn('edition_id', result)
        self.assert_api_error(404, 'edition_not_found', '/open', edition_id=1)
        broken['bends']['2'] = 20
        self.assertEqual(self.freeze(broken), 1)

    def test_invalid_interval(self):
        broken = note('P', 2)
        self.assert_api_error(400, 'invalid_score', '/freeze', title='空区间', notes=[broken])
        self.assert_api_error(404, 'edition_not_found', '/open', edition_id=1)
        self.assertEqual(self.freeze(note('P', 2, 0)), 1)

    def test_non_integer_bend(self):
        for value in (True, 20.5, None, '20'):
            with self.subTest(value=value):
                self.assert_api_error(400, 'invalid_score', '/freeze', title='非整数', notes=[note('P', 1, value)])
        self.assertEqual(self.freeze(note('P', 1, 0)), 1)

    def test_unplayable_initial_edition(self):
        edition = self.freeze(note('A', 1, 0, 0, 1), note('B', 1, 1, 0, 0), note('C', 1, 0, 1, 0))
        self.assert_api_error(409, 'unplayable_score', '/open', edition_id=edition)
        self.assertEqual(self.open(self.freeze(note('X', 1, 0))), 1)
