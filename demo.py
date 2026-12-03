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


def _duet_beat_map(frame):
    return {
        f"{voice['session_id']}:{voice['note_id']}": [voice['channel'], voice['bend_cents']]
        for voice in frame['voices']
    }


def run_duet_cases(client):
    duet_examples = sample('duet.json')
    request_ids = {'offset': 9101, 'impossible': 9102, 'diverging': 9103}
    expectations = {
        'offset': {
            'anchor_beats': [2, 2],
            'channels': {'1': 0, '2': 20},
            'routes': {'L:P': [1, 0], 'R:Q': [1, 0], 'L:R': [2, 20]},
        },
        'diverging': {
            'anchor_beats': [2, 2],
            'channels': {'1': 0, '2': 20},
            'routes': {'L:P': [1, 0], 'R:Q': [2, 20]},
        },
    }
    for case_id in ('offset', 'impossible', 'diverging'):
        group = duet_examples[case_id]
        left_edition = client.post(
            '/freeze', title=group['left']['title'], notes=group['left']['notes'],
        )['edition_id']
        right_edition = client.post(
            '/freeze', title=group['right']['title'], notes=group['right']['notes'],
        )['edition_id']
        anchor_beats = group['anchor_beats']
        seat_body = {
            'request_id': request_ids[case_id],
            'left': {'edition_id': left_edition, 'anchor_beat': anchor_beats['left']},
            'right': {'edition_id': right_edition, 'anchor_beat': anchor_beats['right']},
        }
        evidence = {
            'case_id': f'duet.{case_id}',
            'input': {'left': group['left'], 'right': group['right'], 'anchor_beats': anchor_beats},
        }

        if case_id == 'impossible':
            status, payload = client.call('/duet', body=seat_body)
            assert status == 409 and payload['error']['code'] == 'duet_no_completion', (status, payload)
            evidence['expected'] = {'open_status': 409, 'error_code': 'duet_no_completion'}
            evidence['actual'] = {'status': status, 'error': payload['error']}
            evidence['oracle'] = '对照拍共响须同时容纳 0、20、40 三种音分，两路通道无解，不开场不建席。'
            print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))
            continue

        opened = client.post('/duet', **seat_body)
        replay = client.post('/duet', **seat_body)
        assert replay == opened, (replay, opened)
        conflict_body = dict(seat_body)
        conflict_body['left'] = dict(seat_body['left'], anchor_beat=1)
        conflict_status, conflict_payload = client.call('/duet', body=conflict_body)
        assert conflict_status == 409 and conflict_payload['error']['code'] == 'duet_request_conflict'

        first_left = None
        if case_id == 'offset':
            status, payload = client.call(
                '/beat', body={'session_id': opened['left_session_id'], 'beat': 1},
            )
            assert status == 409 and payload['error']['code'] == 'duet_step_not_authorized'
            untouched = client.get('/duet', duet_id=opened['duet_id'])
            assert (untouched['left_beat'], untouched['right_beat']) == (0, 0)
            first_left = {'status': status, 'error': payload['error'], 'beats_after': [0, 0]}

        steps = []
        while True:
            view = client.get('/duet', duet_id=opened['duet_id'])
            if view['finished']:
                break
            step = view['advanceable'][0]
            response = client.post('/beat', session_id=step['session_id'], beat=step['beat'])
            steps.append({
                'session_id': step['session_id'], 'beat': step['beat'],
                'combined_beats': [
                    response['combined_frame']['left_beat'],
                    response['combined_frame']['right_beat'],
                ],
                'combined_channels': response['combined_frame']['channels'],
                'combined_voices': _duet_beat_map(response['combined_frame']),
                'attacks': [{'note_id': a['note_id'], 'channel': a['channel']}
                            for a in response['attacks']],
                'stops': [{'note_id': s['note_id'], 'reason': s['reason']}
                          for s in response['stops']],
            })

        final_view = client.get('/duet', duet_id=opened['duet_id'])
        anchor = final_view['anchor']
        assert anchor is not None
        exp = expectations[case_id]
        assert [anchor['left_beat'], anchor['right_beat']] == exp['anchor_beats']
        assert anchor['channels'] == exp['channels'], (anchor['channels'], exp['channels'])
        routes = {
            f"{'L' if v['session_id'] == opened['left_session_id'] else 'R'}:{v['note_id']}":
                [v['channel'], v['bend_cents']]
            for v in anchor['voices']
        }
        assert routes == exp['routes'], (routes, exp['routes'])

        left_receipt = client.post('/close', session_id=opened['left_session_id'])
        right_receipt = client.post('/close', session_id=opened['right_session_id'])
        left_report = client.get('/report', report_id=left_receipt['report_id'])
        right_report = client.get('/report', report_id=right_receipt['report_id'])
        attack_routes = {
            'left': [(e['data']['note_id'], e['data']['channel'])
                     for e in left_report['events'] if e['kind'] == 'attack'],
            'right': [(e['data']['note_id'], e['data']['channel'])
                      for e in right_report['events'] if e['kind'] == 'attack'],
        }
        evidence.update({
            'expected': {
                'opening': opened,
                'first_left_beat': first_left,
                'anchor_beats': exp['anchor_beats'],
                'anchor_channels': exp['channels'],
                'anchor_routes': exp['routes'],
                'report_attacks': attack_routes,
            },
            'actual': {
                'opening': opened,
                'idempotent_replay_matches': replay == opened,
                'changed_params_status': conflict_status,
                'first_left_beat': first_left,
                'schedule': final_view['schedule'],
                'anchor': anchor,
                'steps': steps,
                'report_ids': [left_receipt['report_id'], right_receipt['report_id']],
                'report_attacks': attack_routes,
                'repeat_close_reports': [
                    client.post('/close', session_id=opened['left_session_id'])['report_id'],
                    client.post('/close', session_id=opened['right_session_id'])['report_id'],
                ],
            },
            'code_paths': ['duet/planner.py', 'duet/runtime.py', 'desk/http.py',
                           'play/cutover.py', 'review/closing.py'],
            'oracle': '联合规划固定各原触键通道并搜索错拍 interleaving；对照帧取两席同处指定拍的首次合成帧，'
                      '之后各席沿原 /beat 走到自然止音，再取原样式复盘。',
        })
        print('POINTWISE_SCENARIO ' + json.dumps(evidence, ensure_ascii=False, sort_keys=True))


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

            run_duet_cases(client)


if __name__ == '__main__':
    run()
