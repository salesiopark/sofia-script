# 표준 모듈 `bit`과 `file`

- 날짜: 2026-12-01
- 결과: **둘 다 가져와 쓰는 표준 모듈로 넣었다**(`import bit`, `import file`). 규칙: [표준함수모듈.md](../표준함수모듈.md) 8.2, 8.3. 명세 7.3의 목록에도 더했다.
- 관련: [언어에-빠진-기능.md](언어에-빠진-기능.md)(그때 `bit`은 Arduino 단계로, `file`은 도구 호스트 후보로 미뤘다), [숫자-int와-real-나누기.md](숫자-int와-real-나누기.md)(`num` 하나를 지키고 비트 연산은 함수로), [픽셀-게임-플랫폼.md](픽셀-게임-플랫폼.md)(스프라이트 단계에 앞서)

## 요청

> 스프라이트를 만들기 전에 파일입출력을 하는 file 모듈과 비트연산을 하는 bit모듈을 먼저 만들어야할 것 같은데. import해서 사용하는 것으로

## 사용자가 고른 것 (셋 다 권장안)

| 물은 것 | 고른 것 | 다른 선택지 |
|---|---|---|
| `bit`의 정수 범위 | 32비트 부호 없음(0~4294967295). 범위 밖·음수·소수는 오류 | ±2⁵³, 음수는 2의 보수 |
| `file`이 닿는 곳 | 프로젝트 폴더 안만. 경로는 `here()`와 같은 규칙 | 절대 경로와 `..`까지 어디든 |
| `file`이 다루는 것 | 글(UTF-8)과 바이트(0~255 숫자 리스트) 둘 다 | 글만 |

## 정한 것

- `bit`: `band`, `bor`, `bxor`(인자 둘 이상), `bnot`, `shl`, `shr`, `test`. 이름이 `and`가 아니라 `band`인 것은 `and`·`or`·`not`이 예약어이기 때문이다(Lua 5.2의 `bit32`와 같은 이름).
- `file`: `read`, `write`, `append`, `readBytes`, `writeBytes`, `exists`, `isDir`, `remove`(파일과 빈 폴더), `list`(이름만. 처음에는 폴더 이름 끝에 `/`를 붙였으나 검토 뒤 뺐다, 아래), `makeDir`(중간 폴더까지).
- 오류의 모양은 `cannot read 'a.txt': no such file`처럼 "무엇을, 왜"다. 미리 확인할 수 있게 `exists`가 있다(표준함수 6.1: `pcall`보다 미리 확인).
- 글은 바이트 그대로 읽고 쓴다(줄 끝을 바꾸지 않는다).
- 쓰려는 폴더가 없으면 오류이고, 고치는 법을 알려 준다(`make it with file.makeDir('save')`). 저절로 만들지 않는다: 경로를 잘못 쓴 것을 조용히 받아들이지 않으려는 것이다.
- C 구현의 프로젝트 폴더는 실행기가 시작한 현재 폴더다(명세 10.3: 뿌리는 호스트가 정한다). VS Code와 `pixel.py`는 프로젝트 폴더에서 시작한다. 작은 기기용으로 `file`을 뺀 빌드(`SF_NO_FILE`)가 있다.
- 숨은 한계: 폴더 안의 바로가기(심볼릭 링크, Windows의 접합 지점)를 따라가면 프로젝트 밖으로 나갈 수 있다. 경로 문자열의 규칙만으로는 막지 못한다. 남이 만든 프로젝트 폴더를 받을 때는 이 점을 안다(검토 뒤 사용자 문서에도 적었다, 아래).

## 구현과 시험

| 곳 | 파일 |
|---|---|
| 기준 구현 (AST, 바이트코드가 함께 씀) | `0-AST-interpreter/sofia/sbit.py`, `sfile.py`, `herepath.py`(메시지에 함수 이름) |
| C | `2-c/src/sf_bit.c`, `sf_file.c`(Windows는 넓은 문자 파일 함수로 한글 이름), `sf_lib.c`, `sfconf.h`(`SF_NO_FILE`) |
| 시험 | `0-AST-interpreter/regression_modules.py`(처음 8개, 검토 뒤 14개, 세 구현에서 같음을 확인한 결과), `2-c/tests/build_options.py`(`SF_NO_FILE` 빌드), `2-c/tests/vm_diff.py`(실행마다 빈 폴더에서, 검토 뒤 시험의 데이터 파일을 넣어서) |

## 검토와 반영 (같은 날, Codex·agy)

사용자가 "file, bit모듈구현을 codex와 agy에게 검사를 받아줘", 이어서 "검토 결과 반영해줘"라고 했다. `bit`은 두 검토 모두 세 구현이 같고 C도 안전하다고 보았다. 지적은 `file`에 몰렸다. 재현한 것: `NUL`을 Python은 빈 파일로 읽고 C는 거부함, `Com1`의 `exists`가 Python과 C에서 갈림, `DATA.TXT`·`data.txt.`·`data.txt `가 모두 있다고 나옴, `data.txt:hidden`에 숨은 스트림이 써짐, `'a/C:x'`를 Python이 다른 드라이브의 경로로 이음(`ntpath.join`).

| 지적 | 반영 |
|---|---|
| 경로 중간의 드라이브(`a/C:x`), 숨은 스트림(`a.txt:x`), 장치 이름(`NUL`, `aux.txt`), 끝의 점·공백(`a.txt.`) (둘 다 높음) | 경로 규칙에 더했다: `:*?"<>|`·제어 글자, `.`이나 공백으로 끝나는 부분, 장치 이름을 **모든 운영체제에서** 거부한다(명세 7.3.2). `here`, `file`, 호스트 자원 경로가 같은 검사를 쓴다. 모듈 파일 이름(`.sfc`의 `file_ok`)은 모양만 본다: 모듈 이름은 언어의 이름이라 `import aux`가 Linux에서 되는 것을 깨지 않는다 |
| 사용자 문서가 "밖의 파일을 읽거나 지울 수 없다"고 단정함 (높음) | 표준함수모듈 8.3에 "프로젝트 폴더는 믿는 폴더다"를 적었다: 링크·접합 지점·하드 링크·마운트는 따라가고, `file`은 울타리가 아니며, 가둬 돌리려면 `SF_NO_FILE`이나 운영체제의 격리 |
| Windows C가 링크를 따라가지 않음(링크를 읽으면 빈 글, 깨진 링크가 있음) (agy, 높음) | C도 따라간다: 재분석 지점이면 `CreateFileW` + `GetFileInformationByHandle`로 가리키는 것의 속성을 본다. 깨진 링크는 없는 파일(Python의 `os.path.exists`와 같다) |
| C `file.list`가 메모리 부족 때 폴더 핸들을 흘림, `dir_open`이 `GetLastError`를 `free` 뒤에 읽음, 실패 원인과 상관없이 `permission denied` (중간~높음) | 폴더를 열기 전에 뿌리를 잡고, 오류 코드는 해제 전에 저장하고, 원인대로 메시지를 낸다(`win_errno`, Python의 대응과 같게) |
| C가 폴더를 끝까지 읽지 못해도 일부 목록을 돌려줌, 짝 없는 UTF-16 이름을 U+FFFD로 바꿈 (중간) | 끝과 오류를 나눠 오류는 `cannot list …`로 알린다. `WC_ERR_INVALID_CHARS`로 UTF-8이 아닌 이름은 Python처럼 뺀다 |
| C가 미리 잰 크기까지만 읽음(읽는 동안 커지는 파일, 크기 0인 특수 파일) (중간) | 연 파일을 끝까지 읽어 자기 버퍼(호스트 할당자)에 담고, 닫은 뒤 `sf_protect` 안에서 문자열·리스트를 만든다. 버퍼는 어느 길로 나가든 푼다 |
| `sf_file.c`가 `malloc`을 직접 씀(호스트 할당자와 메모리 부족 시험을 비켜 감, 메모리 부족이 `false`·`no such file`로 바뀜) (agy, 중간) | 경로 변환도 호스트 할당자로 하고, 모자라면 아무것도 열기 전에 `not enough memory`를 던진다. 파일 프로그램을 `vm_diff.EXTRA`에 넣어 `test_load`(메모리 부족을 할당마다)도 거친다. `test_load`는 빈 임시 폴더에서 돈다 |
| `SF_NO_FILE`이어도 파일 헤더가 필요함 (중간) | `sfconf.h`를 먼저 읽고 시스템 헤더를 `!SF_NO_FILE` 안에 두었다 |
| POSIX `remove`가 UTF-8 아닌 이름만 든 폴더를 빈 폴더로 봄 (agy) | 비었는지는 운영체제가 정한다: `rmdir`의 `ENOTEMPTY`·`EEXIST`를 `the folder is not empty`로. Python도 `listdir` 없이 같게 |
| `list()`가 준 `'save/'`를 다른 함수에 넘기면 오류 (agy: `/`를 빼자, Codex: 두고 문서에) | **뺐다**(제 권장, 사용자가 반영을 맡김). 폴더인지는 `isDir` 하나로 본다. 결과를 그대로 다음 호출에 넘길 수 있다(설계철학 1: 한 가지 일에 한 가지 방법) |
| 쓰려는 곳의 중간이 파일이면 "makeDir로 만들라"는 안내가 틀림 | `cannot write 'a/b': 'a' is a file` |
| `makeDir`·`remove`가 다른 프로그램과 겹칠 때 `refused`로 뭉개짐 | `makeDir`는 만들기에 실패해도 그 사이 폴더가 생겼으면 성공, `remove`는 위와 같다 |
| `bit.test(1, -1)`의 메시지가 `must be 0 or more`로 갈림 (agy, 낮음) | `must be from 0 to 31 (got -1)` 하나로 |
| 정렬이 삽입 정렬, `fs_open`이 `errno`를 `free` 뒤에 믿음, `ERROR_SHARING_VIOLATION`이 `refused` (낮음) | `qsort`, `errno` 저장, `permission denied`(Python과 같다) |
| 시험 공백: vm_diff의 라이브러리 사례가 빈 폴더라 둘 다 `no such file`로 "같음", 한글 이름·경로 이름 시험 없음, 검토용 `tri.py`가 폴더를 같이 씀 | `sfc_diff.collect`가 프로그램 옆의 데이터 파일을 기록하고 vm_diff가 실행 폴더에 넣는다. 회귀 사례 6개를 더했다(경로 이름, 컴파일 때의 here, 폴더, 한글 이름, 큰 파일, `bit.test` 범위). 검토용 비교 도구는 구현마다 새 폴더, `.sfc`는 밖에 |
| 문서의 어긋남("`os`가 유일한 바깥 세계 모듈", "파일·시스템 접근은 없다", 목록에 `bit`·`file` 빠짐, 오류 표) | 표준함수모듈 1·8·9, 명세 4줄·7.3·7.3.2·8.4·9·10.3·부록 B를 고쳤다. 대소문자는 운영체제를 따른다고 적었다. BOM은 글자로 남고, 쓰기는 그 자리에서 새로 쓰며, 큰 파일은 메모리를 많이 쓴다는 것도 |

남긴 것:

- **링크를 막는 일**: 실제 경로가 프로젝트 안인지 보려면 세 구현에 플랫폼마다 코드가 꽤 는다(Python `realpath`, POSIX `openat`+`O_NOFOLLOW`, Windows `GetFinalPathNameByHandleW`). 믿는 폴더라는 전제를 문서에 두고 미뤘다.
- **C의 프로젝트 루트 API**(`sf_setroot`, agy): 지금 실행기는 모두 프로젝트 폴더에서 시작한다. 한 프로세스에서 여러 프로젝트를 돌리는 호스트가 생기면 넣는다.
- **긴 경로**(Windows 260자): `sofia.exe`에 `longPathAware` 매니페스트가 없다. 필요해지면.
- `!설계철학.md` 59줄("표준 모듈은 바깥 세계에 직접 손대지 않는다")과 67줄("파일…은 호스트가 넘겨준 콜백으로")은 `file`과 어긋난다. 사용자의 문서라 고칠 문구만 제안했다.

