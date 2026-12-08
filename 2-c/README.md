# SofiaScript C 구현 (7단계)

- 작성: 2026-11-28
- 목적: [바이트코드.md](../바이트코드.md) 0.3의 7단계. 컴파일은 Python([1-bytecode](../1-bytecode/))이 하고, C는 `.sfc`를 실행하는 쪽(런타임, 읽기와 검증, VM, 표준 라이브러리, 호스트 API)을 만든다. 결과와 결정은 바이트코드.md 8장에 적는다.
- C11, 선택 기능 없이(VM개발방향 2.1). 공개 헤더 `include/sofia.h`는 C99·C++에서도 컴파일된다.

## 진행

| 단계 | 내용 | 상태 |
|---|---|---|
| 7.1 | 런타임: 값(NaN-boxing), 문자열·리스트·딕셔너리·클래스·객체·함수 값, GC, `==`, `toStr`, 숫자 쓰기 | 끝 (시험 658/658, 모든 할당마다 GC 하는 빌드도 통과) |
| 7.2 | `.sfc` 읽기와 검증기, 콘솔 실행기 `sofia`(`--verify`, `--dump`) | 끝 (기준 구현과 읽은 모양·메시지가 같음, 메모리 부족 시험) |
| 7.3 | `switch` VM, 오류와 되감기, 기본 함수 12개 | 끝 (첫 판에서 7.4 함수가 필요했던 115개도 7.4 뒤 모두 같음) |
| 7.4 | 표준 라이브러리, 호스트 API, 호스트 등록 목록 파일 | 끝 (표준 라이브러리 8.4·8.5, 호스트 API 8.6: 시험 호스트 프로그램까지 기준 VM과 같음, 목록 파일로 컴파일한 파일이 바이트까지 같음) |
| 7.5 | Python이 컴파일한 시험 프로그램 전부를 C가 실행해 기준 실행기와 대조 | 끝 (바이트코드.md 8.7: 깨뜨린 파일도 걸음 한도로 실행까지 대조, 콘솔 입력. 그 뒤 Codex·agy 검토를 8.8에서 반영) |

## 쓰는 법

```
python build.py            # gcc로 만들고 시험을 모두 돌린다 (각 시험을 보통 빌드와 모든 할당마다 GC 빌드로)
python build.py --quick    # 깨뜨린 파일을 적게
python build.py --no-run
cmake -B build -G Ninja && cmake --build build && ctest --test-dir build   # 다른 툴체인 (Python 대조 시험은 build.py)
cmake -B build -DSF_NO_OS=ON -DSF_NO_JSON=ON -DSF_SWITCH_DISPATCH=ON     # os·json 없이, 디스패치를 switch로 (sfconf.h)

build/sofia prog.sfc              # 실행: 출력은 stdout, 오류는 stderr (종료 코드 1; 함수가 없는 이름이 불렸으면 +4)
build/sofia --verify prog.sfc     # ok 함수 수, 명령 수, 저장한 상태 수 / error "메시지"
build/sofia --dump prog.sfc       # 읽은 모양 (모듈, 원형, 상수, 진단 표)
build/sofia --host none ...       # 호스트 없이 컴파일한 파일 (기본은 콘솔 호스트: input 등록, run.py --save와 같음)
build/sofia --host api prog.sfc   # 시험 호스트로 실행: 그 뒤 호스트의 실행과 로그(host: ...)
build/sofia --host api --hostlist host.txt   # 호스트 등록 목록 파일 (run.py --host-list가 읽는다)
build/sofia --steps 20000 prog.sfc           # 명령 20,000개 뒤 'step budget used up' (시험의 걸음 한도)
build/sofia --func add nn ...     # 호스트 함수를 더 등록 (판 시험용), --peak: 검증기가 한 번에 쥔 메모리
build/sofia --help                # 쓰는 법. 모르는 옵션, 값이 빠진 옵션은 오류다 (종료 코드 2)
```

`.sfc`는 Python이 만든다: `python ../1-bytecode/run.py --save prog.sfc main.sf`.

속도: `python bench/bench.py`(바이트코드.md 9장). 빌드 설정: `-DSF_GOTO=0`은 디스패치를 computed goto 대신 `switch`로(GCC·clang 밖에서는 언제나 `switch`), `-DSF_OPCOUNT=1`은 명령별 실행 횟수를 센다(측정용). `-DSF_NO_OS=1`, `-DSF_NO_JSON=1`은 가져와 쓰는 표준 모듈을 뺀다(그 이름을 쓰는 프로그램은 읽을 때 거부, `os`를 빼면 시계 함수도 부르지 않는다. 바이트코드.md 10·11장).

## 구성

| 파일 | 하는 일 |
|---|---|
| `include/sofia.h` | 공개 API: 호스트가 쓰는 것은 이것뿐 (바이트코드.md 8.6, 8.8) |
| `include/sfconf.h` | 빌드 설정: 포인터 위 16비트(`SF_PTR_HIGH`), 모든 할당마다 GC(`SF_GC_STRESS`), 첫 수거 크기, 호출 깊이 |
| `src/sf_core.h` | 내부: 값 표현 매크로, 객체 구조, 상태 |
| `src/sf_state.c` | 상태, 메모리(호스트 할당 함수), 오류(`setjmp`/`longjmp`), 임시 뿌리, 바이트 버퍼 |
| `src/sf_obj.c` | 문자열, 리스트, 딕셔너리(넣은 순서), 클래스, 객체, 함수 값 |
| `src/sf_gc.c` | 표시 후 쓸기 |
| `src/sf_ops.c` | 자료형 이름, `==` 내용 비교, `toStr`, 숫자 쓰기(`%.14g`) |
| `src/sf_opcodes.h`, `sf_opcodes.c` | 명령 표(`encode.py`와 같은 순서·필드), 낱말 풀기, `GETCOLON` 이름 표 |
| `src/sf_load.c` | `.sfc` 읽기(형식 판 4, `sfc.py`의 `load`와 같은 검사, 같은 순서, 같은 메시지), 모듈 연결(모듈마다 그 파일의 폴더에 묶은 `here`), 순환 확인 |
| `src/sf_verify.c` | 검증기(`verify.py` 그대로: 모양, 경로) |
| `src/sf_api.c` | 공개 API: 등록(함수, 값, 표, 모듈, 클래스), 서명 검사, 실행, 호스트의 스택·부르기·참조, 호스트 함수 안의 읽기·돌려주기·오류 |
| `src/sf_lib.c` | 표준 이름 등록, 호스트 API 판(CRC-32), 호스트 등록 목록 파일 |
| `src/sf_vm.c` | VM: 값 스택, 프레임, 호출, 업밸류, 반복 기록, 명령 65개, 오류와 되감기, 모듈 실행, 호스트의 부르기 |
| `src/sf_base.c` | 기본 함수 13개: `print`, `type`, `len`, `toStr`, `toNum`, `isSame`, `isObj`, `unpack`, `error`, `assert`, `pcall`, `traceback`, `here`(경로 검사 `sf_patherr`) |
| `src/sf_std.c` | 표준 모듈: str(선형 시간 검색), list, dict, math, Python과 같은 난수(처음 시드 `SF_SEED`) |
| `src/sf_pat.c` | Lua 패턴(`match` `matchAll` `gsub`), `format` |
| `src/sf_json.c` | `json.encode`, `json.decode` (CPython `json`과 같은 오류 위치) |
| `src/sf_os.c` | 가져와 쓰는 표준 모듈 `os`(`import os`): `time`, `date`, `clock`, `monotonic`. `-DSF_NO_OS=1`이면 빠진다 |
| `src/sf_clock.c` | `os.monotonic`의 단조 시계, `os.clock`의 프로세스 CPU 시간(플랫폼마다) |
| `tools/sofia.c` | 콘솔 실행기: 실행, `--verify`, `--dump`, `--host H`(시험 호스트), `--hostlist OUT`(호스트 등록 목록 파일), `--steps N`(시험의 걸음 한도) |
| `tools/hosts.c`, `hosts.h` | 시험 호스트(공개 API만 씀): console, fake(가짜 게임 호스트), native, physics, regress, api |
| `tests/api_host.py` | `api` 시험 호스트의 기준 구현 쪽과 그 프로그램 |
| `tests/test_runtime.c` | 7.1 시험 |
| `tests/sfc_diff.py` | 7.2 시험: 기준 구현(`1-bytecode`)과 대조 (모음, 머리·호스트, 규칙별로 깨뜨린 프로그램, 깨뜨린 파일) |
| `tests/vm_diff.py` | 7.3~7.5 시험: 시험 프로그램 전부와 따로 쓴 프로그램(`EXTRA`, 입력을 넣은 콘솔, 걸음 한도)을 C VM과 기준 VM으로 실행해 출력과 오류 메시지 대조. `--fuzz N`: 깨뜨린 파일도 실행. C가 크게 느린 것도 잡는다 |
| `bench/` | 속도 측정(8단계, 바이트코드.md 9장): 프로그램 12개, `bench.py`(기대 출력 대조, `--compare`, `--opcount`), `expected/`(기준 VM의 출력), `results/`(단계마다의 시간) |
| `tests/test_load.c` | 읽기, 등록, 실행 도중 메모리가 모자라도 같은 결과이거나 `not enough memory`, 같은 상태로 다시 하면 처음 결과, 메모리를 모두 돌려줌. 공개 API를 잘못 쓸 때(`SF_EBAD`, 참조, 스택) |

## 규칙

- **임시 뿌리**: GC는 할당할 때 일어날 수 있다. C 코드가 값을 들고 다음 할당을 하려면 그 값을 `sf_pushtemp`로 뿌리에 올린다. GC 객체를 인자로 받아 할당하는 함수(`sf_newclass`, `sf_newnative`, `sf_newbound` 등)는 첫 할당 전에 인자를 올린다.
- C는 함수 인자의 계산 순서를 정하지 않는다. 값을 여럿 만들 때는 문장 하나에 하나씩 만든다.
- `SF_GC_STRESS=1` 빌드는 할당마다(GC 객체와 배열 늘리기 모두, GC 금지 중이 아니면) 수거하고, 새 메모리와 놓아준 메모리를 `0xFF`로 채운다(값으로 읽으면 주소가 없는 포인터라 표시하면 바로 죽는다). 뿌리를 빠뜨린 곳, 쓰기 전에 읽는 곳이 바로 드러난다.
- **보호 지점과 C 버퍼**: 오류 때 풀어야 할 C 버퍼(GC가 모르는 메모리)는 묶음으로 만들어 **보호 지점 바깥** 함수의 지역 변수로 두고, 일은 `sf_protect(S, 함수, &묶음)`로 시킨다. 묶음을 `longjmp`가 지운 더 깊은 프레임에 두면 안 되고(7.2에서 힙이 깨졌다), `setjmp`를 부른 함수 자신의 지역 변수로 두어도 안 된다(C11 7.13.2.1).
- 개수에서 나온 할당 크기는 `sf_mulsize`·`sf_growcap`으로 만든다(32비트 `size_t` 넘침).
- 오류 뒤에도 상태를 다시 쓸 수 있어야 한다: 등록처럼 여러 곳을 바꾸는 일은 모두 넣거나 모두 뺀다.
- 오류의 종류: `sf_throw`는 보통 오류(`pcall`이 잡는다), `sf_throwfatal`은 망가진 파일(`pcall`이 넘긴다). 잡아서 정리한 뒤 다시 던질 때는 `sf_rethrow`(메시지와 종류를 그대로).
- 값 스택(7.3): GC는 `S->stacktop` 아래만 본다. 그 위의 칸을 다시 살릴 때는 언제나 `sf_growtop`(먼저 `nil`). 네이티브 함수가 인자보다 결과를 많이 낼 때도.
- 두 번 나눠 할당하면 두 번째가 실패할 때 첫 번째를 잃는다. 함께 사는 배열은 한 덩어리로 잡는다(딕셔너리의 항목과 색인).
- 파일에서 온 문자열을 메시지에 넣을 때는 `sf_fmt`/`sf_throwf`의 `%S`를 쓴다(길이 그대로, 0 바이트도). `printf` 계열은 쓰지 않는다.
