# 데이터 모델

PK는 UUID, 시각은 UTC `timestamptz`를 사용한다. 테넌트 소유 테이블에 `customer_id`를 보관하고 `UNIQUE(customer_id,id)` 및 복합 FK로 테넌트 경계를 강제한다. 프로젝트·환경을 함께 참조하는 관계는 상위 경로도 FK 또는 서비스 트랜잭션에서 검증한다. PK·FK·상태·조회 조건을 정규 컬럼으로 두고 공급자별 원본 속성만 JSONB로 저장한다.

| 엔터티 | 주요 필드와 제약 |
|---|---|
| customer / membership | 고객 slug 고유, membership은 사용자·고객·역할 고유. 프로젝트 범위는 별도 grant로 보관 |
| project / environment / service | 고객→프로젝트→환경→서비스. 각 상위 범위 내 slug 고유. 환경은 유형·운영 중요도를 보관 |
| asset / service_asset | 환경 소속 자산의 asset_key 고유. 서비스와 자산은 환경 안에서 N:M. IP·호스트명은 변경 가능 속성 |
| component / installation | 컴포넌트는 고객 내 생태계·정규 패키지 식별자로 식별. installation은 자산·컴포넌트·instance_key 고유 |
| collector_identity / snapshot | 키 ID, 허용 환경·자산, 폐기 시각. 스냅샷은 인증된 송신자, 외부 snapshot_id, digest, 수집·저장 시각, 스키마, 부분 수집 오류. 고객과 snapshot_id 고유 |
| version_evidence | 종류, scope, component_id, 대상 installation/service/artifact, raw/normalized 값, 출처 URI 또는 파일 경로, source record, observed_at, confidence. 신규 관측은 append-only |
| risk_finding | CVE/EOS/compatibility, 판정·심각도·상태, 연결 증거, 출처 버전 및 평가 시각, fingerprint 고유. 예외 승인과 만료 별도 |
| advisory | 취약점 번호 고유, 같은 릴리스로 해결되는 관련 번호, 구성요소, 계열별 영향 범위, 영향 없는 계열, 조치 방법·임시 완화·출처. 공개 취약점 정보라 고객 소유가 아닌 공통 데이터 |
| agent_draft | 종류, 제목, 보고, 확인할 점, 등록 내용, 상태(pending/approved/rejected), 검토 의견·결과·시각. 여러 고객에 걸칠 수 있어 고객 역할은 읽을 수 없음 |
| watch_run | 점검 기간, 구성요소, 점검하지 않은 구성요소, 후보, 제출 번호, 오류, 보고. 오류가 있으면 다음 점검이 같은 기간을 다시 확인 |
| action | 대상 자산·컴포넌트·instance_key, 취약점 번호, 등록 당시 버전, 조치 버전, 담당자·예정일·상태, 적용 버전·작업자·작업 시각. 대상과 취약점 조합 고유, 종료 상태에만 closed_at |
| version_change | 변경 전후 버전, 사유, 작업자, 검증 결과, 연결된 조치와 version_evidence. append-only. 현재 버전은 별도로 저장하지 않고 최신 installed 근거에서 읽음 |
| contact / project_contact | 연락처와 검증된 이메일·Slack 식별자. 프로젝트 연결에 이메일·Slack 플래그와 행 버전 보관. 프로젝트+연락처 고유 |
| domain_event / notification_delivery | outbox payload와 상태. event_id+project_contact_id+channel 고유. 재시도 시 최신 유효 권한/수신 설정 확인 |
| voc / proposal | VOC 출처·우선순위·상태·변경 기록. 제안은 근거 참조·효과·리스크·수용 기준과 리뷰 결과. 원문 반출 범위는 권한 적용 |
| approval / release / deployment | 개발·배포 승인 대상 hash, 승인자, 유효 기간. release는 commit과 digest, deployment는 환경·결과·이전 성공 release와 롤백 연결 |
| job / attempt / audit_event | 별도 Orchestrator DB. job 명세 hash, revision/lease와 상태. attempt 번호 및 fencing token. audit는 행위자·동작·대상·요청 ID·결과·시각 |

## 버전 판정

| 종류 | 값의 근거 | 조회 대상 |
|---|---|---|
| installed | 패키지 DB 또는 승인된 바이너리 메타데이터 | 자산 설치 인스턴스 |
| running | 프로세스/서비스가 보고한 버전 | 실행 인스턴스 |
| declared | Git의 매니페스트와 리비전 | 서비스·컴포넌트 |
| resolved | 같은 리비전의 lockfile 또는 빌드 SBOM | 서비스·아티팩트 |
| deployed | 배포 기록과 검증된 아티팩트 매니페스트 | 환경·서비스·아티팩트 |
| standard | 승인된 표준 정책 버전 또는 범위 | 프로젝트/환경에 적용되는 정책 |

각 축의 최신 유효 근거와 이전 근거를 조회한다. 늦은 반입이 더 최근인 관측을 덮지 않도록 수집 시각과 내부 ID로 결정적으로 정렬한다. 실행과 설치, 선언과 해결, 배포와 표준의 비교는 같은 범위·제품과 연결 가능한 릴리스만 수행한다. 패키지 버전은 생태계 비교기를 사용하고, 범위 해석 실패·근거 부재·유효기간 초과·상충은 명시적으로 기록한다. 스냅샷 누락만으로 설치 제거를 추론하지 않는다.
