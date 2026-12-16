# UniCARE 개발 착수 패키지

고객사별 기술환경과 버전 근거를 관리하고, 운영 리스크와 VOC를 추적하며, 승인된 개선을 개발·검증·배포로 연결한다.

**첫 진입점**은 [DEVELOPMENT_INSTRUCTIONS.md](DEVELOPMENT_INSTRUCTIONS.md)다. Codex는 [AGENTS.md](AGENTS.md)를 읽고, Claude Code는 [CLAUDE.md](CLAUDE.md)를 통해 같은 지침을 읽는다. 이 패키지에는 설계 계약, 로컬 PostgreSQL 설정, 합성 입력 예시, 패키지 검증 스크립트가 들어 있다. P0–P4 로컬 개발 및 리허설 흐름을 검증했다. 개발 지시서의 단계별 로컬 확인 절차를 따른다.

| 확인할 내용 | 문서 |
|---|---|
| 개발 기준과 현황 | [개발설계서](docs/UniCARE_개발설계서.md) · [개발지시서](docs/UniCARE_개발지시서.md) · [개발 상태](docs/DEVELOPMENT_STATUS.md) |
| 범위와 우선순위 | [전략](docs/STRATEGY.md) · [요구사항](docs/REQUIREMENTS.md) · [개발 계획](docs/DEVELOPMENT_PLAN.md) |
| 기술과 합의 | [아키텍처](docs/ARCHITECTURE.md) · [업무 흐름도와 구현 현황](docs/WORKFLOWS.md) · [기술스택](docs/TECH_STACK.md) · [결정 기록](docs/DECISIONS.md) |
| 구현 계약 | [데이터 모델](docs/DATA_MODEL.md) · [API](docs/API_SPEC.md) · [Orchestrator](docs/ORCHESTRATOR.md) |
| 검증 기준 | [보안](docs/SECURITY.md) · [테스트 계획](docs/TEST_PLAN.md) |
| 운영 | [백업과 PC 이관](docs/BACKUP_AND_MIGRATION.md) |

초기 개발은 합성 데이터로 진행한다. 초기 서비스 운영 방식과 기존 Library 문서 대조 상태는 [결정 기록](docs/DECISIONS.md)에서 확인한다.
