# SofiaScript AST 인터프리터 (0단계)

- 작성: 2026-11-27
- 목적: [VM개발방향.md](../VM개발방향.md) 11장의 2단계, "AST를 바로 실행하는 작은 인터프리터"다. 명세의 의미를 확인하고, 손으로 계산한 예제 출력을 검증하는 **기준 실행기**다. 빠르게 만들고 고치기 위해 Python으로 썼다. 실제 VM은 C로 따로 만든다.
- 관련: [discussion/바이트코드-설계-절차.md](../discussion/바이트코드-설계-절차.md)

## 쓰는 법

Python 3.10 이상이 필요하다(외부 패키지 없음).

```
python run.py path/to/main.sf          # 프로그램 실행 (경고·오류는 stderr). 콘솔 호스트라 input()을 쓸 수 있다
python run_examples.py                 # 예제1~3의 모든 예제 출력 비교
python run_examples.py 1-7 2-3 -v      # 일부만, 틀리면 줄마다 비교
python run_examples.py --appendix -v   # 부록 A 오류 표(컴파일 오류, 경고, 실행 오류)까지
python spec_tests.py -v                # 언어명세 부록 A 조각, 8장 오류 표, 10장 호스트 대조
python regression_tests.py -v          # 위치(파일:줄)까지 그대로 고정한 회귀 시험
```

프로젝트 폴더는 시작 파일이 있는 폴더부터 위로 올라가며 처음 만나는, `main.sf`가 있는 폴더다(없으면 시작 파일의 폴더, 명세 7.3). `import util.text`는 그 폴더의 `util/text.sf`를, `import .text`는 이 파일 폴더의 `text.sf`를, `import lib.effect`는 외부 라이브러리 `lib/effect/main.sf`를 찾는다(명세 7.3, 7.3.1: 라이브러리 안의 파일은 그 라이브러리 폴더가 기준). 모듈은 파일이라 어느 철자로 가져와도 한 번만 실행되고, 경로는 대소문자까지 디스크와 같아야 한다. 자원 경로는 `here(path)`(명세 7.3.2). 시작 파일은 최상위를 실행한 뒤 `func main()`이 있으면 그것을 부른다(명세 7.6.1). 그래서 `python run.py ui/button.sf`로 모듈 하나를 그 파일의 `main()`으로 시험할 수 있다.

## 결과 (2026-11-27)

| 시험 | 결과 |
|---|---|
| 예제 출력 ([예제1](../예제/예제1.md) 30개, [예제2](../예제/예제2.md) 22개, [예제3](../예제/예제3.md) 20개) | **72/72 통과** (2026-11-28). 예제2-14(호스트)는 가짜 호스트(`fake_host.py`)로 60프레임을 돌려 오류가 없는지 본다 |
| 부록 A 오류 표 (세 파일) | **190/190 통과** |
| [언어명세](../언어명세.md) 부록 A 조각 (받아들일 것·거부할 것) | **123/123 통과** |
| 언어명세 8장 오류 표 (8.2~8.5) | **185/185 일치**. 182줄은 문구가 그대로 같고, 3줄은 표가 예로 든 이름·숫자만 다르다 |
| 언어명세 10장 호스트 예, 호스트 모듈 import, 10.1 호스트 함수(서명 검사) | **3/3 통과** (가짜 호스트) |
| 회귀 시험 (`regression_tests.py`: 출력·단계·오류를 `파일:줄`까지 그대로) | **202/202 통과**. Neon 전체 검토(2026-12-01)의 재현 프로그램 93개(`regression_neon.py`: 지적마다 하나, 스크립트로 씀), 외부 라이브러리·`import .a.b`·`here`(명세 7.3, 2026-11-30) 37개, `import (*)` 안내 1개, 그 작업의 재검토(2026-12-01)에서 10개, 바이트코드 설계 검토(Codex, 2026-11-28)의 반례 20개, agy 검토(hydrogen-검토1)의 표준 함수·컴파일 규칙 14개, 바이트코드 시제품(4단계)에서 더한 6개, 5단계 뒤 Codex 검토의 6개(다중 대입, 실패한 검사 읽기, 숫자 `for`의 순서, 보간의 줄, `nan`·`inf` 인덱스), 콘솔 `input` 3개(명세 10.2), 도 단위 삼각함수 1개(표준함수모듈 6), 크기 비교 이어 쓰기 2개와 불리언 크기 비교·`a == b == c` 2개(명세 2.5), 251개를 이은 비교 1개(6단계 뒤 Codex 검토). 표 시험은 위치를 지우고 이름·숫자만 다른 것도 통과시키므로 이것을 따로 둔다 |

- 예제와 인터프리터를 같은 사람(Claude)이 같은 명세 해석으로 만들었다. 그래서 둘이 같은 방향으로 틀렸을 수 있다. 명세와 다른 곳을 찾으면 인터프리터를 고칠지, 명세나 예제를 고칠지 따져 본다.
- 예제의 경고는 의도한 것 하나뿐이다(예제1-16의 `and false or`).

## 구성

| 파일 | 하는 일 |
|---|---|
| `sofia/lexer.py` | 토큰 (명세 1장): 숫자, 따옴표 문자열(보간 `{식}`은 안쪽 식을 다시 토큰으로), 긴 문자열(글자 그대로), 주석 |
| `sofia/parser.py` | 재귀 하강 파서 (2장). 줄 규칙(한 줄에 한 문장, 호출의 `(`, `return` 값), Lua·다른 언어 습관에 대한 안내 메시지 |
| `sofia/checker.py` | 이름 찾기와 컴파일 검사 (4~7장, 8.2·8.5). 모든 이름을 **선언(Decl)에 묶는다.** 실행기는 이름 글자가 아니라 선언으로 값을 찾는다 |
| `sofia/interp.py` | 트리 실행기 (5~7장, 8.4). 끌어올림, 클로저, 반복 변수, 다중 대입 순서, 클래스·객체·묶인 메서드·`super`, 모듈 |
| `sofia/values.py` | 값 표현, `toStr` 규칙(표준함수 2), `==` 내용 비교(3.9) |
| `sofia/stdlib.py` | 기본 함수([표준함수.md](../표준함수.md))와 미리 준비된 표준 모듈 `str`·`list`·`dict`·`math`와 가져와 쓰는 `os`([표준함수모듈.md](../표준함수모듈.md); `json`은 `sjson.py`) |
| `sofia/native.py` | 호스트 함수(네이티브): 서명 문자열(`"nn"`, `"s\|i"`)로 인자 개수·자료형을 확인하고 표준 함수와 같은 메시지를 낸다. `Interpreter.register_func(name, fn, sig)` (명세 10.1, VM개발방향 3.1) |
| `sofia/lpattern.py` | Lua 5.4 패턴을 글자 단위로 옮긴 것 + `%k`(한글 음절) |
| `sofia/sjson.py` | `json.encode`·`json.decode` (표준함수모듈 8.1) |
| `fake_host.py` | 가짜 게임 호스트: `Circle`·`Group`·`Text`·`Timer`·`COLORS`·`screen`을 등록하고, 프레임마다 `update`, 탭에 `onTap`, 타이머 콜백을 부른다. 호스트 등록 API는 `Interpreter.register_class`·`register_value`·`register_table`·`register_module` (VM의 C API 초안과 같은 역할) |
| `sofia/console.py` | 콘솔 호스트: `input([prompt])`을 호스트 함수(서명 `\|s`)로 등록한다. 입력이 끝나면 `nil` 값 (명세 10.2) |
| `run.py` | 명령줄 실행. 콘솔 호스트(`sofia/console.py`)를 붙여 실행한다 |
| `run_examples.py`, `appendix_tests.py` | 예제 문서를 읽어 시험한다 |
| `spec_tests.py` | 언어명세를 읽어 시험한다. 8장 표의 '상황' 칸 코드가 조각이라 혼자 돌 수 없는 줄은 `OVERRIDES`에 돌릴 프로그램을 적어 두었다 |

### 실행 모델 (바이트코드 설계에 참고)

- 값: `nil`=`None`, `bool`, `num`=Python `float`, `str`, 그리고 `SList`·`SDict`(잠금 표시와 "돌고 있는 반복 수"), `Closure`, `Builtin`, `BoundMethod`(객체마다 이름별로 캐시해 `e.die == e.die`), `SClass`(부모 것을 복사한 평평한 메서드 표), `SObj`(선언된 필드만 있는 칸).
- 환경: 블록마다 `Env`. 들어갈 때 `func`는 바로 만들고(끌어올림), `let`·`const`·`class`는 "아직 실행 안 됨" 표시로 채운다. 그 표시를 읽으면 `'x' used before its declaration`이다.
- 반복 변수는 차례마다 새 `Env`다. `continue`·`break`·`return`은 신호값으로 돌려준다.
- 오류 위치는 프레임 스택의 "지금 줄"로 붙인다. `error(msg, 2)`는 한 단계 위 프레임의 줄이다.

## 만들다 드러난 명세의 빈칸 (2026-11-27에 명세에 정함)

인터프리터를 만들다 명세에 문구나 규칙이 없는 곳 11군데를 찾았다. 아래처럼 명세에 정했고, 인터프리터와 예제 부록 A도 맞췄다.

| 곳 | 정한 것 | 명세 |
|---|---|---|
| `+` 말고 다른 산술의 자료형 오류 | `cannot subtract nil and num` (`*` multiply, `/`·`//`·`%` divide). 문자열과 숫자면 `; convert with toNum()`. 단항 `-`는 `cannot negate str; convert with toNum()` | 8.4 |
| 함수가 아닌 값을 부름 | `cannot call nil (local 'f'); check f ~= nil first`, 필드면 `(field 'onClick')` | 5.5, 8.4 |
| 리스트·딕셔너리·문자열이 아닌 값에 `[ ]` | `cannot index num (local 'n')`, 객체는 `cannot index obj with [ ]; write e.hp` | 8.4 |
| 가변 인자 함수 밖의 `...` | (빈칸이 아니었다. 8.2에 이미 문구가 있었다.) 같은 날 가변 인자를 이름 붙은 나머지 매개변수 `...nums`로 바꾸면서 식 `...`가 없어졌다. 지금 메시지는 `name the rest parameter; write func f(...args)`, `'...' is not an expression; use nums` 등이다 | 5.3, 8.2 |
| 부모에 없는 메서드를 `super`로 부름 | `method 'f' not found in parent class 'A'` (부모를 알면 컴파일 오류) | 6.6, 8.2 |
| 호출 깊이 한계 | 1000단계. MCU 빌드는 더 작을 수 있다 | 5.5, VM개발방향 9.3 |
| `toNum`이 받는 모양 | 앞뒤 공백, 부호, 십진 리터럴 모양, `0x` 16진. `base`를 주면 `-`와 그 진법 숫자만 | 표준함수 3 |
| `%a`, `%l` 등 패턴 글자 묶음, `upper`·`lower` | ASCII 글자만. 한글은 `%k` | 표준함수모듈 3, 3.1 |
| `format`의 지원하지 않는 형식 | `'%e' is not supported in format; use %f` (형식마다 대신 쓰는 것) | 표준함수모듈 3.2 |
| `json.decode` 오류 뒤의 설명 | `expected ','`, `expected a value`, `unfinished string` 등 8가지 | 표준함수모듈 8.1 |
| `math.random(a, b)`에서 `a > b` | `argument 2 of math.random must be 3 or more (got 1)` | 표준함수모듈 6 |

처음에 빈칸으로 꼽았던 "부모 필드를 자식이 다시 선언"은 명세 8.2에 이미 `duplicate member 'hp' in class 'B'`로 정해져 있었다. 인터프리터가 뒤에 `(parent 'A' has it)`를 붙였던 것이 잘못이라 인터프리터를 고쳤다.

## 명세 시험으로 찾아 고친 것 (2026-11-27)

| 무엇 | 고친 쪽 |
|---|---|
| 최상위 `return`을 막지 않았다 (`cannot use 'return' at the top level of a file`) | 인터프리터 |
| 부모가 실행 때 정해지는 클래스에서, 자식 메서드가 부모 필드와 이름이 겹쳐도 오류가 나지 않았다 | 인터프리터 |
| `x + 1` 같은 식 문장을 "한 줄에 두 문장"으로 알렸다 | 인터프리터 |
| `json.decode` 오류의 예 `expected ',' or '}'`가 표준함수모듈 8.1의 설명 목록에 없는 문구였다 | 명세(예를 `column 9: expected ','`로) |

## 아직 하지 않은 것

- 핫 리로드, `traceback`의 정확한 모양, 잡히지 않은 오류의 호출 경로 출력 형식(명세에 모양이 없다)
