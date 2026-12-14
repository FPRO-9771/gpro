"""Google sign-in: sends someone to Google and learns who came back.

Only answers "which Google account is this?". Whether that account may come
in is the list of users (web/auth.py).
"""
from typing import Dict, Optional
from urllib.parse import urlencode

import requests
from flask import current_app

AUTHORIZE_URL = 'https://accounts.google.com/o/oauth2/v2/auth'
TOKEN_URL = 'https://oauth2.googleapis.com/token'
USERINFO_URL = 'https://openidconnect.googleapis.com/v1/userinfo'
TIMEOUT = 10


class GoogleService:

    @staticmethod
    def configured() -> bool:
        config = current_app.config
        return bool(config.get('GOOGLE_CLIENT_ID') and config.get('GOOGLE_CLIENT_SECRET'))

    @staticmethod
    def login_url(callback_url: str, state: str) -> str:
        """Google's sign-in page. It always asks which account, because shop
        computers are shared."""
        return AUTHORIZE_URL + '?' + urlencode({
            'client_id': current_app.config['GOOGLE_CLIENT_ID'],
            'redirect_uri': callback_url,
            'response_type': 'code',
            'scope': 'openid email profile',
            'state': state,
            'prompt': 'select_account',
        })

    @staticmethod
    def profile(code: str, callback_url: str) -> Optional[Dict[str, str]]:
        """The verified email and name of whoever just signed in, or None."""
        config = current_app.config
        try:
            token = requests.post(TOKEN_URL, timeout=TIMEOUT, data={
                'code': code,
                'client_id': config['GOOGLE_CLIENT_ID'],
                'client_secret': config['GOOGLE_CLIENT_SECRET'],
                'redirect_uri': callback_url,
                'grant_type': 'authorization_code',
            }).json().get('access_token')
            if not token:
                return None
            info = requests.get(USERINFO_URL, timeout=TIMEOUT,
                                headers={'Authorization': f'Bearer {token}'}).json()
        except (requests.RequestException, ValueError):
            return None
        if not info.get('email') or info.get('email_verified') not in (True, 'true'):
            return None
        return {'email': info['email'], 'name': info.get('name') or info['email']}
