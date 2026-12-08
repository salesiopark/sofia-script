# VM과 바이트코드를 작고 빠르게 만드는 기법, 그리고 C99와 C11

- 날짜: 2026-11-26
- 결과: [VM개발방향.md](../VM개발방향.md)에 반영했다.
  - **C11을 선택 기능 없이 쓴다.** 공개 헤더 `sofia.h`는 C99와 C++에서도 컴파일되게 한다(0장, 2.1).
  - **값 표현은 PC와 MCU 모두 NaN-boxing(8바이트)을 기본안으로 한다.** 값 접근을 매크로로 감싸 16바이트 표현과 바꿔 끼울 수 있게 하고, VM 3단계에서 측정해 확정한다(5장).
  - **인라인 캐시는 바이트코드 밖의 RAM 배열에 둔다.** 명령에는 캐시 번호만 넣는다(6.2).
  - **디스패치, 특수 명령, 줄 정보 압축**의 방향을 적었다(6.1, 6.4).
  - **플래시에서 바로 실행하기, 꼬리 호출 디스패치, 페이지 할당자**를 12장 미정에 올렸다.
- 관련: [Berry-JerryScript-mruby.md](Berry-JerryScript-mruby.md) (플래시 실행 사례), [숫자-int와-real-나누기.md](숫자-int와-real-나누기.md) (MCU의 숫자)

## 질문

> VM과 바이트코드를 어떻게 설계해야 용량을 줄이고 속도는 높일수있을까? 현대적인 기법이 있나 조사해줘. C99와 C11중 어디에 맞추는게 더 좋을까?

## 답변

### 0. 결론

- **속도**: Sofia가 이미 정해 둔 언어 규칙이 가장 큰 속도 요인이다. Luau와 CPython은 실행 중에 확인하고 기억해서 빨라지는데, Sofia는 같은 정보를 컴파일할 때 이미 안다. 나머지는 검증된 기법 몇 개를 단계별로 넣으면 된다.
- **용량**: MCU에서는 바이트코드 크기보다 **RAM**이 문제다. 바이트코드와 상수를 플래시에서 바로 읽는 배치가 가장 효과가 크다.
- **C 표준**: **C11을 쓰되 선택 기능은 쓰지 않는다.** 호스트가 읽는 `sofia.h`는 C99와 C++에서도 컴파일되게 둔다. CPython이 3.11부터 같은 방침이다.

### 1. Sofia 규칙이 이미 주는 속도

| Sofia 규칙 | 다른 VM이 같은 효과를 얻으려고 하는 일 | Sofia에서는 |
|---|---|---|
| 모든 이름을 컴파일할 때 찾는다(지역, 업밸류, 내장 번호, 모듈 칸) | Lua는 전역을 해시 표에서 찾는다. CPython은 `LOAD_GLOBAL`을 실행 중에 특수화한다 | 전역을 해시로 찾을 일이 없다 |
| 미리 준비된 이름은 대입할 수 없고, 가림은 컴파일할 때 판정한다 | Luau는 `math.max`를 로드할 때 찾아 두고(GETIMPORT), 실행 중에 "환경이 순수한지" 확인한다(FASTCALL) | `math.floor(x)`를 **확인 없이** 내장 함수를 바로 부르는 명령 하나로 만들 수 있다. 호출 프레임도 필요 없다 |
| 클래스는 선언 뒤 바뀌지 않고 필드는 고정 칸이다 | V8은 객체 모양(hidden class)과 인라인 캐시를 쓴다. mruby 4.0은 object shape를 도입했다 | `self.hp`는 칸 번호가 컴파일할 때 정해진다 |
| `:`는 `str`, `list`, `dict` 셋에만 쓴다 | Luau는 `NAMECALL`에 슬롯을 예측해 둔다 | 이름 번호 × 자료형 3개의 표를 한 번만 보면 된다 |

### 2. 속도 기법

#### 2.1 디스패치: 명령에서 명령으로 넘어가는 방법

| 방식 | 쓰는 곳 | 효과 | 주의 |
|---|---|---|---|
| `switch` | Lua, 표준 C | 기준 | 어디서나 된다 |
| computed goto (`goto *table[op]`) | Luau(GCC·Clang일 때만), CPython 3.13까지 | 옛 자료는 20~100% 빨라진다고 했다. 최근 측정은 **2~4%** 수준이다. 2015년 연구에 따르면 Haswell 이후 x86은 `switch`도 분기 예측을 잘한다. ARM은 분기 예측이 약해서 아직 도움이 된다는 반론이 있다 | GCC·Clang 확장이다. MSVC에는 없다 |
| 꼬리 호출 디스패치: 명령마다 C 함수를 하나씩 두고 `musttail`로 다음 함수로 넘어간다 | wasm3, CPython 3.14 | wasm3는 VM 레지스터를 함수 인자로 넘겨 CPU 레지스터에 묶어 둔다. 기본 벤치마크에서 Lua보다 3배 넘게 빠르다고 한다. CPython 3.14는 **3~5%** 빨라졌다 | CPython이 처음 발표한 10~15%는 LLVM 19의 성능 퇴행을 우회한 효과였다. `musttail`은 Clang 19 이상이 필요하고, GCC는 15에서 막 들어와 버그가 남아 있다. 꼬리 호출이 보장되지 않으면 C 스택이 넘친다. wasm3는 최소 유지보수 상태다 |

**권장**: 명령 정의는 한 벌만 쓰고, 매크로로 `switch`와 computed goto 중 하나를 고르게 한다(Luau 방식). 꼬리 호출 디스패치는 측정해 본 뒤에 실험한다.

#### 2.2 명령 집합

- **상수와 작은 정수를 명령에 직접 넣는다.**
  - 예: Lua 5.4의 `ADDI`, `ADDK`, `EQK`, `EQI`, `LTI`, `GETFIELD`, `GETI`와 Luau의 `ADDK`, `JUMPXEQK`.
  - `hp - 1`, `i < 10`, `d.name` 같은 흔한 모양에서 레지스터로 옮기는 명령이 하나 준다.
- **느린 경로를 명령 밖에 둔다.**
  - Lua 5.4는 산술 명령 바로 뒤에 `MMBIN`을 두고, 산술이 성공하면 건너뛴다. 그래서 빠른 경로가 짧다.
  - Sofia에는 메타메서드가 없다. 대신 오류 안내에 쓰는 소스 조각(`COLORS:copy()` 등)을 같은 생각으로 명령 밖에 둔다. 명령 위치를 키로 하는 별도 표에 넣으면 명령이 작게 유지된다.
- **인라인 캐시**: 실행 중에 본 자료형과 위치를 명령 옆에 기억해 둔다.
  - 다른 VM의 예:
    - Luau는 필드 접근 명령에 "예측 해시 슬롯"을 둔다.
    - CPython 3.11은 명령을 자료형별 명령으로 바꿔 쓰는 특수화로 평균 **1.25배** 빨라졌다(PEP 659).
  - Sofia는 1장 덕분에 대부분 필요 없다. 클래스를 모르는 `e.hp`와 딕셔너리 `d.name`에만 칸 하나짜리 캐시(클래스 → 칸)를 두면 된다.
  - **주의할 점**: Luau와 CPython은 캐시를 **바이트코드 안에 덮어쓴다**. 그러면 바이트코드가 RAM에 있어야 해서 플래시 실행(3장)과 충돌한다.
  - **결정**: 캐시를 함수마다 따로 둔 RAM 배열에 두고, 명령에는 캐시 번호만 넣는다. 그러면 PC와 MCU가 같은 형식을 쓴다.
- **컴파일러 최적화**: Sofia는 AST를 만들기 때문에 하기 쉽다. Luau가 하는 것은 다음과 같다.
  - 상수 접기.
  - 바뀌지 않는 업밸류를 값으로 캡처하기. Luau 문서는 업밸류의 90% 이상이 바뀌지 않는다고 한다.
  - 업밸류가 없는 클로저를 한 번만 만들어 재사용하기.
  - 횟수가 고정된 반복 펼치기.
  - 지역 함수 인라인.

#### 2.3 값 표현과 GC

- **NaN-boxing**
  - Sofia의 `num`은 double 하나뿐이라 NaN-boxing이 잘 맞는다. 숫자는 그대로 두고, 다른 자료형은 NaN의 남는 비트에 넣는다.
  - 값 하나가 16바이트에서 **8바이트**로 준다. 64비트 PC와 32비트 MCU가 같은 표현을 쓸 수 있다.
  - Lua와 Luau는 16바이트 값을 쓴다. Luau 문서는 이것을 "치르는 비용"이라고 적었다.
  - VM개발방향 5장은 "32비트에서만 검토"였다. 양쪽 모두 NaN-boxing을 쓰면 구현이 하나로 준다.
  - **(저장할 때 덧붙임) 64비트에서 확인할 점**:
    - 64비트 NaN-boxing은 포인터가 하위 48비트 안에 들어간다고 전제한다.
    - Android 11부터 ARM64 앱의 `malloc` 포인터는 맨 위 바이트에 태그가 붙는다(Tagged Pointers). 태그를 지운 포인터로 `free`하면 앱이 멈춘다.
    - 해결 방법은 둘이다. 하나는 VM 힙을 큰 덩어리로 받아 그 안에서 나눠 주고, 값에는 덩어리 안의 위치를 넣는 것이다. 다른 하나는 태그를 되살리는 것이다.
    - Sofia는 할당 함수를 호스트가 넘기므로 첫 방법이 자연스럽다. 아래의 페이지 할당자와도 맞는다.
- **GC**
  - Luau는 같은 크기의 객체를 16KB 페이지에 모아 할당한다.
  - 연결 리스트를 따라가며 쓸기보다 **2~3배 빠르고**, 64비트에서 객체마다 16바이트를 아낀다.
  - MCU에서는 메모리 조각남도 준다.
  - 증분 GC는 Luau, mruby, Lua 5.4가 모두 쓴다.

### 3. 용량 기법 (MCU)

| 기법 | 사례 | Sofia에 |
|---|---|---|
| **바이트코드·상수·문자열을 플래시에서 바로 실행** | NodeMCU LFS는 실제로 쓸 수 있는 RAM이 "보통 두 배 이상"이라고 한다(프로젝트 자체 추정). Berry `solidify`, JerryScript 스냅숏, mruby ROM 객체도 같은 방식이다 | `.sfc`의 상수 표와 문자열을 읽기 전용으로 쓸 수 있게 배치한다. 바뀌는 것(캐시, 모듈 칸)은 RAM에 따로 둔다 |
| 내장 이름과 문자열을 C `const` 표로 | Berry `coc`, JerryScript "magic string", LFS의 읽기 전용 문자열 표 | `push`, `len` 같은 이름을 플래시 표의 번호로 쓴다 |
| 명령 크기 | 32비트 고정(Lua, Luau)은 해독이 빠르다. 가변 길이는 작다: JerryScript는 명령 번호가 1~2바이트이고, V8 Ignition은 누산기로 피연산자를 줄여 기계어의 25~50% 크기다 | MCU 플래시는 MB 단위라 크기보다 RAM이 문제다. **32비트 고정을 유지**하고, RAM 문제는 플래시 실행으로 푼다 |
| 줄 정보 압축 | Lua 5.4는 명령마다 앞 줄과의 차이를 부호 있는 1바이트로 두고, 128개마다 절대 줄 번호를 둔다 | 같은 방식을 쓴다. 칸 번호와 소스 조각도 별도 표에 둔다 |
| 압축 포인터 | JerryScript는 16비트 포인터로 512KB 힙을 쓴다. V8은 힙을 최대 43% 줄였다 | MCU 힙은 512KB보다 작다. 나중에 객체 머리 크기를 줄일 때 쓸 수 있는 선택지다 |
| 컴파일러 빼기 | mruby, Sofia `SF_NO_COMPILER` | 이미 정했다 |

### 4. C99와 C11

| | C99 | C11 (선택 기능 없이) |
|---|---|---|
| `_Static_assert` | 없다. 매크로 꼼수가 필요하다 | `_Static_assert(sizeof(sf_Value) == 8, …)`로 NaN-boxing 전제를 컴파일할 때 확인한다 |
| `_Alignas` / `_Alignof` | 없다 | 포인터 태깅에 필요한 정렬을 보장한다 |
| `_Noreturn` | 없다 | `longjmp`로 빠지는 오류 함수에 붙인다. 경고가 줄고 최적화가 나아진다 |
| 익명 구조체·공용체 | 없다 | 값 표현 코드가 짧아진다 |
| 컴파일러 지원 | 어디서나 된다 | GCC와 Clang은 오래전부터 된다. MSVC는 VS 2019 16.8부터 `/std:c11`을 지원하지만 선택 기능은 대부분 없다. Sofia의 대상 툴체인(ESP32·Pico·Teensy의 GCC, Android NDK와 Xcode의 Clang)은 모두 C11을 지원한다 |
| 선례 | Berry, JerryScript, mruby. 모두 2010년대 초중반에 시작했다 | CPython 3.11부터. "공개 C API는 C99와 C++ 호환"도 함께 지킨다 |

- **쓰지 않을 것**: 가변 길이 배열(VLA), `<threads.h>`, `<stdatomic.h>`, `aligned_alloc`. 모두 선택 기능이거나 MSVC에 없다. Sofia는 상태마다 따로 돌기 때문에 스레드 기능이 필요 없다.
- **속도 기법은 C99에서도 C11에서도 표준이 아니다.** computed goto, `musttail`, `__builtin_expect`는 모두 매크로로 감싸고, 표준 C로 된 대체 경로를 둔다.
- **C23**: `[[속성]]`과 `#embed`(바이트코드를 펌웨어에 넣기 좋다)가 매력적이다. 하지만 MSVC 지원이 아직 부족해서 지금은 이르다.
- C99를 고르면 오래된 특수 컴파일러(예: 옛 Keil ARMCC 5)까지 지원할 수 있다. 하지만 그런 컴파일러는 Sofia의 대상 보드에 없다.

### 5. 넣는 순서

| 시기 | 할 일 |
|---|---|
| VM을 처음 만들 때 (11장 3단계) | `switch` 디스패치와 computed goto 매크로, 32비트 레지스터 명령, 상수·정수를 넣은 특수 명령, 내장 함수 바로 부르기, 필드 칸 바로 접근, 줄 정보 압축, C11 `_Static_assert` |
| 측정한 뒤 | 클래스를 모르는 필드의 인라인 캐시(별도 RAM 배열), NaN-boxing 확정, 페이지 할당자와 증분 GC |
| Arduino 단계 (6단계) | `.sfc`를 플래시에서 바로 실행하는 배치, 내장 문자열 `const` 표 |
| 실험 | 꼬리 호출 디스패치 |

## 출처

- [Luau Performance](https://luau.org/performance), [luau-lang/luau](https://github.com/luau-lang/luau), [Luau Bytecode.h](https://github.com/luau-lang/luau/blob/master/Common/include/Luau/Bytecode.h)
- [Python 3.14 What's New](https://docs.python.org/3.14/whatsnew/3.14.html), [Nelson Elhage: CPython tail-call interpreter](https://blog.nelhage.com/post/cpython-tail-call/), [PEP 659](https://peps.python.org/pep-0659/), [Python 3.11 What's New](https://docs.python.org/3.11/whatsnew/3.11.html), [PEP 7](https://peps.python.org/pep-0007/)
- [wasm3 Interpreter.md](https://github.com/wasm3/wasm3/blob/main/docs/Interpreter.md), [wasm3](https://github.com/wasm3/wasm3)
- [V8 Ignition](https://v8.dev/blog/ignition-interpreter), [V8 Pointer compression](https://v8.dev/blog/pointer-compression)
- [Lua 5.4 changes](https://www.lua.org/manual/5.4/readme.html#changes), [Lua 5.4 lopcodes.h](https://www.lua.org/source/5.4/lopcodes.h.html)
- [Rohou et al., CGO 2015](https://researchr.org/publication/RohouSS15), [python-dev 요약](https://mail.python.org/pipermail/python-dev/2015-August/141172.html)
- [GCC Bug 83324 (musttail)](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=83324), [LLVM Discourse: musttail 경험](https://discourse.llvm.org/t/experience-with-clang-musttail/89085?page=2), [GCC Bug 124532](https://gcc.gnu.org/bugzilla/show_bug.cgi?id=124532)
- [MSVC C11/C17 지원](https://devblogs.microsoft.com/cppblog/c11-and-c17-standard-support-arriving-in-msvc/), [MSVC /std](https://learn.microsoft.com/cpp/build/reference/std-specify-language-standard-version)
- [NodeMCU LFS](https://nodemcu.readthedocs.io/en/dev/lfs/)
- [Android Tagged Pointers](https://source.android.com/docs/security/test/tagged-pointers) (저장할 때 덧붙인 64비트 NaN-boxing 주의점)
