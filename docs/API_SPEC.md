# API 계약 초안

제품 경로는 `/api/v1`, 내부 제어 경로는 `/internal/v1`을 사용한다. JSON에서 UUID는 문자열, 시각은 RFC 3339 UTC. 인증 사용자나 장치의 권한에서 고객·프로젝트 범위를 검증한다. 목록은 안정 정렬 `(sort_key,id)`, 불투명 cursor, 기본 50·최대 200건을 사용한다.

| 메서드·경로 | 계약 |
|---|---|
| GET /healthz, /readyz | 생존 200, DB 접속 불가 시 준비 503. 비밀과 연결 문자열은 응답에서 제외 |
| GET/POST /api/v1/customers | 범위에 맞는 목록, 관리자 등록. POST는 201과 고객 UUID |
| GET/POST /api/v1/customers/{id}/projects | 프로젝트 목록·등록. 하위 `/projects/{id}/environments`, `/environments/{id}/services`, `/environments/{id}/assets`도 같은 규칙 |
| PUT /api/v1/services/{id}/assets/{asset_id} | 같은 고객·환경의 자산을 멱등 연결. 204 |
| POST /api/v1/customers/{id}/components | 패키지 식별자 등록, 중복 409 |
| GET /api/v1/assets/{id}/versions | 컴포넌트별 근거 및 판정. `?component_id=&type=&cursor=` 선택. 각 축에 missing/stale/current/conflicting 상태 포함 |
| POST /api/v1/assets/{id}/versions | 로컬 승인된 운영자 근거 등록. 종류, component_id, instance_key, raw_version, source, observed_at. 최초 201, 동일 관측 200 |
| GET /api/v1/assets/{id}/versions/history | 자산·컴포넌트·인스턴스·버전 종류 범위의 근거 이력. 최신 관측부터 페이지 조회 |
| POST /api/v1/inventory/snapshots | 온라인/수동 동일 envelope. 장치 또는 업로더 인증과 서명 검증. 최초 201, 동일 재전송 200, 동일 snapshot_id 및 상이 digest 409 |
| GET /api/v1/projects/{id}/risks | `kind,severity,status,environment_id,cursor` 필터. 출처·증거·이유 포함 |
| GET/PUT /api/v1/projects/{id}/contacts | GET은 행과 ETag. PUT은 `If-Match`로 전체 행을 원자 갱신. 누락 행은 연결 해제. 오래된 ETag는 412 |
| GET/POST /api/v1/projects/{id}/voc | 목록·등록. 등록에 제목, 요약, 출처 타입, 우선순위 |
| POST /api/v1/voc/{id}/proposals | 권한 검증된 제안 초안 작업 접수, 202. P2에서는 fake/정제된 fixture |
| POST /api/v1/{proposals 또는 releases}/{id}/approvals | 제안에는 개발 승인, 릴리스에는 대상 환경에 대한 배포 승인. 입력은 decision, subject_hash, reason. 승인자는 인증 주체 |
| POST /internal/v1/jobs | 승인된 명세 받기. idempotency key는 승인 ID와 명세 hash에 연결. 접수 202 및 job_id |
| GET /internal/v1/jobs/{id} | revision, 상태, 시도 요약, 가려진 오류 |
| POST /internal/v1/jobs/{id}/cancel | 취소 요청 접수 202. 완료된 작업은 409 |
| POST /internal/v1/job-events | 제품 API 이벤트 수신. event_id 고유·revision 확인. 순서 역전 시 상태 재조회 |

목록은 `{"items":[],"next_cursor":null}`, 오류는 `{"code":"scope_not_found","message":"...","request_id":"..."}`. 미인증 401, 접근 가능한 범위에서 역할 부족 403, 범위 외 리소스 404, 상태 충돌 409, 검증 실패 422, 크기 초과 413, 제한 초과 429를 사용한다.

담당자 PUT 예시는 `{"rows":[{"contact_id":"11111111-1111-4111-8111-111111111111","notify_email":true,"notify_slack":false}]}`. UI 임시 행 키는 API로 보내지 않는다. 켠 채널은 검증된 수신처가 필요하다. 중복 연락처와 다른 범위 ID를 거부한다.

스냅샷 envelope는 `schema_version`, `key_id`, `payload_b64`, `signature_b64`를 가진다. v1은 base64로 전달된 정확한 UTF-8 payload 바이트에 Ed25519를 적용한다. 서버가 SHA-256을 산출하며 서명 키의 고객·자산 권한을 payload와 비교한다. [합성 payload](../examples/snapshot-payload.json)는 서명 전 입력이다. payload 내부 필드의 개발 계약과 샘플은 P1에서 OpenAPI/JSON Schema 검증에 연결한다.

P1에서는 여섯 축을 자산 인스턴스 기준으로 조회한다. 서비스·아티팩트·표준 정책의 자동 연결 및 생태계별 범위 비교는 후속 분석 단계에서 구현한다. P1에서 설치·실행 두 근거가 모두 최신인 경우 정확한 값이 다른지 표시한다. 기본 최신 기준은 7일이다.
