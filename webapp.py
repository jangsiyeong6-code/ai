"""Public Streamlit reader. No provider calls, uploads, API keys or training in requests."""
import pandas as pd
import plotly.express as px
import streamlit as st
from records import now_utc, utc
from policy import SIZES, source_status, public_probability
from storage import Store

st.set_page_config(page_title='SignalScope AI', page_icon='📊', layout='wide')
st.title('SignalScope AI')
st.write('검색 관심을 관찰하고, 검증된 자료가 쌓이면 다음 5거래일의 SPY 대비 성과를 예측합니다.')


@st.cache_data(ttl=60)
def read_public():
    store = Store.connect(readonly=True)
    try:
        sources = store.rows('SELECT * FROM sources ORDER BY id')
        allowed = {s['id'] for s in sources if s['config']['display_allowed']}
        observations = []
        for source in allowed:
            observations += store.rows('SELECT * FROM observations WHERE source_id=%s ORDER BY available_at DESC LIMIT 20000', (source,))
        forecasts = store.rows('SELECT p.*,f.symbol,f.cap_group,f.entry_date,f.exit_date FROM forecasts p JOIN feature_snapshots f ON f.id=p.snapshot_id ORDER BY p.issued_at DESC LIMIT 100')
        runs = store.rows('SELECT source_id,started_at,finished_at,status,requests,inserted,error_code FROM collection_runs ORDER BY started_at DESC LIMIT 30')
        return sources, observations, forecasts, runs
    finally:
        store.close()


def display_time(value):
    return utc(value).astimezone(__import__('zoneinfo').ZoneInfo('Asia/Seoul')).strftime('%Y-%m-%d %H:%M KST') if value else '아직 없음'


try:
    sources, observations, forecasts, runs = read_public()
except Exception:
    # Never disclose database hosts, passwords or stack traces to public visitors.
    st.error('저장소에 연결하지 못했습니다. 운영자가 연결 상태를 확인 중입니다.')
    st.info('자료를 확인할 수 없어 예측 확률을 표시하지 않습니다.')
    st.stop()

now = now_utc()
with st.sidebar:
    st.header('관찰 대상')
    symbols = sorted({symbol for source in sources for symbol in source['config']['symbols'] if symbol != 'SPY'})
    symbol = st.selectbox('종목', symbols or ['AMD', 'NVDA', 'TSLA'])
    size = st.selectbox('예측 규모', ['전체', *SIZES])
    if st.button('갱신 상태 다시 확인'):
        read_public.clear()
        st.rerun()
    st.caption('화면 조회 시각 ' + display_time(now))
    st.caption('조회는 데이터 수집을 실행하지 않습니다. 저장소 캐시는 최대 60초입니다.')

st.subheader('데이터 갱신 상태')
status_rows = [{'자료': s['config']['label'], '상태': source_status(s, now),
                '최종 성공 수집': display_time(s['last_success']),
                '최신 관측 기준': display_time(s['last_observation']),
                '마지막 시도': display_time(s['last_attempt']),
                '자동 수집': '설정됨' if s['config']['collection_enabled'] else '승인·연결 대기'} for s in sources]
st.dataframe(pd.DataFrame(status_rows), hide_index=True, width='stretch')

forecast_tab, trends_tab, evidence_tab, operation_tab = st.tabs(['미래 예측', '검색 관심', '주가·뉴스·심리', '운영 기록'])
with forecast_tab:
    st.subheader('다음 5거래일 SPY 초과 확률')
    selected = [f for f in forecasts if f['symbol'] == symbol and (size == '전체' or f['cap_group'] == size)]
    if not selected:
        st.info('예측 보류 · 최신 관측과 검증 표본이 부족합니다.')
        st.write('시점이 보존된 학습 자료, 최근 주가·검색 관심·시가총액, 시간순 검증 성적을 확보한 뒤 확률을 공개합니다.')
    else:
        current = selected[0]
        probability, reasons = public_probability(current, sources, now)
        if probability is None:
            st.info('예측 보류')
            for reason in reasons:
                st.write('• ' + reason)
        else:
            st.metric('SPY를 앞설 추정 확률', f'{probability:.1%}')
            st.write(f"{current['cap_group']} · {current['model_scope']} · {current['entry_date']} 종가 → {current['exit_date']} 종가")
        st.caption('예측 생성 ' + display_time(current['issued_at']) + ' · 유효 시각 ' + display_time(current['expires_at']))
    st.caption('소형주 2.5억~20억 달러 미만 · 중형주 20억~100억 달러 미만 · 대형주 100억 달러 이상')
    st.caption('규모별 표본 52주·100건·5종목 미달 시 공통 모형을 검증합니다. 전체 모형도 요건을 충족하지 못하면 확률을 숨깁니다.')
    st.write('현재 기본 예측은 가격·거래량·검색 특징을 사용합니다. 뉴스 AI와 Reddit을 포함한 모형은 별도 권한 및 검증 후 활성화합니다.')

with trends_tab:
    selected = [r for r in observations if r['kind'] == 'trends' and r['symbol'] == symbol]
    if selected:
        latest = {}
        for row in sorted(selected, key=lambda r: utc(r['available_at'])):
            latest[row['period']] = row
        frame = pd.DataFrame([{'주 시작일': k, '관심 지수': r['payload']['interest'],
                               '수집 시각': display_time(r['retrieved_at'])} for k, r in sorted(latest.items())])
        st.plotly_chart(px.line(frame, x='주 시작일', y='관심 지수', title=symbol + ' stock · 미국 웹 검색'), width='stretch')
        st.caption('Data source: Google Trends · 최종 수집 ' + display_time(max(utc(r['retrieved_at']) for r in selected)))
        if any(not r['point_in_time'] for r in selected):
            st.info('실측 보관 자료입니다. 과거 지수를 나중에 수집한 자료는 운영 예측 학습에 사용하지 않습니다.')
        st.link_button('Google Trends 출처', 'https://trends.google.com/trends/')
        st.dataframe(frame.tail(12), hide_index=True)
    else:
        st.info('검색 자료가 아직 없습니다.')

with evidence_tab:
    for kind, label in [('prices', '주가'), ('news', '뉴스'), ('reddit', 'Reddit')]:
        st.subheader(label)
        selected = [r for r in observations if r['kind'] == kind and r['symbol'] == symbol]
        if not selected:
            st.info('공개 이용 권한을 확인한 데이터가 아직 없습니다.')
        else:
            st.caption('최종 갱신 ' + display_time(max(utc(r['retrieved_at']) for r in selected)))
            if kind == 'news':
                for row in selected[:10]:
                    st.link_button('원문 · ' + str(row['payload'].get('publisher') or '출처'), row['payload']['url'])
                    st.caption('공개 ' + display_time(row['observed_at']) + ' · 수집 ' + display_time(row['retrieved_at']))
            else:
                st.dataframe(pd.DataFrame([{'기준': r['period'], **r['payload'], '갱신': display_time(r['retrieved_at'])} for r in selected[:30]]), hide_index=True)
    st.caption('접근할 수 없는 자료는 0으로 대체하지 않습니다. 뉴스 원문과 Reddit 게시물 본문은 저장·재배포하지 않습니다.')

with operation_tab:
    st.caption('운영 기록 조회 ' + display_time(now))
    if runs:
        st.dataframe(pd.DataFrame(runs), hide_index=True)
    else:
        st.info('자동 수집 실행 기록이 아직 없습니다. 초기 실측 자료 적재와 정기 수집은 구분해 표시합니다.')
    st.write('데이터베이스에 수집 시도·실패·원자료 버전과 예측 시각을 보존합니다. 수집 실패 시 마지막 정상 자료를 유지하고 상태를 갱신합니다.')
    for source in sources:
        st.link_button(source['config']['label'] + ' 이용 조건', source['config']['license_url'])
