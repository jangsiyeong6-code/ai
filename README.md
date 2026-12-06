# SignalScope AI 운영 웹사이트

Streamlit 공개 화면, PostgreSQL 영구 저장소, 독립 수집 작업으로 구성한 배포용 프로젝트다. 초기 시연에는 Google Trends에서 실제 내려받은 AMD·NVDA·TSLA 468행을 적재한다. 오래된 자료임을 표시하며 현재 예측 확률은 공개하지 않는다. 기존 연구용 패키지는 별도 `SignalScope` 폴더에 보관한다.

## 배포 구성

`render.yaml`은 무료 웹 서비스 1개와 무료 PostgreSQL 1개를 정의한다. 사용자 승인 범위는 무료 시연 배포다. 정기 수집 서비스와 유료 API는 생성하지 않는다. 무료 웹은 15분 미사용 시 중지될 수 있고 무료 DB는 생성 30일 후 만료되므로 지속 운영에는 전환이 필요하다. [Render 무료 서비스 조건](https://render.com/docs/free)

`deploy/render-production.yaml`에는 상시 웹 서비스, PostgreSQL, 매시 17분에 실행되는 수집 작업을 정의했다. 매시 실행은 작업 상태를 점검하는 주기다. 실제 외부 요청은 제공자별 승인 간격과 요청 한도를 통과한 경우에만 수행한다. 유료 구성의 실제 월액은 Render 계획 화면에서 확인한 뒤 적용한다. [Render 예약 작업](https://render.com/docs/cronjobs)

```mermaid
flowchart LR
    A[승인된 데이터 제공자] --> B[독립 예약 수집 작업]
    B --> C[(PostgreSQL)]
    B --> D[시점별 특징 보관과 검증]
    D --> C
    C --> E[읽기 전용 Streamlit 화면]
    E --> F[공개 웹 방문자]
```

## 실행

Python 3.12 환경에서 `pip install -r requirements.txt`로 설치한다. 서버 비밀 변수에 PostgreSQL 접속 문자열 `DATABASE_URL`과 읽기 전용 계정의 `DATABASE_READ_URL`을 넣는다. 접속 문자열과 API 키는 코드·Git·브라우저 화면에 넣지 않는다.

```text
python jobs.py --init --seed-demo
streamlit run webapp.py --server.address 0.0.0.0
python jobs.py
```

첫 명령은 스키마와 검증된 시연 자료를 중복 없이 적재한다. 두 번째는 조회 화면이다. 세 번째는 외부 스케줄러가 실행할 수집·특징 생성·예측 작업이다. 웹 조회는 수집을 유발하지 않는다. Docker 사용 시 `POSTGRES_PASSWORD`를 로컬 환경에 설정한 뒤 `docker compose up --build`로 실행하고 `docker compose --profile jobs run --rm collector`로 수집을 한 번 실행한다.

무료 시연은 `start.py`가 최초 적재 후 웹 프로세스에서 쓰기용 환경 변수를 제거하고 읽기 전용 SQL 세션을 사용한다. 운영 전환 시 별도 SELECT 전용 DB 사용자를 발급해 `DATABASE_READ_URL`에 적용한다. 무료 시연의 접속 계정 자체는 초기화 권한을 가지므로 운영 환경과 동일한 계정 분리는 아직 아니다.

## 자료와 이용 권한

`config/providers.json`에는 수집 허용, 공개 표시 허용, 모델 이용 허용을 별도로 기록한다. `approval_ref`에는 실제 승인 문서나 계약을 식별할 값을 적는다. 값 변경만으로 제공자 권한을 얻는 것은 아니다. 초기 설정에서 외부 자동 수집은 모두 꺼져 있다.

- Google Trends와 Reddit은 승인된 공급자가 전달하는 JSON 피드 또는 운영자 파일 적재를 지원한다. 공식 API의 미공개 엔드포인트를 추정하거나 비공식 수집으로 우회하지 않는다. API 승인 이후 해당 계약의 형식과 전달 경로를 연결해야 한다.
- 주가는 Alpha Vantage의 일별 조정종가 어댑터를 구현했다. `ALPHAVANTAGE_API_KEY`와 해당 API·공개 제공 권한이 필요하다. 기존 Yahoo 가격 CSV는 이 공개 웹 프로젝트에 포함하지 않았다.
- 뉴스는 NewsAPI의 승인된 운영 요금제에서 원문 URL·출처·공개 시각만 수집한다. `NEWSAPI_KEY`와 `NEWSAPI_PRODUCTION_PLAN=confirmed`가 필요하다. 전문과 이미지, 기사 제목은 저장하지 않는다. 현재 자동 AI 분류와 유료 LLM 호출은 비활성 상태다.
- 시가총액은 평가 시각과 공개 시각을 갖춘 승인 JSON 피드로 입력한다. 최신 시가총액을 과거에 소급 적용하지 않는다.

피드는 `<SOURCE_ID>_FEED_URL`, `<SOURCE_ID>_FEED_HOST`, 선택적으로 `<SOURCE_ID>_FEED_TOKEN`을 서버에 설정한다. 예를 들어 Google Trends의 접두사는 `GOOGLE_TRENDS`다. HTTPS·허용 호스트만 받고 리디렉션에 인증을 전달하지 않는다. 형식은 `FEED_CONTRACT.md`에 정의했다. 개별 API 계약에 따라 정한 호출 간격·보존 기간을 우선 적용한다.

## 예측 공개 기준

수집 시점이 보존된 검색·주가·시가총액이 필요하다. 검색의 현재 주와 직전 8주를 같은 척도로 확보하고, 급증 주 시작 전 5·20거래일 수익률과 거래량 비율을 계산한다. 다음 첫 거래일 종가가 지나면 해당 주의 신규 예측을 발행하지 않는다. 이후 5거래일의 종목 수익률에서 같은 구간 SPY 수익률을 차감한다.

모형은 결과가 확인된 이전 사례만 학습한다. 최소 52주·100건·3종목·양쪽 결과가 있어야 하며, 시계열 검증 100건·12주에서 Brier 점수가 과거 초과 비율 기준선보다 낮아야 공개한다. 규모별 모형은 해당 그룹 52주·100건·5종목을 요구하고 부족하면 공통 모형을 검증한다. 이는 프로젝트의 최소 운영 기준이며 예측 성공을 보증하는 통계적 기준은 아니다. 초기 자료로는 충족하지 못한다.

공개 시점에도 만료, 최신 자료, 이용 권한을 다시 확인한다. 조건 미달이면 숫자를 숨긴다. 소형·중형·대형주 구분 기준은 `policy.py`에 있으며 2.5억 달러 미만은 초소형주로 분리해 초기 예측에서 제외한다. [규모 기준 근거](https://syndication.finra.org/content/market-cap-explained)

## 검증 및 운영

```text
python -m unittest discover -s tests -v
```

로컬에서 수집 실패 보존, 재시도 간격, 승인 전 호출 차단, 잘못된 배치 원자성, 과거 버전 보존, 시간순 특징, 규모 경계, 확률 비공개 등 13개 검사를 통과했다. PostgreSQL 통합 검사는 전용 `TEST_DATABASE_URL`이 있어야 실행된다. GitHub Actions는 격리된 PostgreSQL 16을 시작해 이를 검사하도록 구성했다. 아직 원격 Actions 성공이나 실제 배포 완료를 확인한 상태는 아니다.

공개 화면은 운영 정보와 실측 자료를 보여준다. 운영자는 수집 실패 기록을 확인하고, PostgreSQL의 정기 백업·복원 시험과 만료 전 유료 전환을 관리해야 한다. 초기 데이터에 Reddit 개인 식별자나 게시물 본문은 없다. 승인된 집계 자료도 계약상 삭제 요구를 우선 적용해야 하며 현재 보존 기간 정리는 기본 안전장치다.

