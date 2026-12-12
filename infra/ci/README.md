# Forgejo/Jenkins 로컬 검증

본사 제품 저장소는 Forgejo의 별도 조직에 둔다. 고객사 예시 Git은 다른 조직과 자격증명을 사용한다. 제품 브랜치 `main`에서 직접 푸시와 강제 푸시를 차단하고, 독립 검토자와 Jenkins 검증 결과를 요구한다. 실제 배포 대상은 구성에 포함하지 않는다. [Forgejo 관리자 문서](https://forgejo.org/docs/latest/) · [Jenkinsfile](https://www.jenkins.io/doc/book/pipeline/jenkinsfile/)

- Jenkins의 `unicare-local` 테스트 노드에는 Python 3.13, Node 24 LTS, Go 1.26, Git을 준비한다. 저장소 읽기 전용 자격증명으로 PR을 검증한다.
- DB 단계의 두 Jenkins 자격증명에는 실행마다 새로 준비된 합성 PostgreSQL DB URL을 각각 넣는다. 테스트 노드의 DB는 제품 운영·고객사 DB와 분리한다.
- `main`에서 `unicare-source.tar.gz`와 SHA-256 및 Git SHA가 담긴 `release.json`을 보존한다. 배포 검증은 합성 소형 아티팩트와 fake 대상에서 실행한다.
- 제품 PR 승인은 Forgejo에서 처리한다. 배포 리허설 승인은 UniCARE의 별도 릴리스 검토자 계정이 처리한다.
