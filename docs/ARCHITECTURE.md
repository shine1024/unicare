# 아키텍처

이 문서는 설계 기준을 설명한다. 실제로 연결된 경로와 파일럿 전 남은 작업은 [업무 흐름도와 구현 현황](WORKFLOWS.md)에서 확인한다.

```mermaid
flowchart LR
  UI[React 운영 UI] --> API[FastAPI 제품 API]
  AG[Go 상주 Agent] --> API
  CL[Go 오프라인 Collector] --> UP[담당자 반입]
  UP --> API
  API --> DB[(제품 PostgreSQL)]
  API -. 승인된 작업 명세 .-> OR[독립 Python Orchestrator]
  OR --> OD[(Orchestrator PostgreSQL)]
  OR --> WR[작업별 Worktree와 격리 Worker]
  WR -. 검토용 변경 .-> FG[Forgejo 본사 Git]
  FG --> CI[Jenkins 빌드 및 검증]
  CI -. 승인된 릴리스 .-> ST[가짜 배포 대상부터 검증]
```

- `apps/web`은 테이블·상세 화면과 담당자 폼을 담당한다. 사용자 동작은 제품 API로 전달한다.
- `apps/api`는 테넌트, 인벤토리, 분석, 담당자, VOC, 제품 승인을 소유한다. 알림 outbox는 원본 이벤트와 같은 트랜잭션에 넣는다.
- `collectors`의 Go 관측기는 공통 패키지를 사용한다. Agent는 서비스 관리자 아래 설치하는 상주 바이너리, Collector는 단발성 바이너리다. 각 Probe는 지원 범위·권한·실패를 명시한다. 시작은 합성 Probe, 파일럿에서는 Linux/Windows 검증 후 확대한다.
- `orchestrator`는 별도 프로세스·DB 사용자와 데이터베이스로 실행한다. 제품 API는 승인된 불변 명세를 outbox로 전달하고, Orchestrator는 검증한 작업을 저장한 후 정규화 상태 이벤트를 반환한다. 양방향 상태 이벤트는 서명 또는 서비스 인증, 이벤트 ID 중복 제거와 revision으로 처리한다.
- `infra`는 격리 Worker와 Forgejo/Jenkins 연계를 단계적으로 담는다. 본사 Git이 제품 원본이다. 고객사 Git에는 계약상 허용된 릴리스 매니페스트나 승인된 고객 설정만 반입한다. 별도 복제 경로, 자격증명, 허용 조직과 브랜치 정책을 적용한다.
- 초기 Compose 예시는 로컬 DB만 띄운다. 서비스 운영 및 Worker 실행 방식은 [D-02~04](DECISIONS.md)를 적용한다.
