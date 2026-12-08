# `import` 대신 `use`를 쓰면 어떤가

- 날짜: 2026-11-27
- 결과: **`import`를 유지한다.** 다른 언어 습관으로 쓴 `use geom`과 `from geom import x`에는 `import`를 알려 주는 컴파일 오류를 정했다.
  - `use geom` → `'use' is not in SofiaScript; write import geom at the top of the file`
  - `from geom import area, Vec as V` → `'from' is not in SofiaScript; write import geom (area, Vec as V) at the top of the file`
  - 반영한 곳:
    - [언어명세](../언어명세.md): 7.2, 8장 오류 표, 부록 A, 부록 B
    - [예제](../예제/예제.md): 부록 A
- 관련: 언어명세 7장 모듈, [import-괄호와-브레이스.md](import-괄호와-브레이스.md), [모듈-함수에-콜론.md](모듈-함수에-콜론.md)

## 질문

> import 키원드 대신에 use 라는 짧은 키워드를 사용하면 어때?

## 답변

### 0. 결론

**`import`를 유지한다.** 줄어드는 것은 파일 맨 위 몇 줄에서 세 글자씩이다. 대신 게임에서 아주 흔한 이름인 `use`(아이템 쓰기, 스킬 쓰기)를 빼앗긴다.

### 1. 장점

| 장점 | 설명 |
|---|---|
| 짧다 | 6글자가 3글자로 준다 |
| 선례가 있다 | Rust(`use std::io`), PHP(`use App\Models\User`), Perl(`use strict`) |

### 2. 단점

**① 게임 코드에서 `use`를 이름으로 못 쓴다** (가장 큰 문제)

`import`는 예약어다(7.2). `use`도 예약어가 되면 다음이 모두 컴파일 오류가 된다.

```lua
class Potion
    func use(target) … end     -- 메서드 이름
end
item.use(player)               -- 예약어는 . 뒤에도 못 쓴다
func use(item) … end           -- 함수 이름
let use = 3                    -- 남은 사용 횟수
```

- "아이템 사용"은 게임에서 가장 흔한 동작 가운데 하나다. 그런데 `use`를 못 쓰면 `useItem`, `apply` 같은 우회 이름을 써야 한다.
- 반면 `import`를 변수나 메서드 이름으로 쓸 일은 거의 없다.

`as`처럼 문맥 낱말로 만들어 파일 맨 위에서만 키워드로 보는 방법도 있다. 그러면 괄호 하나 차이로 뜻이 완전히 달라진다(설계철학 1).

```lua
use potion          -- 모듈 potion을 가져온다
use(potion)         -- 함수 use를 부른다
```

맨 위의 `use(potion)`이 import인지 호출인지 가리는 규칙도 하나 더 필요하다.

**② 더 널리 알려진 것은 `import`다** (설계철학 3)

| 키워드 | 쓰는 언어 |
|---|---|
| `import` | Python, JavaScript/TypeScript, Java, Kotlin, Go, Swift, Dart |
| `use` | Rust, PHP, Perl |
| `require` (함수) | Lua, Ruby, Node.js(CommonJS) |

Lua에는 import 키워드가 없어서 설계철학 2로는 정해지지 않는다. 그렇다면 처음 배우는 사람과 다른 언어에서 온 사람이 가장 많이 본 낱말이 낫다. 게임 스크립트를 배우는 사람은 Python이나 JS를 먼저 본 경우가 많다.

**③ 뜻도 `import`가 맞다**

- Sofia의 import는 파일을 찾아 읽고, 실행하고, 이름을 묶는다(7.3, 7.6). "가져온다"에 가깝다.
- Rust의 `use`는 파일을 읽지 않는다. 이미 선언된 모듈(`mod`)의 경로를 줄여 부르는 일만 한다.

**④ 짧아지는 이득이 작다**

import는 파일 맨 위에만 오고 한 파일에 보통 몇 줄이다. 편집기 자동완성까지 생각하면 차이는 더 작다.

### 3. 덧붙일 만한 것

`require`처럼, 다른 언어 습관으로 쓴 `use geom`이나 `from geom import x`에 `import`를 알려 주는 메시지를 둘 수 있다.

- `use`는 예약어가 아니다. 그래서 이 안내는 `use`가 선언되지 않은 이름일 때만 낸다.

## 반영 (저장할 때 정한 세부)

**`use geom`, `use a.b`** (Rust, PHP)

- 문장이 선언하지 않은 이름 `use`로 시작하고, 같은 줄에 모듈 이름이 이어지면 컴파일 오류다:
  `'use' is not in SofiaScript; write import geom at the top of the file`
- `use`를 선언했다면(`func use(item)`) 보통의 호출 규칙을 따른다:
  `call needs parentheses; write use(geom)` (`print 'hi'`와 같은 규칙)

**`from geom import area, Vec as V`** (Python)

- `from`은 예약어가 아니다. 하지만 `import`가 예약어라서 모양만 보고 알 수 있다.
- 메시지는 목록을 Sofia 모양으로 옮겨 보여 준다:
  `'from' is not in SofiaScript; write import geom (area, Vec as V) at the top of the file`
- 목록이 `*`이면 `write import geom at the top of the file`이다(`*` 가져오기는 없다, 7.1).

**공통**

메시지 끝의 `at the top of the file`은 기존 `require` 메시지와 맞췄다.

**고친 곳**

| 문서 | 위치 | 내용 |
|---|---|---|
| 언어명세 | 7.2 | `require` 다음에 `use`·`from` 안내 규칙 |
| 언어명세 | 8장 오류 표 | 두 줄 |
| 언어명세 | 부록 A "거부해야 하는 것" | `use geom`, `from geom import area` |
| 언어명세 | 부록 B | "가져오기 키워드는 `import`, `use`가 아니다"와 이유 |
| 예제 | 부록 A 오류 표 | 두 줄 |
