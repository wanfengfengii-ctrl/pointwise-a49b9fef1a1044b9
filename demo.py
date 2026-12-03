import json
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from desk.http import serve
from desk.service import RehearsalService
from desk.storage import RehearsalStore


class Client:
    def __init__(self, port):
        self.base_url = f'http://127.0.0.1:{port}'

    def call(self, path, *, body=None, query=None):
        url = self.base_url + path
        if query is not None:
            url += '?' + urlencode(query)
        data = json.dumps(body).encode('utf-8') if body is not None else None
        request = Request(url, data=data, headers={'Content-Type': 'application/json'})
        try:
            response = urlopen(request, timeout=10)
        except HTTPError as error:
            response = error
        with response:
            return response.code, json.load(response)

    def post(self, path, **body):
        return self._success(*self.call(path, body=body))

    def get(self, path, **query):
        return self._success(*self.call(path, query=query))

    @staticmethod
    def _success(status, result):
        if status != 200:
            raise AssertionError(f'expected HTTP 200, got {status}: {result!r}')
        return result


@contextmanager
def local_server(path):
    service = RehearsalService(RehearsalStore(path))
    with serve(service) as server:
        worker = Thread(target=server.serve_forever, kwargs={'poll_interval': 0.05}, daemon=True)
        worker.start()
        try:
            yield Client(server.server_port)
        finally:
            server.shutdown()
            worker.join()


def sample(name):
    path = Path(__file__).resolve().parent / 'examples' / name
    return json.loads(path.read_text(encoding='utf-8'))


def voice_bends(frame):
    return {voice['note_id']: [voice['channel'], voice['bend_cents']] for voice in frame['voices']}


def play_case(client, original, candidate, release_when):
    session = client.post('/open', edition_id=original)['session_id']
    first = client.post('/beat', session_id=session, beat=1)
    touch = first['attacks'][0]['touch_id']
    assert voice_bends(first['frame']) == {'P': [1, 20]}
    change = client.post('/change', session_id=session, edition_id=candidate, beat=2)
    pending = client.get('/status', change_id=change['change_id'])
    assert change['status'] == pending['status'] == 'pending'
    stop = None
    if release_when == 'before':
        stop = client.post('/release', session_id=session, touch_id=touch)
    second = client.post('/beat', session_id=session, beat=2)
    if release_when == 'after':
        stop = client.post('/release', session_id=session, touch_id=touch)
    third = client.post('/beat', session_id=session, beat=3)
    client.post('/beat', session_id=session, beat=4)
    status = client.get('/status', change_id=change['change_id'])
    assert status['status'] == second['change']['status']
    assert status['effective_edition_id'] == third['frame']['edition_id']
    assert status['decision_sequence'] == second['change']['sequence']
    if release_when == 'before':
        assert stop['sequence'] < status['decision_sequence']
    if release_when == 'after':
        assert stop['sequence'] > status['decision_sequence']
    receipt = client.post('/close', session_id=session)
    report = client.get('/report', report_id=receipt['report_id'])
    assert report == client.get('/report', report_id=receipt['report_id'])
    reported_attacks = {
        event['data']['note_id']: event['data']['origin']['edition_id']
        for event in report['events'] if event['kind'] == 'attack'
    }
    assert sum(event['kind'] == 'attack' and event['data']['touch_id'] == touch for event in report['events']) == 1
    return {'status': status['status'], 'beat_3': voice_bends(third['frame'])}, reported_attacks


def run():
    initial = sample('initial.json')
    replacements = sample('replacements.json')
    with TemporaryDirectory(prefix='rehearsal-demo-') as folder:
        with local_server(Path(folder) / 'demo.sqlite3') as client:
            original = client.post('/freeze', **initial)['edition_id']
            compatible = client.post('/freeze', **replacements['compatible'])['edition_id']
            conflict = client.post('/freeze', **replacements['later_conflict'])['edition_id']
            cases = [
                ('T4', 'compatible', compatible, 'none', 'applied', {'P': [1, 20], 'Q': [2, -20]}, {'P': original, 'Q': compatible}),
                ('T6.LaterConflict', 'later_conflict', conflict, 'none', 'rejected', {'P': [1, 20], 'O': [1, 20]}, {'P': original, 'O': original}),
                ('T7.BeforeCutoff', 'later_conflict', conflict, 'before', 'applied', {'Q': [1, -20], 'R': [2, 40]}, {'P': original, 'Q': conflict, 'R': conflict}),
                ('T7.AfterCutoff', 'later_conflict', conflict, 'after', 'rejected', {'O': [1, 20]}, {'P': original, 'O': original}),
            ]
            for case_id, target, candidate, when, status, bend_map, origins in cases:
                actual, downstream = play_case(client, original, candidate, when)
                expected = {'status': status, 'beat_3': bend_map}
                assert actual == expected, (case_id, expected, actual)
                assert downstream == origins, (case_id, origins, downstream)
                evidence = {
                    'case_id': case_id,
                    'input': {'initial': initial, 'candidate': replacements[target], 'cutover_beat': 2, 'release': when},
                    'expected': expected,
                    'actual': actual,
                    'downstream_expected': origins,
                    'downstream_actual': downstream,
                    'code_paths': ['desk/handoff.py', 'play/cutover.py', 'play/allocation.py', 'play/channels.py', 'review/attribution.py'],
                    'oracle': '手算第 3 拍各声部所需弯音，保留未停 P 的通道 1；按实际起音版号核对复盘。',
                }
                print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    run()
