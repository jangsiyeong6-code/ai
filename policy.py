"""Fail closed for missing rights, stale observations and weak validation."""
from records import utc

SIZES = ['소형주', '중형주', '대형주']


def size_of(value):
    if value is None:
        return '시가총액 미확인'
    if value < 250_000_000:
        return '초소형주'
    if value < 2_000_000_000:
        return '소형주'
    if value < 10_000_000_000:
        return '중형주'
    return '대형주'


def source_status(source, now):
    config = source['config']
    if not config['display_allowed']:
        return '공개 권한 확인 중'
    if not source['last_success']:
        return '자료 없음'
    if source['status'] == 'failed':
        return '최근 수집 실패'
    if not source['last_observation'] or (now - utc(source['last_observation'])).total_seconds() > config['stale_seconds']:
        return '오래된 자료'
    return '갱신 정상'


def validation_reasons(validation):
    reasons = []
    if validation.get('train_weeks', 0) < 52 or validation.get('train_rows', 0) < 100:
        reasons.append('학습 표본 부족 · 최소 52주·100건')
    if validation.get('train_symbols', 0) < 3 or validation.get('classes', 0) < 2:
        reasons.append('학습 종목 또는 결과 분포 부족')
    if validation.get('test_rows', 0) < 100 or validation.get('test_weeks', 0) < 12:
        reasons.append('시간순 검증 부족 · 최소 100건·12주')
    if not validation.get('point_in_time', False):
        reasons.append('당시 관측 자료 보존 필요')
    if validation.get('brier') is None or validation.get('baseline_brier') is None or validation['brier'] >= validation['baseline_brier']:
        reasons.append('기준 모형보다 확률 오차가 개선되지 않음')
    return reasons


def public_probability(forecast, sources, now):
    reasons = list(forecast.get('reasons', []))
    reasons += validation_reasons(forecast.get('validation', {}))
    if utc(forecast['expires_at']) <= now:
        reasons.append('예측 유효 기간 종료')
    for kind in ('trends', 'prices', 'market_caps'):
        source = next((s for s in sources if s['config']['kind'] == kind), None)
        if source is None or not source['config']['model_allowed'] or source_status(source, now) != '갱신 정상':
            reasons.append(kind + ' 최신 자료·이용 권한 부족')
    probability = forecast.get('probability')
    if probability is None:
        reasons.append('검증된 예측 없음')
    return (None if reasons else probability), list(dict.fromkeys(reasons))
