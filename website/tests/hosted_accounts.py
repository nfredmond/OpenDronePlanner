"""Exercise the published Auth and PostgREST contracts using disposable synthetic users.

Run only against your own configured project. No service key, real address or mailbox.
"""
import argparse
import json
import os
import re
import secrets
from urllib.error import HTTPError
from urllib.request import build_opener, HTTPRedirectHandler, Request


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def run(ref):
    origin = os.environ['VITE_SUPABASE_URL']
    key = os.environ['VITE_SUPABASE_PUBLISHABLE_KEY']
    if not (re.fullmatch('[a-z]{20}', ref) and origin == f'https://{ref}.supabase.co'
            and key.startswith('sb_publishable_')):
        raise ValueError('Set the same Supabase project and its publishable key.')
    http = build_opener(NoRedirect)

    def call(method, path, data=None, token=None, expected=(200, 201, 204)):
        headers = {'apikey': key, 'Content-Type': 'application/json', 'Prefer': 'return=representation'}
        if token:
            headers['Authorization'] = 'Bearer ' + token
        req = Request(origin + path, None if data is None else json.dumps(data).encode(),
                      headers, method=method)
        try:
            response = http.open(req, timeout=25)
        except HTTPError as error:
            response = error
        with response:
            body = response.read()
            parsed = json.loads(body) if body else None
            if response.status not in expected:
                code = parsed.get('code', 'unknown') if isinstance(parsed, dict) else 'unknown'
                raise RuntimeError(f'{method} {path.split("?")[0]} failed with HTTP {response.status}, code {code}.')
            return parsed

    def require(ok, step):
        if not ok:
            raise RuntimeError('Failed ' + step)

    def signup():
        body = {'email': 'synthetic-' + secrets.token_hex(8) + '@opendroneplanner.invalid',
                'password': secrets.token_urlsafe(32)}
        session = call('POST', '/auth/v1/signup', body)
        require(session.get('access_token'), 'password account creation')
        users.append(body)
        return session['access_token']

    def signin(body):
        return call('POST', '/auth/v1/token?grant_type=password', body)['access_token']

    users = []
    table = '/rest/v1/survey_plans'
    example = dict(name='Synthetic QA yard', camera='mini12', height=32, front=78, side=68,
                   speed=3.5, interval=2, shutter=1000, target=50, angle=0, crosshatch=False,
                   width=120, depth=74, sensorWidth=9.6, sensorHeight=7.2, focalLength=6.7,
                   imageWidth=4032, boundary=[])
    settings = call('GET', '/auth/v1/settings')
    require(settings.get('mailer_autoconfirm') and not settings.get('disable_signup'),
            'username-only project configuration')
    try:
        a, b = signup(), signup()
        print('Created two synthetic users.')
        call('GET', table, expected=(401, 403))
        one, = call('POST', table, {'slot': 1, 'plan': example}, a)
        require(one['revision'] == 1 and one['plan'] == example, 'initial save')
        require(call('GET', table, token=b) == [], 'separate libraries')
        path = table + '?id=eq.' + one['id'] + '&revision=eq.1'
        require(call('PATCH', path, {'plan': example}, b) == [], 'update ownership')
        require(call('DELETE', path, token=b) == [], 'delete ownership')
        print('Signed-out access denied. Owners can see and edit only their own work.')
        call('POST', table, {'slot': 1, 'plan': example}, a, (409,))
        for invalid in ({'slot': 51}, {'plan': dict(example, name='')},
                        {'plan': dict(example, boundary=[[0, 0]])},
                        {'plan': dict(example, attachments=['Synthetic'])}):
            call('POST', table, {'slot': 2, 'plan': example, **invalid}, a, (400,))
        call('POST', '/auth/v1/logout?scope=local', {}, a)
        a = signin(users[0])
        require(call('GET', table, token=a) == [one], 'fresh sign-in persistence')
        two, = call('PATCH', path, {'plan': dict(example, front=80)}, a)
        require(two['revision'] == 2 and two['plan']['front'] == 80, 'versioned save')
        require(call('PATCH', path, {'plan': example}, a) == [], 'stale update')
        require(call('DELETE', path, token=a) == [], 'stale delete')
        require(len(call('DELETE', path[:-1] + '2', token=a)) == 1, 'delete current version')
        again, = call('POST', table, {'slot': 1, 'plan': example}, a)
        require(again['id'] != one['id'], 'fresh ID after deleting a slot')
        print('Limits, sign-in persistence, version conflicts and slot reuse passed.')
    finally:
        errors = 0
        for user in users:
            try:
                token = signin(user)
                call('POST', '/rest/v1/rpc/delete_my_account', {}, token)
                call('POST', '/auth/v1/token?grant_type=password', user, expected=(400, 401))
            except Exception:
                errors += 1
        if errors:
            raise RuntimeError(f'Check cleanup of {errors} synthetic account(s) on the test project.')
        print(f'Removed {len(users)} synthetic accounts and checked sign-in was refused.')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--disposable-users-on', required=True, metavar='PROJECT_REF')
    run(parser.parse_args().disposable_users_on)
