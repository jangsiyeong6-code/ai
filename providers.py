"""Authorized adapters, bounded calls, timeouts and no redirect credential forwarding."""
import os
import socket
import ipaddress
from datetime import timedelta
from urllib.parse import urlparse
import requests
from records import utc, stamp


class SourceError(Exception):
    def __init__(self, code, retry_after=0):
        super().__init__(code)
        self.code, self.retry_after = code, retry_after


class Transport:
    def __init__(self, max_requests):
        self.used = 0
        self.limit = max_requests

    def get(self, url, **kwargs):
        if self.used >= self.limit:
            raise SourceError('request_budget_exhausted')
        self.used += 1
        try:
            response = requests.get(url, timeout=(5, 25), allow_redirects=False, **kwargs)
        except requests.RequestException:
            raise SourceError('network_error') from None
        if response.status_code == 429:
            try:
                retry = min(604800, max(3600, int(response.headers.get('Retry-After', '3600'))))
            except ValueError:
                retry = 86400
            raise SourceError('rate_limited', retry)
        if response.status_code != 200:
            raise SourceError('provider_http_' + str(response.status_code))
        if len(response.content) > 10_000_000:
            raise SourceError('response_too_large')
        try:
            return response.json()
        except ValueError:
            raise SourceError('invalid_json') from None


def approved_feed(source, now, transport):
    prefix = source['id'].upper()
    url = os.environ.get(prefix + '_FEED_URL', '')
    parsed = urlparse(url)
    allowed = os.environ.get(prefix + '_FEED_HOST', '')
    if parsed.scheme != 'https' or parsed.hostname != allowed or not allowed or parsed.username or parsed.password:
        raise SourceError('approved_feed_not_configured')
    if parsed.port not in (None, 443):
        raise SourceError('feed_port_not_allowed')
    try:
        addresses = {a[4][0] for a in socket.getaddrinfo(allowed, 443)}
    except OSError:
        raise SourceError('feed_dns_error') from None
    if not addresses or any(not ipaddress.ip_address(address).is_global for address in addresses):
        raise SourceError('private_feed_not_allowed')
    headers = {}
    if token := os.environ.get(prefix + '_FEED_TOKEN'):
        headers['Authorization'] = 'Bearer ' + token
    data = transport.get(url, headers=headers)
    if not isinstance(data, dict) or data.get('schema_version') != 1 or not isinstance(data.get('records'), list):
        raise SourceError('invalid_feed_schema')
    if len(data['records']) > 10000:
        raise SourceError('record_budget_exhausted')
    return data['records']


def alpha_vantage(source, now, transport):
    key = os.environ.get('ALPHAVANTAGE_API_KEY')
    if not key:
        raise SourceError('api_key_missing')
    records = []
    for symbol in source['symbols']:
        result = transport.get('https://www.alphavantage.co/query', params={
            'function': 'TIME_SERIES_DAILY_ADJUSTED', 'symbol': symbol,
            'outputsize': 'compact', 'apikey': key})
        if 'Time Series (Daily)' not in result:
            raise SourceError('provider_entitlement_or_limit')
        for day, value in result['Time Series (Daily)'].items():
            # End of NY calendar day is a conservative publication upper bound.
            from zoneinfo import ZoneInfo
            from datetime import datetime
            observed = datetime.fromisoformat(day + 'T23:59:59').replace(tzinfo=ZoneInfo('America/New_York'))
            if observed > now:
                continue
            records.append(dict(kind='prices', symbol=symbol, period=day,
                observed_at=stamp(observed), available_at=stamp(now), point_in_time=True,
                payload={'adj_close': float(value['5. adjusted close']),
                         'volume': float(value['6. volume']), 'price_type': 'adjusted_close'}))
    return records


def newsapi(source, now, transport):
    key = os.environ.get('NEWSAPI_KEY')
    if not key:
        raise SourceError('api_key_missing')
    if os.environ.get('NEWSAPI_PRODUCTION_PLAN') != 'confirmed':
        raise SourceError('production_plan_not_confirmed')
    records = []
    for symbol in source['symbols']:
        result = transport.get('https://newsapi.org/v2/everything', headers={'X-Api-Key': key},
            params={'q': symbol, 'from': (now - timedelta(days=1)).isoformat(),
                    'to': now.isoformat(), 'sortBy': 'publishedAt', 'pageSize': 100,
                    'page': 1, 'language': 'en'})
        if result.get('status') != 'ok':
            raise SourceError('provider_api_error')
        if result.get('totalResults', 0) > 100:
            # Partial collections do not count as fresh successful collections.
            raise SourceError('coverage_exceeds_request_budget')
        for item in result['articles']:
            records.append(dict(kind='news', symbol=symbol, period=item['url'],
                observed_at=item['publishedAt'], available_at=stamp(now), point_in_time=True,
                payload={'url': item['url'], 'publisher': item['source']['name'], 'category': None}))
    return records


ADAPTERS = {'approved_feed': approved_feed, 'alpha_vantage': alpha_vantage, 'newsapi': newsapi}
