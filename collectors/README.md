# UniCARE 수집기

서버의 OS와 JDK·Tomcat·Jenkins 버전을 파일에서 읽어 서명된 결과 파일을 만든다. 프로그램을 실행하지 않고 파일만 읽는다. 설치가 필요 없는 실행 파일 하나다. Windows와 Linux를 지원한다.

## 처음 한 번 (서버마다)

1. 실행 파일과 `collector.conf`를 서버의 폴더 하나(예: `C:\UniCARE`, `/opt/unicare`)에 복사한다.
2. 서명 키를 만든다.
   ```
   collector keygen --key collector.key --public collector.pub
   ```
   `collector.key`는 서버에 두고, `collector.pub`만 가져와 UniCARE에 등록한다(현재는 관리자가 `register_local_key`로 등록).
3. `collector.conf`에 환경 ID, 키 이름, JDK·Tomcat·Jenkins 설치 경로를 적는다.

## 실행 (최초 등록, 패치 작업 후)

```
collector scan --config collector.conf --dry-run   # 결과만 확인
collector scan --config collector.conf             # out 폴더에 결과 파일 저장
```

`out` 폴더의 `unicare-날짜-시각.json`을 가져와 UniCARE 자산·수집 화면에서 올린다. 경로가 틀리면 버전을 추측하지 않고 "파일이 없습니다"로 알려준다. Windows에서는 `collector.exe`로 실행한다.

## 다시 빌드

`scripts/build-collector.sh` (Docker만 있으면 된다. 결과는 `dist/collector`)
