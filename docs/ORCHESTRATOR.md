# 독립 Orchestrator

제품 API가 승인된 명세를 전달하면 Orchestrator는 독립 DB에 저장하고 Worker를 할당한다. Git 발행과 배포에는 각각 별도 실행 주체를 둔다. Job 입력은 [예시](../examples/job.json)와 함께 스키마 검증한다. 저장소 경로·네트워크 정책·검증 명령은 서버가 관리하는 허용 목록에서 식별자로 해석한다. VOC와 제안 텍스트는 작업 참고 데이터로 전달한다.

## 상태와 복구

```text
queued → preparing → running → verifying → awaiting_review → completed
                       │          │              └→ rejected
                       └──────────┴→ retry_wait → queued
활성 상태 → cancel_requested → cancelled
활성 상태 → failed 또는 needs_reconciliation
```

- 접수 시 정규화된 명세 bytes의 hash와 승인 대상 hash를 비교한다. 승인에는 테넌트, 저장소, 기본 SHA, 작업 범위, 만료와 정책 버전을 묶는다. 승인 범위 밖 변경은 검토물로 격리한다.
- PostgreSQL 트랜잭션에서 행 잠금으로 claim하고 attempt 번호와 lease 만료, fencing token을 부여한다. heartbeat는 토큰이 일치할 때만 갱신한다. 상태 변경, 감사, outbox는 한 트랜잭션으로 처리하고 revision을 증가시킨다.
- 취소는 새 실행을 차단하고 프로세스 그룹 또는 컨테이너 종료를 확인한 뒤 기록한다. heartbeat 유실 시 이전 실행 종료 여부를 확인한다. 종료나 외부 변경 여부가 불확실하면 needs_reconciliation으로 보내 사람이 조정한다.
- 일시 오류에만 최초 포함 최대 3회, 30초·120초에 jitter를 더해 재시도하는 기준으로 시작한다. 새 시도는 새 실행 공간을 쓴다. 정책 위반·검증 실패·접근 거부는 검토 결과로 남긴다. Git 발행, 승인, 배포에 공통 자동 재시도를 적용하지 않는다. 외부 ID와 digest를 조회해 효과를 대조한다.
- 로그에는 job/attempt ID와 단계, 종료 코드, 마스킹된 오류를 남긴다. 완료·실패 시 제한된 검토 패치와 테스트 보고서를 보존한다. 보존이 필요한 작업 공간은 접근 통제 후 TTL을 적용한다. 청소는 등록된 자원 ID와 기준 경로를 검증한다.

## 실행 어댑터와 작업 공간

`prepare(spec) → execute(context) → normalize(events) → verify(outputs)`. 공통 결과는 outcome, exit_code, model/tool version, 변경 파일, 검증 요약, 마스킹된 로그 참조와 사용량을 담는다. 취소·타임아웃도 같은 계약으로 기록한다.

1. P3은 fake 어댑터로 로컬 합성 저장소의 승인 SHA에서 작업별 Git Worktree를 생성한다. 개인 PC 감독 검증은 [D-04](DECISIONS.md)를 따른다.
2. P4에서 작업별 컨테이너로 Worktree의 파일을 전달한다. 신뢰된 호스트가 원본 Worktree를 소유하고 Worker에는 해당 시도의 복사본만 제공한다. 공유 Git 메타데이터나 호스트의 Git 자격증명을 마운트하지 않는다. 검증된 patch를 호스트에서 적용할 때 허용 경로·기본 SHA·크기·바이너리·symlink 정책을 재검사한다.
3. Codex의 비대화형 실행과 구조화 이벤트를 먼저 통합하고, Claude Code의 프로그램 실행 결과를 동일 형식으로 변환한다. 각 CLI 권한 설정은 고정 버전 공식 문서와 테스트로 확인한다. 모델에 승인·배포 권한을 제공하지 않는다. 공급자 장애 시 다른 도구로 자동 전환하지 않고 대상 정책과 비용을 다시 확인한다.
4. 독립 검증 통과 후 전용 발행 계정이 검토 브랜치와 PR을 생성한다. 보호 브랜치 병합은 사람이 승인한다. Jenkins는 검토된 커밋으로 digest가 고정된 릴리스 아티팩트를 만든다.
5. 별도 배포 승인이 commit·artifact digest·대상 환경·만료에 묶인다. 배포기는 적용 직전 승인·권한·digest를 재검증하고 환경 단위 잠금으로 동시 배포를 제어한다. 실패 시 현재 상태를 확인하고 이전 성공 digest로 복구한다. 운영 롤백은 사전 승인된 범위 또는 새 승인으로 실행한다. DB 변경이 역호환되지 않으면 복구 계획에 따라 forward fix 또는 백업 복원 리허설 경로를 사용한다.
