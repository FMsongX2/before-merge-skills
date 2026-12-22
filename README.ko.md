# Before Merge Skills

[영어 README](README.md) · [예제 갤러리](https://fmsongx2.github.io/before-merge-skills/) · [개별 ZIP 받기](https://github.com/FMsongX2/before-merge-skills/releases/tag/v1.0.0) · [보안 정책](SECURITY.md)

Claude Code와 Codex에서 쓸 수 있는 **읽기 전용 스킬 13개**입니다. 각 폴더에 작업 절차, Python 검사기, 검토할 예제와 수정한 예제가 들어 있습니다. 검사기만 따로 쓰면 모델 API 키나 추가 패키지, 인터넷 연결이 필요 없습니다.

예를 들어 `주문자: {name}`을 `Orders for {user}`로 번역하면 JSON 문법 검사에는 통과해도 실제 호출자가 보내는 `name`을 표시하지 못할 수 있습니다. `i18n-parity`는 번역문 전체를 출력하지 않고 문제가 생긴 키와 변경 유형을 알려 줍니다.

## 설치 전 실행해 보기

Python 3.11 이상과 Git이 필요합니다. 먼저 [실행 코드](skills/i18n-parity/scripts/check.py)와 [스킬 지침](skills/i18n-parity/SKILL.md)을 검토하세요.

```sh
git clone --depth 1 --branch v1.0.0 https://github.com/FMsongX2/before-merge-skills.git
cd before-merge-skills
python3 -I -B -S tools/verify.py
python3 -I -B -S skills/i18n-parity/scripts/check.py --demo
```

`--demo`는 변경 4건을 발견하므로 종료 코드 **1**이 정상입니다. 다음 명령으로 수정한 예제를 확인할 수 있습니다.

```sh
python3 -I -B -S skills/i18n-parity/scripts/check.py --fixed --json
```

`--fixed` 대신 `en.json ko.json`처럼 기준 파일과 비교할 파일을 순서대로 넘기면 됩니다. 종료 코드 **0**은 지원 범위 안에서 발견한 항목이 없다는 뜻이고, **1**은 사람이 검토할 변화가 있다는 뜻입니다. **2**는 파일을 읽지 못했거나 입력 형식을 지원하지 않는 경우입니다. **0이 배포 승인이나 안전성 보증을 뜻하지는 않습니다.**

## 필요에 따라 고르기

| 작업 | 스킬 |
| --- | --- |
| 낯선 스킬 설치 전 권한 요청·숨은 문자·동봉한 코드 확인 | [skill-inspect](skills/skill-inspect/SKILL.md) |
| 기존 HTTP 요청이나 성공 응답의 호환성 검토 | [openapi-breaks](skills/openapi-breaks/SKILL.md) |
| Python 함수·생성자·메서드의 기존 호출 방식 확인 | [python-api-diff](skills/python-api-diff/SKILL.md) |
| 중첩 JSON의 키 누락·null·타입 변경 구별 | [json-shape](skills/json-shape/SKILL.md) |
| CSV 열 이동·빈칸·식별자 앞자리 0 손실 확인 | [csv-drift](skills/csv-drift/SKILL.md) |
| 환경변수 템플릿의 누락·중복·빈 값 확인 | [env-parity](skills/env-parity/SKILL.md) |
| 번역 키와 치환 변수 비교 | [i18n-parity](skills/i18n-parity/SKILL.md) |
| npm 의존성 역할·범위·설치 스크립트 변화 검토 | [dependency-diff](skills/dependency-diff/SKILL.md) |
| npm 패키지의 import·require·타입 진입점 확인 | [npm-exports](skills/npm-exports/SKILL.md) |
| JUnit 결과에서 사라진 테스트·새 실패·재시도 구별 | [junit-diff](skills/junit-diff/SKILL.md) |
| 반복 측정한 벤치마크의 시간 변화와 잡음 구별 | [benchmark-diff](skills/benchmark-diff/SKILL.md) |
| 프런트엔드 빌드 결과물의 크기와 예산 비교 | [bundle-budget](skills/bundle-budget/SKILL.md) |
| 사이트맵에서 사라지거나 이동한 경로 확인 | [sitemap-diff](skills/sitemap-diff/SKILL.md) |

## 하나만 설치하기

검토한 `skills/<이름>` 폴더 전체를 프로젝트의 `.claude/skills/` 또는 `.agents/skills/`에 복사하세요. 기존 폴더를 덮어쓰지 말고 새 세션에서 불러오세요. 아래 명령을 써도 됩니다. 설치 프로그램에는 네트워크와 Node.js 22.20 이상이 필요합니다.

```sh
npx skills@1.12.1 add FMsongX2/before-merge-skills@v1.0.0 --skill i18n-parity -a claude-code -a codex
```

Claude Code에서는 `/i18n-parity`, Codex에서는 `$i18n-parity`로 시작하세요. 전체 묶음을 플러그인으로 설치하려면 [호스트별 안내](README.md#install)를 참조하세요.

> $i18n-parity로 locales/en.json과 locales/ko.json을 비교해 줘. 호출할 때 넘기는 변수를 그대로 쓸 수 없는 메시지의 키와 이유만 알려 줘. 파일은 수정하지 마.

## 낯선 스킬을 검토할 때

대상 스킬을 먼저 설치하지 마세요. 에이전트가 자동으로 읽는 경로 밖에 압축을 풀고, **별도로 검토한 검사기**로 대상 폴더 하나를 지정하세요.

```sh
python3 -I -B -S skills/skill-inspect/scripts/check.py --json -- /path/to/candidate
```

검사기는 대상 파일을 텍스트로만 다룹니다. 숨은 항목이나 링크 등 건너뛴 자료는 따로 확인하세요. 해시 일치는 검토한 파일과 같다는 뜻일 뿐, 내용이 안전하다는 증명은 아닙니다. 검사기가 네트워크를 쓰지 않아도 에이전트에 전달한 결과는 외부 모델로 전송될 수 있습니다. 실제 비밀값과 개인정보는 입력하지 마세요.

오탐이나 누락은 [재현 예제와 함께 제보](https://github.com/FMsongX2/before-merge-skills/issues/new/choose)해 주세요. 보안 문제는 [비공개로 신고](https://github.com/FMsongX2/before-merge-skills/security/advisories/new)해 주세요. [MIT 라이선스](LICENSE).
