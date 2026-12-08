# SofiaScript 모듈 — import

- 작성: 2026-11-24, 개정: 2026-11-25 (확장자 `.sf`, `import` 한 문장으로 통일 / 모듈은 값이 아닌 이름 공간, 괄호 import는 `const`·`func`·`class`만)
- 관련 문서: [grammar.md](grammar.md) §4 (프로그램 구성), [언어명세.md](언어명세.md), [표준함수.md](표준함수.md)
- 소스 파일 확장자는 **`.sf`**다. 시작 파일은 기본 `main.sf`.

---

## 0. 한눈에

```lua
import geom                     -- geom.area(2), geom.count
import geom as g                -- g.area(2)
import geom (area, Vec as V)    -- area(2), V(1, 2)   (const·func·class만)
import ui.button                -- button.make('OK')   (마지막 이름으로 묶인다)
```

- 키워드는 **`import` 하나**다. `from`은 없다.
- 모듈 이름이 언제나 **맨 앞**에 온다. 편집기가 모듈 이름을 먼저 알고 그 안의 이름을 자동완성할 수 있다.
- 모듈 이름(`geom`)은 **값이 아니라 이름 공간**이다. `geom.이름` 모양으로만 쓴다.
- 괄호로 직접 가져올 수 있는 것은 바뀌지 않는 이름(`const`, `func`, `class`)뿐이다. 바뀔 수 있는 `let`은 `geom.count`처럼 모듈 이름을 붙여 읽는다. 그래서 내 파일의 이름이 다른 파일 때문에 바뀌는 일이 없다.

| Python | Sofia | 다른 점 |
|---|---|---|
| `import a` | `import a` | 같다 |
| `import a.b` → 이름 `a` | `import a.b` → 이름 **`b`** | 패키지 객체가 없다 |
| `import a as x` | 같다 | |
| `from a import x, y as z` | `import a (x, y as z)` | 모듈 이름이 앞에 온다. 변수(`let`)는 가져올 수 없다 |
| 모듈은 값 (`print(a)`) | **값이 아니다** | `a.x` 모양으로만 쓴다 |
| `from a import *` | **없다** | 어디서 온 이름인지 보이지 않는다 |
| `__all__`, `_이름` | `_이름`만 | `_`로 시작하면 내보내지 않는다 |
| 순환 import 허용 | **컴파일 오류** | |
| 함수 안 import | **없다** | 파일 맨 위에만 |
| 상대 import `from . import x` | **없다** | 항상 프로젝트 폴더 기준 |

---

## 1. 문법

```ebnf
program     ::= { importstat } block
importstat  ::= import modpath [ as Name ]
              | import modpath '(' importname { ',' importname } [','] ')'
importname  ::= Name [ as Name ]
modpath     ::= Name { '.' Name }
```

- `import`는 **예약어**다(예약어 24개). `as`는 import 문 안에서만 뜻이 있는 **문맥 낱말**이라 다른 곳에서는 이름으로 써도 된다.
- import 문은 **파일 맨 위**, 다른 어떤 문장보다 앞에만 올 수 있다. 함수·`if`·반복문 안이나 다른 문장 뒤에 나오면 컴파일 오류다(`import must be at the top of the file`).
- `(`는 모듈 이름과 **같은 줄**에서 시작해야 한다. 괄호 안은 여러 줄로 써도 된다.

```lua
import enemy (
    Enemy,
    spawn as spawnWave,
)
```

- 한 문장에 `as`와 괄호를 함께 쓸 수 없다(`import geom as g (area)`는 오류). 둘 다 필요하면 두 줄로 쓴다.

---

## 2. 파일 찾기

- `import a.b`는 **프로젝트 폴더(시작 파일이 있는 폴더) 기준** `a/b.sf`다. 현재 파일 위치와 상관없다.
- 모듈 이름의 각 부분은 식별자여야 한다(`my-mod`는 불가, `my_mod`는 된다).
- 표준 모듈(`math`, `str`, `list`, `dict`, `os`)은 **미리 준비된 이름**이라 import 없이 쓴다. `import math`는 컴파일 오류다(`'math' is built-in; no import needed`).
- 호스트(엔진)는 파일 대신 **호스트 모듈**을 등록할 수 있다(`import physics`). 같은 이름의 `.sf` 파일이 있으면 컴파일 오류다.

---

## 3. 내보내기 — 무엇이 모듈에 들어가는가

모듈 파일은 `return`으로 값을 돌려주지 않는다. **파일 최상위에서 선언한 이름이 곧 내보내는 이름**이다.

```lua
-- geom.sf
const PI = 3.14159
let count = 0                  -- 최상위 let도 내보낸다 (밖에서는 geom.count로 읽기만)
let _cache = {=}               -- _로 시작: 내보내지 않음

func area(r)
    count += 1
    return PI * r * r
end

class Vec
    let x, y = 0, 0
    func init(x, y)
        self.x = x
        self.y = y
    end
end
```

- 내보내는 것: 최상위 `let`, `const`, `func`, `class`.
- `_`로 시작하는 이름은 숨긴다. 밖에서 쓰면 컴파일 오류(`'_cache' is private to module 'geom'`). `_`로 시작하는 이름은 언제나 "밖에서 안 보임"이다. 클래스의 `_` 멤버도 같은 뜻이다: `self._hp`로만 쓴다([class구문.md](class구문.md) 3.10).
- 최상위 `return`은 컴파일 오류다(시작 파일 포함).
- 모듈 안에서 import한 이름은 **다시 내보내지 않는다**. `geom`이 `import vec`를 해도 `geom.vec`는 없다.

---

## 4. 가져오기 — 이름이 어떻게 묶이는가

### 4.1 `import a.b` / `import a.b as x`

- 현재 파일에 **모듈 이름** 하나를 만든다: `as`가 있으면 `x`, 없으면 마지막 부분 `b`.
- 모듈 이름은 **값이 아니다.** `geom.이름` 모양으로만 쓸 수 있다. `print(geom)`, `let g = geom`, `f(geom)`, `type(geom)`은 컴파일 오류다(`module 'geom' is not a value; use geom.name`). 표준 모듈(`math`, `str` …)도 같다.
- `geom.area(2)`는 모듈의 함수를 그대로 부른다(`self`가 넘어가지 않는다. 표준 모듈 `math.floor`와 같다). `geom.area`를 값으로 꺼내 넘길 수는 있다: `radii:map(geom.area)`.
- `geom.count`는 모듈 변수의 **지금 값**을 읽는다(`nil`일 수도 있다). 읽는 줄에 주인이 `geom`이라고 드러난다.
- 밖에서 넣기(`geom.count = 5`)는 컴파일 오류다(`module 'geom' is read-only`). 값을 바꾸려면 모듈이 함수를 내보낸다.

### 4.2 `import a.b (n, m as x)`

- 괄호 안의 이름마다 현재 파일에 다시 넣을 수 없는 이름을 만든다. **모듈 이름(`b`)은 만들지 않는다.** 둘 다 필요하면 `import a.b`를 한 줄 더 쓴다.
- 가져올 수 있는 것은 모듈의 **`const`, `func`, `class`** 이름뿐이다. 이 셋은 다시 대입할 수 없으므로 가져온 이름의 값이 바뀌지 않는다.
- **`let`은 괄호로 가져올 수 없다.** 다른 파일이 바꿀 수 있는 값이 내 파일의 이름처럼 보이면, 대입한 적 없는 이름이 바뀌는 숨은 동작이 되기 때문이다. `geom.count`로 읽는다.

```lua
import geom (area)          -- 된다: func
import geom (count)         -- 컴파일 오류: 'count' is a let in module 'geom'; read it as geom.count
import geom

area(1)
print(geom.count)           -- 1   (값의 주인이 보인다)
```

### 4.3 이름 규칙 (모두 컴파일 오류)

| 경우 | 오류 |
|---|---|
| 없는 모듈 파일 | `module 'geom' not found (geom.sf)` |
| `import geom (nope)` — 내보내지 않은 이름 | `module 'geom' has no export 'nope'` |
| `import geom (count)` — `let` 이름 | `'count' is a let in module 'geom'; read it as geom.count` |
| `geom.nope` — 없는 이름 | `module 'geom' has no export 'nope'` (내보낸 이름은 컴파일 때 정해져 있으므로) |
| 모듈 이름을 값으로 씀 (`print(geom)`, `let g = geom`) | `module 'geom' is not a value; use geom.name` |
| 같은 이름을 두 번 묶음 (`import a.x` + `import b.x`) | `'x' is already declared` → `as`로 바꾼다 |
| import한 이름과 같은 이름을 `let`·`func`·`class`로 선언 | `'area' is already declared` |
| import한 이름에 대입 (`geom = nil`, `area = f`) | `cannot assign to import 'area'` |
| 밖에서 모듈 변수에 대입 (`geom.count = 3`) | `module 'geom' is read-only` |
| `global`로 묶음 (`import util as global`) | `cannot declare 'global'` |

- 미리 준비된 이름과 같은 이름으로 묶는 것(`import util as list`, `import m (print)`)은 오류가 아니라 **경고**다(`'list' shadows a built-in name`). 그 파일에서는 가져온 이름이 쓰인다([grammar.md](grammar.md) 3.1).

---

## 5. 실행 순서

- 각 모듈 파일은 프로그램 전체에서 **한 번만** 실행된다. 두 번째 import부터는 이미 만들어진 모듈을 쓴다.
- 순서는 **깊이 우선**이다: 파일의 import 문을 위에서부터 보며, 아직 실행되지 않은 모듈을 먼저 끝까지 실행한 뒤 그 파일의 본문을 실행한다.
- import 문이 맨 위에만 있으므로, 실행 전에 컴파일러가 **모든 파일과 의존 관계를 안다**. 그래서 4.3의 오류와 함께 다음을 컴파일 때 잡는다.
  - **순환 import**: `a`가 `b`를, `b`가 `a`를 (직접이든 여러 단계든) import하면 컴파일 오류. 경로를 보여 준다: `circular import: main -> enemy -> player -> enemy`
- 순환이 필요해 보이면 공통 부분을 세 번째 모듈로 빼거나, 함수 인자·호스트 콜백으로 넘긴다.

### 5.1 import와 `global`

| 나눌 것 | 방법 |
|---|---|
| 함수, 클래스, 상수 | `import` (컴파일 때 이름 확인) |
| 한 모듈이 가진 상태를 다른 파일이 읽기 | 모듈 최상위 `let` + `geom.count`로 읽기. 바꾸는 것은 그 모듈이 내보낸 함수로 |
| 여러 파일이 함께 바꾸는 상태 (점수, 설정, 진행도) | 공용 딕셔너리 `global` (`global.score = 0`). 실행 때 키 확인 |

- `global`은 import가 필요 없고 모든 파일이 같은 딕셔너리를 본다([grammar.md](grammar.md) 3.1).
- `global`의 키는 실행 때 확인하므로 키 이름 오타(`global.socre = 1`)는 새 키를 만들 뿐 미리 잡히지 않는다. 키가 많아지면 상태를 가진 모듈과 값을 바꾸는 함수로 옮기는 편이 안전하다.

---

## 6. 예

```lua
-- config.sf
const W = 480
const H = 320
const COLORS = freeze({red = '#f00', blue = '#00f'})
```

```lua
-- enemy.sf
import config (W)

class Enemy
    let x = 0
    let hp = 3
    func init(x) self.x = x end
    func alive() return self.hp > 0 end
end

func spawn(n)
    let wave = {}
    for i = 0, n - 1 do wave:push(Enemy(W * i / n)) end
    return wave
end
```

```lua
-- main.sf
import config
import enemy (Enemy as Foe, spawn)

global.kills = 0                                     -- 여러 파일이 함께 바꾸는 상태
let wave = spawn(3)
print(len(wave), config.W, config.COLORS.red)   -- 3 480 #f00
print(isObj(wave[0], Foe))                    -- true
```

---

## 7. 구현 메모

1. **파서**: 파일 앞부분에서 `import` 문만 읽어 `ImportDecl(path, alias, names)` 목록을 만든다. 본문에서 `import`가 나오면 오류.
2. **의존 그래프**: 시작 파일부터 import를 따라가며 모든 `.sf` 파일을 파싱한다. 깊이 우선 탐색 중 "방문 중" 표시를 다시 만나면 순환 오류.
3. **내보내기 표**: 모듈마다 최상위 선언 중 `_`로 시작하지 않는 이름 → (종류, 최상위 변수 칸 번호). `import m (x)`는 종류가 `const`·`func`·`class`인지 확인한다.
4. **이름 묶기**: `import m (x)`와 `m.x`는 모두 **모듈 m의 최상위 칸을 읽는 코드**로 컴파일한다. 칸 번호가 컴파일 때 정해지므로 딕셔너리 찾기가 없다.
5. **모듈은 값이 아니므로** 런타임에 모듈 객체를 만들 필요가 없다. 모듈 이름이 `.이름` 없이 나오면 컴파일 오류.
6. **실행**: 깊이 우선 순서대로 모듈 본문을 한 번씩 실행한다. 호스트 모듈은 같은 표에 미리 넣어 둔다.
