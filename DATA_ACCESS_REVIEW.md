# 데이터 접근과 공개 운영 비용 검토

확인일은 2026년 12월 6일이다. 아래에서 확인된 것은 제공자의 공개 문서다. 이 프로젝트 명의의 개별 API 계약이나 재배포 허가는 아직 확보하지 않았다. 무료 시연은 출처를 표시한 실제 Google Trends 보관 자료만 공개하고 예측을 보류한다.

| 제공자 | 접근 및 비용 확인 | 공개 운영 적용 |
|---|---|---|
| Google Trends | 공식 API는 제한된 알파 신청형이다. 공개 페이지에서 일반 요금·쿼터를 확정할 수 없다. UI CSV 내보내기와 출처 표기를 통한 재사용 안내가 있다. | 승인된 CSV 468행만 시연. API 자동 수집은 승인·할당량·스케일 계약 확인 후 활성화 |
| Reddit | 학술 연구는 RFR이 유일한 승인 경로라고 안내한다. 모델 학습은 명시적 동의가 필요하다. 무료·유료 여부는 사용 방식과 계약에 달려 있다. | 승인 집계 피드 구조만 구현. 수집·공개·모델 이용 모두 비활성 |
| Alpha Vantage | 일반 무료 한도는 25요청/일이며 검증된 교육·오픈소스 프로젝트에 별도 혜택이 안내되어 있다. 일별 조정종가 API는 Premium이다. 일반 약관은 개인적 비상업 이용을 기본으로 한다. | 유료 API 키가 있다고 공개 재배포가 자동 허용되는 것으로 보지 않음. 공개 표시·파생 예측 권한 서면 확인 필요 |
| NewsAPI | 무료 Developer는 개발 환경 전용이며 운영·스테이징에 사용할 수 없다. Business 표시 가격은 월 449달러, 25만 요청 포함이다. | 초기 결제·호출 없음. 운영 요금제와 원 출판사 권한 확인 후 URL·출처 중심으로 연결 |
| 기업 IR·SEC | SEC는 JSON 데이터 API와 RSS 경로를 제공하며 전체 요청을 초당 10회 이내로 제한한다. | 뉴스의 대체 근거 후보. 개별 IR·기사의 재사용 조건과 식별 가능한 User-Agent 확인 후 별도 연결 |

가격은 미국 달러 기준이며 세금·환율·개별 계약에 따라 실제 비용이 달라진다. NewsAPI의 유료 구독 역시 기사 저작권을 포괄적으로 양도하지 않는다. 전문·이미지 재배포와 AI 전송은 별도 범위로 검토한다. 현재 웹사이트는 기사 원문이나 Reddit 게시물로 LLM API를 호출하지 않는다.

## 서버 비용

무료 시연은 Render 웹 1개와 PostgreSQL 1개이며 유료 cron을 생성하지 않는다. 무료 웹은 15분 유휴 시 중지되고 DB는 30일 후 만료된다. 지속 운영 구성은 상시 웹·유료 DB·cron으로 전환해야 한다. Render cron은 작업당 월 최소 1달러이며 실행 시간에 따라 과금된다. 웹·DB의 정확한 합계는 계정의 배포 계획 화면에서 확인해야 한다. 외부 API 비용은 별도다.

## 호출량과 장애 처리

승인 후의 초기 설정은 Trends 주 1회, Reddit 주 1회, 주가 24시간마다 최대 4요청, 뉴스 6시간마다 최대 3요청이다. 이는 프로젝트의 보수적인 기본값이며 제공자 승인을 의미하지 않는다. 사용 계약의 더 낮은 한도를 적용한다. 429 응답은 다음 허용 시각을 늦추고, 승인 부족·빈 응답·잘못된 시각·부분 기사 수집은 정상 갱신으로 표시하지 않는다. 요청 수가 설정 예산을 넘으면 추가 호출을 중단한다.

## 근거

- [Google Trends API 알파](https://developers.google.com/search/apis/trends)
- [Google Trends 내보내기와 출처 표기](https://support.google.com/trends/answer/4365538?hl=en)
- [Reddit 데이터 접근 정책](https://support.reddithelp.com/hc/en-us/articles/14945211791892-Developer-Platform-Accessing-Reddit-Data)
- [Alpha Vantage 지원과 한도](https://www.alphavantage.co/support/), [API 문서](https://www.alphavantage.co/documentation/), [이용 약관](https://www.alphavantage.co/terms_of_service/)
- [NewsAPI 요금](https://newsapi.org/pricing), [이용 약관](https://newsapi.org/terms)
- [SEC 개발자 자료](https://www.sec.gov/about/developer-resources)
- [Render 무료 구성 한계](https://render.com/docs/free), [cron 비용과 실행](https://render.com/docs/cronjobs)
