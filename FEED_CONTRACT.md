# 승인 데이터 피드 형식

운영자만 설정하는 HTTPS JSON 문서다. JSON 최상위에 `schema_version: 1`과 `records` 배열을 둔다. 예제의 값은 형식 설명이며 실측 성과를 뜻하지 않는다. 빈 배열은 뉴스의 정상 무기사 응답 외에는 성공 수집으로 간주하지 않는다.

각 행은 `kind`, `symbol`, `period`, `observed_at`, `available_at`, `point_in_time`, `payload`를 갖는다. 시각은 UTC 오프셋 또는 Z가 포함된 ISO 8601이다. `observed_at`은 측정 구간 종료·가격 기준·기사 공개 시각, `available_at`은 해당 버전의 실제 확보 시각이다. 서버가 `retrieved_at`을 기록한다. 과거 값을 현재 다운로드했다면 이를 과거에 알았다고 기록할 수 없다.

| kind | period | payload 필수 필드 |
|---|---|---|
| trends | 일요일 YYYY-MM-DD | interest 0~100, scale_id, scale_type=index_0_100 |
| prices | 거래일 YYYY-MM-DD | adj_close 양수, volume 0 이상, price_type=adjusted_close |
| market_caps | 평가 기준일 | market_cap_usd 양수 |
| reddit | 일요일 YYYY-MM-DD | mentions 정수, sentiment -1~1 또는 0건일 때 null, coverage_complete=true |
| news | 원문 URL | url HTTPS, publisher, category 선택값 |

Trends의 동일 `scale_id`와 `available_at` 묶음에 최근 완료 주와 직전 8주가 있어야 특징을 만들 수 있다. 공식 API의 일관된 척도 값은 UI의 0~100 지수와 다를 수 있으므로 그대로 넣을 수 없다. 승인 API의 스케일 계약을 확인한 뒤 별도 변환 규칙과 기준 평균 하한을 검증해야 한다. 현재 어댑터는 공식 UI CSV와 같은 0~100 척도를 받는다.

`point_in_time=true`는 해당 버전을 그때 보관했다는 뜻이다. 시연용 2023~2025년 CSV는 사후 보관 자료이므로 false다. 운영 특징은 최초 발행 후 수정하지 않고, 결과는 5거래일이 실제로 지난 뒤 별도 테이블에 저장한다.

운영자 파일 적재 명령은 다음과 같다. 데이터 제공자 승인과 출처 설정을 먼저 완료해야 한다.

```text
python ingest.py --source google_trends --file approved-export.json
```

Google Trends·Reddit의 공식 승인 전에는 전달 URL을 임의의 비공식 수집 서비스로 대체하지 않는다. Reddit 피드에는 승인 범위의 집계만 전달하고, 게시물 본문·사용자 이름·개인별 식별자를 넣지 않는다.
