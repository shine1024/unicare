# UniCARE 개발설계서

**v0.2 · 2026-12-12 · 내부 개발 기준안**  
Solution Lifecycle & Security Management Platform  
프로젝트/저장소/로컬 루트: `unicare` | 제품명: `UniCARE`

이 문서는 기존 v0.1 개발설계 및 계획서 11페이지와 이후 기술스택·메뉴·자율개발 논의를 통합한 기준안이다. 기존 Codex 작업의 소스나 실행 이력을 복구한 문서는 아니다. **확정**은 사용자와 논의한 방향, **설계안**은 구현을 위한 권장 기본값, **미결**은 착수 후 검증 또는 승인할 사항을 뜻한다. 동반 문서 `UniCARE_개발지시서.md`를 함께 사용한다.

## 1. 사업 배경과 목표

- 고객사마다 JDK, Tomcat, Jenkins, OS, DB, 외부 라이브러리 및 개발·배포 환경이 달라 신규 취약점 발생 시 수작업으로 대상과 버전을 확인해야 한다. VPN, MFA, 원격 접속, 폐쇄망 등의 제약도 존재한다.
- 기존 Technical Upgrade 사업(JDK, Tomcat, 자사 패키지 업그레이드)을 지원한다. 표준 Tomcat 기반 자사 솔루션을 우선 대상으로 하고, 고객사 소유 상용 WAS 및 외부 연동 라이브러리는 제약·변경 권한·호환성 검토 대상으로 분리한다.
- 최근 무상 JDK 패치와 기존 유지보수 정책을 변경하지 않는다. 보안 구독, 선제 영향 분석, 진단 보고서, 업그레이드 패키지, AI 기능 구독 등은 사업 검증 후보이며 가격·유료 범위·고객 수요는 미확정이다. 내부 운영 효율과 데이터 자산화를 먼저 검증한 후 파일럿 및 사업화를 검토한다.
- 기술환경을 지속적으로 자산화하고 CVE/EOS/호환성/표준 이탈을 사전 식별하여 담당자에게 전달하고 대응을 추적한다.
- VOC 및 자체 운영 이슈를 통해 AI가 승인된 개발·테스트·유지보수를 수행한다. 독립 Orchestrator를 실증하고 향후 UniWORKS, UniFLOW 등 다른 프로젝트로 확장한다.

성공 지표(목표값은 파일럿 후 확정): 수집 최신성·커버리지, 영향 후보 판정 정확도, 취약점 대응 소요시간, 알림 실패율, 수동 조사 공수, VOC 처리 리드타임, 승인·검증 증적 완전성, AI 작업 성공률 및 비용.

## 2. 시스템 범위와 아키텍처

```mermaid
flowchart TD
  A[Windows/Linux 수집 Agent] --> I[수집 API / 파일 검증]
  B[수동 Collector / 폐쇄망 파일] --> I
  C[본사 Git / 고객사 Git / CI / Artifact Scanner] --> I
  I --> P[UniCARE Platform / PostgreSQL]
  V[NVD / OSV / 제조사 공지] --> E[Analysis Engine]
  P <--> E
  E --> N[Notification / Email / Slack]
  E --> T[Actions / Reports]
  U[사용자 VOC / 자체 개선 후보] --> P
  P -->|승인된 작업 계약| O[독립 Agent Orchestrator]
  O --> Q[Queue / Scheduler]
  Q --> W[AI Worker / Docker + Git Worktree]
  W --> G[Forgejo PR / CI 검증]
  G --> R[관리자 배포 승인]
  R --> J[Jenkins 배포 / 검증 / 롤백]
  J --> P
```

| 모듈 | 책임 | 경계 |
|---|---|---|
| Platform | 화면·업무 API, 고객사/자산/담당자, VOC, 승인, 보고서 | 개발 작업을 직접 실행하지 않음 |
| 수집 Agent | 상주형 주기 수집 및 자동 전송 | 읽기 전용, 고객사 승인 환경 |
| Collector | 실행형 수집, API 또는 파일 출력 | 읽기 전용, 폐쇄망 지원 |
| Repository/Artifact Scanner | 소스 선언·해결 의존성, 빌드/배포 메타데이터 | 원본 소스/바이너리 중앙 반입 금지 기본 |
| Analysis Engine | 정규화, CVE/EOS/표준/호환성 판정 후보 | 자동 패치 금지 |
| Notification | 수신 정책, 메일/Slack, 발송 이력 | 승인된 연락처 및 채널만 |
| Orchestrator | 독립 작업 계약·큐·상태·정책·검증·CI 연계 | Platform 장애와 분리, 직접 운영 접근 금지 |
| AI Worker | Codex/Claude Code 실행, 테스트, PR 산출 | 작업별 격리, 승인된 저장소만 |

초기에는 Platform 내부 모듈을 모듈러 모놀리스로 구현하고 Orchestrator는 별도 프로세스/서비스 및 DB 권한 경계로 분리한다. 불필요한 마이크로서비스는 만들지 않는다. 운영 서버, 고객사 수집 영역, AI 개발 실행 영역은 분리한다. 초기 개발은 개인 PC에서도 가능하나 무인 실행은 전용 Worker 서버를 권장한다. 고객사 자동 패치·원격 제어는 초기 범위 밖이다.

## 3. 관리 단위 및 데이터 모델

고객사 → 프로젝트(제품/구축 단위) → 서비스(WEB/MOBILE/API/BATCH 등)와 환경(LOCAL/DEV/QA/PRD/DR)의 조합 → 연결된 자산. 서비스·환경은 프로젝트 내 확장 가능. 서버·PC·저장소·빌드 시스템은 독립 자산으로 등록하고 N:M 연결하여 공유 자산 중복 등록을 방지한다.

| 엔티티(논리명) | 주요 속성/관계 |
|---|---|
| customer, project | 고객사 코드/명, 프로젝트 코드/제품/상태, customer_id |
| service, environment, deployment_scope | 프로젝트 FK, 서비스 유형/패키지, 환경 코드, 서비스·환경 조합 유일 |
| asset, asset_binding | 유형 SERVER/LOCAL_PC/REPOSITORY/CI/ARTIFACT 등, 소유권, 제어 범위, 식별자, scope N:M |
| component, component_version | 공급사/제품/에코시스템/purl/CPE, 원본·정규화 버전, 출처 |
| snapshot, observation | 수집기/자산/시각/스키마/해시/상태, 관측 종류·값·근거·신뢰도, 이전 스냅샷 |
| repository, build, artifact, deployment | HQ/CUSTOMER 구분, 브랜치·커밋, 빌드 번호/JDK, 산출물 SHA-256, 배포 환경/시각 |
| dependency_edge | 상위·하위 컴포넌트, 직접/간접, 스코프, 빌드/커밋 연결 |
| baseline, lifecycle_rule, compatibility_rule | 적용 범위, 권장/허용 버전, 지원 종료, 규칙 근거 및 유효 기간 |
| advisory, advisory_alias, affected_range | CVE/OSV/제조사 ID, 별칭, CVSS/출처, 수정·철회 시각, 버전 조건 |
| finding, finding_review, exception | 영향 후보, 자산/환경/관측 연결, 근거, 판정·검토자, 예외 만료 |
| user, role, project_member, notification_policy | 프로젝트 담당자 역할·활성·메일/Slack 독립 설정, 이벤트 정책 |
| notification_outbox, delivery | 이벤트/대상/채널/중복키, 시도/오류/성공 시각 |
| action, action_history | 조치 담당자/기한/계획/결과/재검증/상태 |
| voc, voc_revision, approval | 요청 원천/내용/분류/수용 기준, 불변 리비전, 승인 종류/판정/근거 |
| job, job_attempt, job_event, evidence | 승인 ID/대상 저장소/기준 커밋, 실행 정책/상태, 시도/로그/테스트/PR |
| release, deployment_event, audit_event | 승인된 커밋·산출물 해시, 배포·롤백 이력, 행위자/시각/변경 대상 |

설계 기본값: UUID PK, UTC 타임스탬프, FK/유일 제약, 페이지네이션, 이력 불변, 비활성화/논리삭제 정책. 프로젝트 코드 유일 범위 및 자산 식별키는 P0에서 확정. 주요 검색 속성은 정규 컬럼, 수집 원본의 허용된 가변 속성만 JSONB. JSONB 인덱스는 실제 조회 패턴에 맞춰 추가한다. 공유 자산을 통해 권한 밖 프로젝트 정보가 노출되지 않도록 조회 경계를 검사한다.

### 버전 관측 기준

| 유형 | 의미 |
|---|---|
| Declared | pom.xml, package.json 등 선언 버전 |
| Resolved | 실제 해석된 직접·간접 의존성 버전 |
| Installed | 서버/PC에 설치된 버전 |
| Running | 실제 프로세스가 사용하는 버전·실행 경로 |
| Deployed | 실제 배포 산출물에 포함된 버전 |
| Baseline | 사내 표준 또는 고객사 승인 기준 |

Built는 기존 v0.1의 빌드 결과 관측 개념으로 별도 build/artifact 메타데이터에 유지한다. 설치 JDK가 여러 개일 수 있고 Tomcat/Jenkins가 각각 다른 JDK를 사용할 수 있다. 미수집·부분수집·오래된 관측은 정상이나 비영향으로 간주하지 않는다.

## 4. 수집 및 현행화 설계

| 대상 | 수집 내용 |
|---|---|
| Windows/Linux 서버 | OS, 승인된 호스트 식별·IP, CPU/메모리, JDK/Tomcat/Jenkins/DB 등 설치·실행 버전, 자사 패키지 버전 |
| 로컬 개발 PC | JDK/Tomcat/Jenkins(존재 시), Maven/Gradle/Node/Python, 프로젝트별 런타임 설정 |
| 본사 Git | 승인된 읽기 권한, 저장소/브랜치/커밋, Maven/Gradle/npm manifest/lockfile 및 외부 JAR 메타데이터 |
| 고객사 Git | 직접 접근 허용 시 연동, 불가 시 고객사 내부 Collector/Scanner 결과만 반입 |
| CI 및 산출물 | Jenkins 실행 JDK/버전/빌드 번호, 승인된 플러그인 범위, WAR/JAR/모바일 앱 메타데이터 및 SBOM |

Agent와 Collector는 동일 Go 수집 코어 및 버전이 명시된 JSON 계약을 사용한다. Agent는 상주 서비스, 예약/변경 감지, HTTPS 전송, 실패 시 제한적 백오프 및 로컬 임시 큐; Collector는 명시적 실행, API 전송 또는 오프라인 파일 출력/관리자 업로드. 수집 주기, 보존 기간, 파일 크기, 재시도 한도는 설정값으로 두고 운영 검증 후 확정한다.

수집 계약 예시(실제 데이터 아님):

```json
{
  "schema_version": "1.0", "snapshot_id": "demo-snapshot-001",
  "asset_id": "demo-asset-001", "collector_version": "0.1.0",
  "mode": "collector", "observed_at": "2026-12-12T12:00:00Z",
  "status": "partial",
  "observations": [{"component": "jdk", "vendor": "example", "kind": "running", "version_raw": "17.0.1", "evidence": "process-runtime", "confidence": "observed"}],
  "errors": [{"code": "PERMISSION_DENIED", "target": "jenkins"}]
}
```

수집 API는 인증·자산 매핑·스키마·크기·허용 필드·중복키/해시를 검증하고 원자적으로 저장한다. 동일 snapshot 재전송은 중복 저장하지 않고 동일 ID에 다른 해시는 충돌로 처리한다. 폐쇄망 파일은 승인된 반입 절차와 무결성 검증을 적용한다. 수집기 버전/마지막 성공/실패/최신성을 표시한다. 전체 환경변수, 명령행 비밀값, 비밀번호, 고객 업무 데이터, 원본 소스/바이너리 수집은 금지한다. 빌드 명령 실행이 필요한 분석은 승인된 격리 환경에서만 한다.

## 5. 분석 및 조치

- NVD, OSV, 제조사 공지의 원본 식별자·별칭·수정/철회·출처·수집 시각을 보존한다. NVD API 키는 서버 비밀 설정으로 관리하고 제공자 제한/페이지네이션/증분 갱신/백오프를 준수한다.
- purl/CPE/공급사·제품·에코시스템 및 버전 규칙을 사용한다. JDK 공급사별 버전, Maven/npm 버전 규칙, 백포트, 런타임·배포 여부를 고려한다. 단순 문자열 비교나 CVSS만으로 영향 확정하지 않는다.
- 상태: POTENTIAL → UNDER_REVIEW → AFFECTED / NOT_AFFECTED / UNKNOWN. 예외 사유·근거·검토자·만료일을 저장하고, 신규 관측/공지 변경/정책 변경 시 재분석한다. 실제 영향 판정은 담당자 검토를 거친다.
- EOS/EOL은 제조사·제품·지원 계약별 공식 정책을 출처와 함께 관리하고 미확인/예정/종료/예외를 구분한다. 호환성은 JDK↔WAS↔프레임워크↔외부 라이브러리 등의 검증된 규칙 및 제약을 관리하며 미검증을 호환으로 표시하지 않는다.
- Technical Upgrade 후보: 노후화, 지원 종료, 표준 이탈, 호환성 위험을 근거로 제안한다. 고객사 변경 권한 및 계약 범위를 표시한다.
- Actions: 접수 → 검토 → 계획 → 진행 → 재검증 → 완료/보류. 조치 전후 관측, 담당자, 기한, 증적, 예외 및 보고서 연결. 고객사 서버에 자동으로 패치하지 않는다.

예: 신규 JDK CVE 수집 → 공급사·버전 범위 매칭 → 실제 Tomcat/Jenkins JDK 비교 → 영향 가능 고객사/프로젝트/환경 식별 → 담당자 알림 → 검토 및 조치 → 재수집 → 검증·종료.

## 6. 담당자 및 알림

프로젝트별 담당자 행 추가/삭제, 사용자 선택, 역할(정/부/관리 등 확장 가능), 활성 여부, Email/Slack 독립 체크박스. 인원 수와 역할을 고정하지 않는다. 행 변경은 감사 기록을 남기고 비활성 담당자에게는 발송하지 않는다. 수신자 주소/Slack ID는 사용자 관리에서 검증한다.

이벤트 후보: 신규 CVE 영향 가능, EOS 임박/종료, 기술환경 변경, 수집 실패/오래된 데이터. 사용자별 체크와 이벤트 정책을 모두 만족할 때만 발송. 미등록 담당자 및 채널 실패는 관리자 화면에 표시한다. 이벤트·finding·프로젝트·수신자·채널·의미 있는 버전 변경을 기준으로 중복 방지하고 재시도/재알림 정책을 구분한다. DB outbox 및 멱등 발송 기록을 사용하며 외부 발송의 완전한 exactly-once는 가정하지 않는다.

알림 예시: `[UniCARE] JDK 신규 취약점 영향 가능 / 고객사·프로젝트·PRD / 관측 버전 / CVE / 검토 링크`. 민감 데이터는 알림 본문에 포함하지 않는다.

## 7. 메뉴 및 화면 설계 (14개)

| 영역 | 메뉴 | 주요 화면 및 동작 |
|---|---|---|
| Overview | Dashboard | 프로젝트·위험도·EOS·수집 최신성·미조치·AI 작업 KPI, 필터, 상세 이동 |
| Technology | Projects | 고객사/프로젝트 CRUD, 서비스·환경, 자산 매핑, 담당자 동적 행, 비교, 위험·조치 탭 |
| Technology | Assets | 서버/PC/Git/CI/산출물 목록·상세, Agent 등록·상태, Collector 업로드, 수집 이력 |
| Technology | Components | 구성요소·버전·의존성·관측 유형, 프로젝트 역추적, 원본/정규화 값 |
| Technology | Vulnerabilities | CVE/공지 목록, 심각도/상태 필터, 영향 고객사·환경, 판정 근거 및 검토 |
| Technology | Lifecycle | EOS/EOL 일정, 표준 버전, 예외, 업그레이드 후보 |
| Technology | Compatibility | 환경 간 비교, 호환성 규칙·검증 상태·외부 제약 |
| Technology | Actions | 조치 목록, 담당자/기한/상태, 재검증, 이력 |
| Technology | Reports | 고객사별 기술환경/보안/업그레이드 보고서, 권한 있는 내보내기 |
| AI Development | VOC | 사용자/관리자/AI 개선 후보 등록, 분류·유사 요청·분석·처리 상태 |
| AI Development | Agent Studio | 에이전트/Worker 설정, 작업 큐, 상태·로그·diff·테스트·비용, 취소/재시도 |
| AI Development | Approvals | 개발/배포 승인·반려·보완, 승인 대상 리비전/커밋/증적 확인 |
| AI Development | Releases | 릴리즈 노트, 커밋/산출물, 배포 상태·헬스체크·롤백 이력 |
| Administration | Settings | 사용자·역할·프로젝트 권한, 수집/알림/기준 정책, 외부 연동 및 감사 |

화면 기본: 로그인 기반 SPA, 좌측 그룹 메뉴, 목록 검색/필터/정렬/페이지네이션, 상세·등록·수정, 빈 상태/오류/로딩, 접근성, 권한에 따른 버튼 노출 및 서버 검증. 프로젝트 상세 탭: 기본정보 / 서비스·환경 / 기술환경 비교 / 형상관리·자산 / 담당자 / 위험·조치. WEB과 MOBILE은 서로 다른 기술 항목을 표시한다. 미구현 메뉴는 명확히 표시하고 가짜 데이터로 운영 기능을 가장하지 않는다.

## 8. VOC 및 AI 자율 개선

사용자 직접 등록, 관리자의 의견 취합 등록, 시스템 자체 개선 후보를 동일 흐름으로 관리한다. VOC 필드: 제목, 설명, 목적/기대 결과, 유형(신규/개선/오류/성능/보안 등), 우선순위, 출처, 첨부(민감정보 제한), 등록자, 영향 범위, 수용 기준, 테스트 계획.

```mermaid
flowchart TD
  A[VOC / 자체 문제 탐지] --> B[AI 읽기 전용 분석]
  B --> C{개발 승인}
  C -->|반려| X[사유 기록]
  C -->|보완| B
  C -->|승인| D[Orchestrator 작업 생성]
  D --> E[격리 개발 및 테스트]
  E -->|실패| F[제한적 재작업 / 관리자 확인]
  F --> E
  E -->|성공| G[PR 및 독립 검증]
  G --> H{배포 승인}
  H -->|보완/반려| F
  H -->|승인| I[CI/CD 배포]
  I --> J[헬스체크 / 릴리즈 / VOC 완료]
  I -->|실패| K[승인된 롤백 절차]
```

AI 역할: Planning(요건·중복·수용 기준), Architecture(영향도), Development(구현), QA(테스트), Review(품질·보안), Release(배포 준비), Maintenance(오류/성능/취약점/테스트 실패/반복 VOC에서 후보 발굴). 초기 단일 에이전트 순차 수행, 이후 필요 시 다중 에이전트. 검증과 사람의 승인은 모델과 독립적으로 통제한다. 자체 개선도 동일 승인 절차를 적용한다.

## 9. 독립 Agent Orchestrator 상세 설계

| 구성 | 책임 |
|---|---|
| Control API | 승인 계약 검증, 작업 생성·조회·취소·재시도 |
| Scheduler/Queue | 우선순위·동시성·프로젝트 충돌 제어, lease/heartbeat, 시간 초과 |
| Worker/Runner | 작업별 Worktree·브랜치·Docker 환경 생성, AI CLI/SDK 실행, 정리 |
| Provider Adapter | Codex 우선, Claude Code 추가; 공통 입력/출력·취소·이벤트·증적 계약 |
| Policy/Secrets | 허용 저장소/명령/네트워크, 단기 최소 권한 인증, 비용·시간·자원 제한 |
| Verification/PR | 자동 빌드·테스트·정적 분석·diff 검사, PR 생성, 보호 브랜치 정책 |
| Release Bridge | 승인 커밋/산출물 검증, Jenkins 요청, 결과·헬스체크·롤백 기록 |

작업 계약: job_id, project_id, approval_id, approved_revision/hash, repo_ref, base_commit, scope, acceptance_criteria, test_plan, provider, policy_id, max_runtime, max_attempts, budget_limit, correlation_id. 승인 검증은 서버에서 수행하고 모델 출력에 의존하지 않는다. 상태: QUEUED → RUNNING → VERIFYING → PR_READY → RELEASE_APPROVAL → DEPLOYING → SUCCEEDED. FAILED/CANCELLED/TIMED_OUT/REJECTED/ROLLED_BACK 분기 및 재시도는 새 attempt로 기록한다. 워커 재시작 시 lease 만료·복구·중복 실행 방지. 승인된 요구사항 변경 시 개발 재승인, 승인 커밋/산출물 변경 시 검증·배포 재승인.

Docker와 Git Worktree를 함께 사용한다. Worktree는 소스/브랜치 분리이지 보안 경계가 아니다. Docker는 의존성·프로세스·파일 접근·리소스 제한 및 재현성에 유리하나 완전한 보안 격리는 아니다. non-root, 제한된 mount, read-only 기본 파일시스템, CPU/메모리/시간 제한, 제한 네트워크, host Docker socket 미노출, 운영/고객사 자격증명 미제공. 필요한 경우 별도 VM/전용 서버를 추가한다. 컨테이너 생성 권한은 신뢰된 실행 제어 계층에만 부여한다.

Codex/Claude Code의 실제 비대화형 실행·인증·라이선스·요금·샌드박스 옵션은 공식 문서와 실증 후 확정한다. 사용자 개인 세션이나 인증 파일을 무단 복사하지 않는다. 모델 출력/로그/VOC/저장소 파일은 신뢰하지 않는 입력으로 취급한다. 임의 명령, 외부 전송, 권한 확대, 승인 우회 금지. 자동 PR은 작업 브랜치에 한정하고 운영 배포는 관리자 승인 및 CI/CD만 허용한다.

## 10. 기술스택 선정 및 사유

| 영역 | 선정 | 사유 / 대안·도입 조건 |
|---|---|---|
| Frontend | React + TypeScript + Vite | 로그인 업무 SPA, SSR/SEO 필요 낮음, API 분리; Next.js 불필요한 서버 계층 회피 |
| UI | Tailwind CSS + shadcn/ui | 소스 기반 컴포넌트 재사용·일관성·AI 수정 용이; 접근성 검증 필요 |
| Table | TanStack Table | 필터·정렬·페이지네이션 제어, 서버 사이드 조회 연계 |
| Backend | Python + FastAPI | AI SDK/분석 생태계, 타입 기반 검증/OpenAPI, API 개발 생산성; Spring Boot/NestJS도 가능하나 언어·연계 비용 고려 |
| DB | PostgreSQL | 정형 관계와 JSONB/GIN, 확장성; MariaDB도 가능하나 가변 관측 데이터와 검색 기능 기준 선택. 성능 벤치마크 미수행 |
| ORM/Migration | SQLAlchemy + Alembic | 명시적 데이터 모델·트랜잭션·스키마 이력 |
| Agent/Collector | Go | Windows/Linux 배포, 단일 실행 파일 구성 용이, 공통 코어; OS별 수집 검증 필요. Python/Rust 대안 |
| Orchestrator | Python + FastAPI | AI 도구 연동 및 프로세스 제어, 독립 API; 초기 자체 상태기계, 필요 시 워크플로 엔진 검토 |
| Queue | Redis + Celery | 비동기 작업/병렬/재시도; 초기 단일 작업은 DB 기반 상태 및 단일 Worker 가능, 다중 실행 시 도입. DB가 상태 원장 |
| AI Engine | Codex 우선, Claude Code 어댑터 | 도구 교체 및 공통 계약, AGENTS.md 공통 지침 |
| Workspace | Git Worktree | 작업별 소스·브랜치 분리, 병렬 작업 충돌 최소화 |
| Isolation | Docker | 작업별 실행환경 격리·재현성·자원 통제·정리; Worktree만으로 부족한 실행 경계 보완 |
| Infrastructure | Docker Compose | 로컬/검증 서비스 표준화 및 재현성; 운영 Platform 컨테이너화 여부는 별도 결정 |
| SCM/CI | Git + Forgejo / Jenkins | 기존 사내 형상관리·CI/CD 활용, 보호 브랜치·승인 배포 |
| Test | Vitest, Pytest, Playwright, Go Test | 단위·통합·E2E·수집기 테스트 |
| Vector | pgvector (선택) | 향후 VOC 유사도/검색, 초기에는 일반 텍스트 검색으로 시작 |

추가 권장 기본값(설계안): Pydantic, ESLint/Prettier, Ruff, Go fmt/vet, npm lockfile, Python 잠금 파일, go.mod/go.sum. 구체 버전은 P0에서 지원 중인 안정 버전 및 호환성 확인 후 고정한다. Docker 이미지는 태그와 가능하면 digest 고정, latest 사용 금지. 비밀정보는 .env.example에 이름만 기재한다.

## 11. API 및 연동 계약 초안

API prefix `/api/v1`; JSON/OpenAPI, UTC, 인증·프로젝트 권한, 오류 코드/메시지/request_id, 페이지네이션, 변경 감사, 멱등키. 아래는 논리 초안이며 P0에서 실제 계약을 확정한다.

| Method / Path | 기능 및 통제 |
|---|---|
| GET/POST /customers, /projects | 목록/등록, 프로젝트 범위 검증 |
| GET/PATCH /projects/{id} | 상세/수정, 동시 수정 버전 검증 |
| GET/PUT /projects/{id}/members | 담당자 행·채널 설정, 감사 |
| GET/POST /assets, /assets/{id}/bindings | 자산/공유 매핑 |
| POST /observations, /observations/import | 수집 인증, 스키마·해시·멱등 검증 |
| GET /components, /snapshots | 관측/버전/최신성 조회 |
| GET /vulnerabilities, /findings | 취약점/영향 후보 및 근거 |
| POST /findings/{id}/reviews | 사람 판정 및 예외 기록 |
| GET/POST /actions, /reports | 조치/보고서, 권한 범위 |
| GET/POST /vocs, /vocs/{id}/revisions | VOC 등록·수정 리비전 |
| POST /approvals | 승인 종류·대상 해시·판정·사유, 승인 권한 검증 |
| POST /orchestrator/v1/jobs | 서비스 간 인증, 유효 개발 승인 확인, 멱등 생성 |
| GET /orchestrator/v1/jobs/{id} | 상태/증적/이벤트 |
| POST /orchestrator/v1/jobs/{id}/cancel, /retry | 권한·상태·재시도 한도 검사 |
| POST /releases/{id}/deploy | 유효 배포 승인 및 커밋/산출물 일치 검증 |

외부 연동은 어댑터로 분리: NVD/OSV/제조사, Forgejo/Git, Jenkins, Email(SMTP 등), Slack, AI Provider. 테스트 환경에서는 mock/fixture 사용, 실연동은 별도 승인과 자격증명 필요. API 오류·재시도·중복·부분 실패를 명시적으로 처리한다.

## 12. 보안·운영·품질

- 역할 기반 권한: 관리자, 프로젝트 관리/담당, 조회, VOC 등록, 개발 승인, 배포 승인, 수집기 서비스 계정, Worker 서비스 계정. 역할 조합·승인자 분리 정책은 P0에서 확정. 서버 측 객체 수준 권한 검증 필수.
- 고객사 데이터 분리, TLS, 최소 권한, 비밀 저장소, 토큰 만료·회수, 로그 마스킹, 업로드 검증·크기 제한, 백업·복원 테스트, 감사 기록. 운영 로그와 AI 로그 보존 정책은 별도 확정.
- 수집·분석·알림·작업·배포별 상태 및 correlation ID, 오류·재시도·최신성·실패 원인 노출. 모니터링/알림은 운영 요구에 맞춰 확장한다.
- AI Worker는 고객사 환경, 운영 DB, 운영 서버에 접근하지 않는다. 운영 비밀과 고객 데이터를 AI 모델로 전달하지 않는다. 테스트용 합성 데이터 사용. 보호 브랜치 직접 push 금지.
- 배포 전 백업, DB 마이그레이션 호환성, 검증된 산출물, 헬스체크 및 롤백 계획을 확인한다. DB 변경은 무조건 역마이그레이션 가능한 것으로 가정하지 않는다.

## 13. 개발 단계 및 완료 기준

| Phase | 범위 | 완료 기준 |
|---|---|---|
| P0 기반 | 루트 구조, 공통 지침, 버전 고정, Compose, DB/인증/권한, CI, 수집 계약 | 로컬 기동, migration, health, 테스트, 승인 규칙 검증 |
| P1 Orchestrator MVP | 독립 API, 단일 Worker, Docker+Worktree, Codex 어댑터, 작업 계약/로그 | 승인된 합성 작업으로 테스트·PR 준비, 미승인/취소/실패 차단 검증 |
| P2 Inventory | Projects/Assets/Components, 서비스·환경, 담당자 동적 행 | 공유 자산, 설치/실행 차이, 채널 설정 및 권한 테스트 |
| P3 수집 | Go Collector, 오프라인 업로드, Agent, Git/CI/Artifact Scanner | Windows/Linux 샘플 수집, 중복·부분 실패, HQ/CUSTOMER 구분 |
| P4 분석/대응 | CVE, EOS/표준, 호환성, 알림, Actions/Reports | 영향 후보→담당자→조치→재검증, 중복 방지 |
| P5 VOC/승인 | VOC·AI 분석·개발 승인·배포 승인, Orchestrator 연결 | 승인 리비전 고정, 반려/보완, PR·테스트·승인 추적 |
| P6 자율 유지보수 | 다중 Worker, 자체 이슈 발굴, 릴리즈/롤백, Claude 어댑터 | 승인된 VOC 한 건 전체 흐름, 격리·재시도·복구 검증 |
| P7 파일럿/사업 검증 | 내부 운영, 승인된 고객사 시범, 비용·가치 측정 | 수집 허용 범위·운영성·구매 의사·공수 및 비용 확인 |

P1은 제품 개발에 조기 활용하기 위한 실증이며 P5 이전에 운영 배포 권한을 부여하지 않는다. 실제 일정·인력·비용은 미확정이다.

## 14. 테스트 시나리오

| ID | 시나리오 / 기대 결과 |
|---|---|
| T01 | JDK 8/17 설치, Tomcat은 8 실행: Installed/Running 분리 및 올바른 후보 식별 |
| T02 | Jenkins 실행 JDK와 빌드 JDK 차이, 소스/빌드/배포 차이 표시 |
| T03 | 공유 서버를 두 프로젝트에 연결, 권한 밖 프로젝트 노출 차단 |
| T04 | 담당자 행 추가/삭제, 이메일만/Slack만/둘 다/둘 다 해제 검증 |
| T05 | 폐쇄망 Collector 파일 반입, 잘못된 스키마/해시/자산 매핑 거부 |
| T06 | 동일 스냅샷 재전송, 부분 수집, 오래된 관측, 수집 실패 표시 |
| T07 | 영향/비영향/판단 불가, 공급사 차이, 공지 철회 및 재분석 |
| T08 | 동일 finding 반복 알림 방지, 실패 재시도, 담당자 미등록 표시 |
| T09 | EOS 미확인·상용 WAS·외부 라이브러리 예외/제약 표시 |
| T10 | 개발 승인 없는 job 거부, 요구사항 변경 시 재승인 |
| T11 | Worker 격리, 고객사/운영 접근 차단, 로그 비밀 마스킹 |
| T12 | Worker 중단/timeout/취소/재시도, 중복 실행 방지 |
| T13 | PR 커밋 변경 시 검증/배포 승인 무효화, 승인 없는 배포 거부 |
| T14 | 배포 실패/헬스체크 실패 및 승인된 롤백 절차 검증 |
| T15 | AI 자체 제안 및 사용자 VOC 동일 승인 흐름, Codex/Claude 공통 지침 |

## 15. 프로젝트 구조 및 공통 지침

```text
unicare/
  README.md
  AGENTS.md
  CLAUDE.md
  docs/
    UniCARE_개발설계서.md
    UniCARE_개발지시서.md
    DECISIONS.md
    DEVELOPMENT_STATUS.md
  platform/frontend/
  platform/backend/
  agent/
  collector/
  packages/collection-core/
  orchestrator/
  infrastructure/
  tests/
```

폴더 구조는 논리 권장안이며 Go 공통 모듈 위치 및 Python 패키지 경계는 P0에서 확정한다. AGENTS.md를 공통 개발 원칙의 단일 원본으로 관리하고 CLAUDE.md는 `@AGENTS.md` 참조 및 Claude 전용 실행 주의사항만 둔다. README에는 실행·테스트·복구 방법을 유지한다. DECISIONS에는 선택/대안/사유/상태/날짜, DEVELOPMENT_STATUS에는 완료/진행/미결/검증 명령·결과를 기록한다. Git에 문서와 코드 이력을 함께 보존한다.

## 16. 공식 참고 문서 및 미결 사항

아래는 구현 시 확인할 공식 문서 또는 프로젝트 공식 저장소 링크다. 이 문서에서 최신 버전이나 실행 옵션을 실시간 검증하지 않았으므로 P0에서 재확인한다.

- React https://react.dev/ · Vite https://vite.dev/guide/ · TypeScript https://www.typescriptlang.org/docs/ · Tailwind https://tailwindcss.com/docs · shadcn/ui https://ui.shadcn.com/docs · TanStack Table https://tanstack.com/table/latest/docs
- FastAPI https://fastapi.tiangolo.com/ · PostgreSQL JSON https://www.postgresql.org/docs/current/datatype-json.html · SQLAlchemy https://docs.sqlalchemy.org/ · Alembic https://alembic.sqlalchemy.org/ · Go https://go.dev/doc/
- Redis https://redis.io/docs/ · Celery https://docs.celeryq.dev/ · Docker https://docs.docker.com/ · Git Worktree https://git-scm.com/docs/git-worktree · Forgejo https://forgejo.org/docs/ · Jenkins https://www.jenkins.io/doc/
- NVD https://nvd.nist.gov/developers/vulnerabilities · OSV https://google.github.io/osv.dev/ · CycloneDX https://cyclonedx.org/specification/overview/ · Package URL https://github.com/package-url/purl-spec
- Codex https://developers.openai.com/codex/ · Claude Code https://code.claude.com/docs/ · pgvector https://github.com/pgvector/pgvector

미결: 구체 버전·개발 일정/인력/예산, 인증(사내 SSO 여부), DB/서버 사양, 운영 배치·백업/보존 정책, 고객사별 수집 허용 범위, Slack/메일·Git·Jenkins 실제 연동, AI CLI 인증/비용/실행 제한, 상용 WAS 지원 범위, 호환성 규칙 데이터 출처, 파일럿 및 유료 상품 정책. 결정 전에는 합성 데이터와 mock을 사용한다.
