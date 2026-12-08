# SofiaScript 문법

- 작성: 2026-11-24 (독립 언어 기준으로 다시 씀)
- 관련 문서: [언어명세.md](언어명세.md) (자료형), [class구문.md](class구문.md) (클래스), [표준함수.md](표준함수.md)

**SofiaScript**(줄여서 Sofia, 소스 파일 `.sf`)는 Lua의 문법 모양(`if … then … end`, `function … end`, `--` 주석 등)을 빌려 왔지만 **Lua와 별개인 독립 언어**다. Lua 코드를 그대로 실행하지 않으며, 아래 규칙만이 Sofia다.

## 0. Lua와 다른 점 한눈에

| 항목 | Sofia |
|---|---|
| 지역 변수 | `let` (Lua의 `local`은 없다), 상수 `const` |
| 함수 선언 | 키워드는 `func`(Lua의 `function`). `func foo() … end`는 언제나 **지역 함수**(다시 대입 불가, 블록 안에서 끌어올림). 람다는 `let f = func() … end` |
| 전역 변수 | **만들 수 없다.** 선언하지 않은 이름은 읽기·쓰기 모두 컴파일 오류. 파일·함수가 함께 쓸 값은 미리 준비된 딕셔너리 `global`에 넣는다: `global.score = 0` (3.1) |
| 묶음 자료형 | `table` 대신 리스트 `{1, 2}`와 딕셔너리 `{x = 1}`. 빈 리스트 `{}`, 빈 딕셔너리 `{=}` |
| 인덱스 | 0부터. 음수 인덱스(`l[-1]`)는 없다. 범위 밖 인덱스·없는 키는 오류. 딕셔너리 키는 문자열만 |
| 메서드 | **클래스 객체에만** 있고 **클래스 본문에서만** 정의한다. `.`로 부른다: `enemy.hit(2)` |
| 내장 자료형 함수 | 문자열·리스트·딕셔너리는 `:`로 부른다: `s:upper()`, `l:push(v)`, `d:has(k)`. 모듈 형태 호출 `str.upper(s)`는 없다 (3.10) |
| 문자열 연결 | 문자열끼리 `+` (`..` 없음). 숫자 ↔ 문자열 자동 변환 없음 |
| 문자열 보간 | `` `HP: {hp}/{maxHp}` `` — `{식}`의 값을 `toStr`로 바꿔 끼운다 (1.9, 3.8.2) |
| 복합 대입 | `x += 1`, `s += '!'`, `hp -= dmg` (`+= -= *= /= //= %=`) (3.4) |
| if 식 | `let v = if hp > 0 then 'alive' else 'dead'` (`else` 필수, `end` 없음) (3.8.1) |
| 정수 나눗셈 | `a // b` (내림) |
| 꼬리 호출 | 보장하지 않는다. `return f(x)`도 스택을 쓴다 (3.6) |
| 문자열 | UTF-8 글자 단위 |
| 반복 | `for`, `while` 두 가지 (`repeat … until` 없음). `for v in 리스트`, `for k, v in 딕셔너리`로 바로 돈다. 반복자 함수는 없다 (3.7) |
| 클래스 | `class A(B) … end` 구문. 본문에는 필드 선언 `let hp = 100`과 메서드 `func`만. 선언하지 않은 필드는 만들 수 없다. `_`로 시작하는 멤버는 `self._hp`로만 ([class구문.md](class구문.md)) |
| 모듈 | 파일 확장자 `.sf`. 파일 맨 위에 `import geom`, `import geom (area, Vec as V)` ([import.md](import.md)) |
| 비교 | `==`는 리스트·딕셔너리를 내용으로 비교, 같은 대상인지는 `isSame(a, b)` |
| 문장 구분 | **한 줄에 한 문장.** `;`는 없다. 호출의 `(`는 함수와 같은 줄에 (1.2) |
| 호출 | 항상 괄호로: `f(x)`, `print('hi')`. Lua의 `f'str'`, `f{…}` 줄임은 없다. 리터럴에 바로 접근할 수 있다: `'%d점':format(n)`, `{1, 2}[0]` |
| 없는 것 | 메타테이블, `..`, `..=`, `++`(`--`는 주석), `^`(거듭제곱은 `math.pow(x, y)`), `repeat … until`, `goto`, `continue`, `#`(길이는 `len(x)`), 코루틴, 실행 중 코드 실행(`load`) |

---

## 1. 어휘 구조

### 1.1 문자

- 소스 파일은 **UTF-8**이다. 맨 앞의 BOM은 건너뛴다.
- 이름(식별자)은 ASCII만 쓴다. 한글은 주석과 문자열 안에만 쓴다.

### 1.2 공백과 줄바꿈

- 공백: 스페이스, 탭, 줄바꿈(`\n`, `\r\n`, `\r`), `\f`, `\v`.
- **한 줄에 한 문장.** 같은 블록의 다음 문장은 새 줄에서 시작해야 한다. 같은 줄에 두 문장을 쓰면 컴파일 오류다: `two statements on one line; put each on its own line`.
  - 한 줄 블록은 된다. 블록 안의 문장이 하나면 `if n == 0 then return 1 end`, `func sq(v) return v * v end`처럼 한 줄에 쓴다. 블록 안 문장이 둘 이상이면 여러 줄로 쓴다.
  - 한 문장은 여러 줄에 걸쳐 써도 된다. 긴 식, 리스트·딕셔너리 리터럴, 함수 인자는 중간에서 줄을 바꿀 수 있다.
  - 단 하나, **호출의 `(`는 함수 식과 같은 줄에** 와야 한다. 줄 맨 앞의 `(`는 새 문장의 시작이다. 그래서 `let a = f` 다음 줄의 `(g)()`는 따로 된 호출 문장이다(2.5). import 괄호도 같은 규칙이다([import.md](import.md)).
- **`return`의 값은 `return`과 같은 줄에서 시작한다.** 줄 끝의 `return`은 값이 없는 `return`이다. 그래서 `return` 아래 줄이 반환값으로 읽히는 일이 없다(Lua에서는 읽힌다). 값은 같은 줄에서 시작하면 여러 줄에 걸쳐도 된다.
- `;`는 없다. 문장 구분은 줄바꿈이 한다. `;`가 나오면 컴파일 오류: 문장 사이면 `';' is not used; put each statement on its own line`, 리터럴 안이면 2.3의 메시지.

### 1.3 주석

```lua
-- 줄 끝까지 주석
--[[ 여러 줄
     주석 ]]
```

`--` 바로 뒤에 `[[`가 오면 긴 주석이고 처음 나오는 `]]`에서 끝난다. 아니면 줄 주석이다. 그래서 `----[[`는 줄 주석이다. Lua의 단계 있는 긴 괄호(`--[==[ … ]==]`)는 없다.

### 1.4 이름

```
Name ::= [A-Za-z_][A-Za-z0-9_]*
```

대소문자를 구분한다. 예약어(1.5)는 이름이 될 수 없다.

### 1.5 예약어 (24개)

```
and     break   class   const   do      else    elseif  end
false   for     func    if      import  in      let     nil
not     or      return  self    super   then    true    while
```

- `class`, `self`, `super`도 예약어다. 어디서든 이름으로 쓸 수 없다(`let self = 1`은 오류).
- `self`와 `super`는 클래스 본문의 메서드 안에서만 쓸 수 있다(3.9, [class구문.md](class구문.md) 2.2, 3.4).
- **문맥 낱말**은 `as` 하나다. import 문 안에서만 키워드이고 다른 곳에서는 이름으로 써도 된다([import.md](import.md)).

### 1.6 기호

```
+   -   *   /   //  %
+=  -=  *=  /=  //= %=
==  ~=  <=  >=  <   >   =
(   )   {   }   [   ]
:   ,   .   ...  `
```

- `..`는 없다. `..`가 나오면 컴파일 오류(`'..' is not an operator in SofiaScript; use + for strings`)를 낸다.
- `;`는 기호가 아니다(1.2). 렉서는 알아보기 좋은 오류를 내려고 따로 잡는다.
- `^`는 없다. 거듭제곱은 `math.pow(x, y)`, 제곱은 `x * x`로 쓴다. `^`가 나오면 컴파일 오류(`'^' is not an operator in SofiaScript; use math.pow(x, y)`)를 낸다. 다른 언어에서 `^`는 XOR이기도 해서 뜻이 갈리고, 함수 하나로 충분하다.
- `:`는 내장 자료형 함수 호출(`l:push(v)`, 3.10)에만 쓴다. 클래스 상속은 괄호로 쓴다: `class Enemy(Sprite)`.
- 가장 긴 기호를 먼저 잡는다(`...` > `.`, `==` > `=`, `//=` > `//` > `/=` > `/`).
- `+=` 등 복합 대입 기호는 문장에서만 쓴다(3.4). `++`는 없다(`x += 1`). `--`는 주석이다.
- `` ` ``는 보간 문자열을 연다(1.9).
- `//`는 정수 나눗셈 연산자다. 주석은 `--`이므로 `//`는 주석이 아니다.

### 1.7 숫자

모든 숫자는 64비트 부동소수점이다([언어명세.md](언어명세.md) 1장).

```
Number  ::= Decimal | Hex
Decimal ::= ( Digits [ '.' [Digits] ] | '.' Digits ) [ ('e'|'E') ['+'|'-'] Digits ]
Hex     ::= '0' ('x'|'X') HexDigit { HexDigit }
```

예: `3`, `3.0`, `.5`, `1e3`, `2.5E-2`, `0xff`. 숫자 바로 뒤에 글자가 붙으면 오류다(`3x`).

### 1.8 문자열

```lua
'작은따옴표'   "큰따옴표"   [[긴 문자열]]
```

| 이스케이프 | 뜻 |
|---|---|
| `\n \t \r \a \b \f \v` | 제어 문자 |
| `\\ \" \'` | 문자 그대로 |
| `\` + 줄바꿈 | 줄바꿈 |
| `\u{XXXX}` | 16진 유니코드 코드 포인트 (`\u{AC00}` = `가`) |

- 그 밖의 `\` 조합은 오류다.
- 짧은 문자열 안에 이스케이프 없는 줄바꿈은 오류다.
- 긴 문자열은 `[[`로 열고 **처음 나오는 `]]`에서 닫는다.** 이스케이프를 처리하지 않고, 여는 괄호 바로 뒤의 줄바꿈 하나를 버린다.
- Lua의 단계 있는 긴 괄호(`[==[ … ]==]`)는 없다. `[=`가 나오면 컴파일 오류다(`long brackets with '=' are not supported`). 안에 `]]`가 들어가야 하면 짧은 문자열을 쓴다: `'a]]b'`.
- 결과는 올바른 UTF-8이어야 한다.

### 1.9 보간 문자열

```lua
`HP: {hp}/{maxHp}`          -- 'HP: 35/100'
`{name}님, {len(items)}개`  -- 식은 무엇이든 된다
`중괄호는 \{ \}`             -- '중괄호는 { }'
```

- 백틱(`` ` ``)으로 감싼다. 안의 `{식}` 자리에 그 식의 값을 `toStr`로 바꿔 끼운다([표준함수.md](표준함수.md) 1.2.1). 결과는 문자열이다.
- 이스케이프는 짧은 문자열과 같고, 여기에 `` \` ``, `\{`, `\}`가 더 있다. 글자 그대로의 `{`, `}`는 반드시 이스케이프한다.
- 이스케이프 없는 줄바꿈은 오류다(`\n`을 쓴다). 긴 보간 문자열은 없다.
- `{}`처럼 빈 자리는 컴파일 오류다(`empty interpolation`).
- `{식}` 안에 문자열, 다른 보간 문자열, 리스트·딕셔너리 리터럴을 써도 된다: `` `{'%.1f':format(avg)}점` ``, `` `목록 {{1, 2}}` ``. 단 `{` 바로 뒤의 `{`는 리터럴의 시작이므로 사이를 띄우면 읽기 쉽다: `` `{ {1, 2} }` ``.
- 형식 지정 문법(`{x:.2f}` 같은 것)은 없다. `:`는 내장 자료형 함수 호출이므로 `` `{x:upper()}` ``는 `x:upper()`다. 형식이 필요하면 `'%.2f':format(x)`를 안에 쓴다.

---

## 2. 구문

### 2.1 표기법

`::=` 정의, `|` 선택, `{ X }` 0번 이상, `[ X ]` 생략 가능, `'x'` 기호, 굵은 글씨 예약어. `Name`, `Number`, `String`은 1장의 토큰.

### 2.2 전체 문법

```ebnf
program     ::= { importstat } block             -- import 문은 파일 맨 위에만
importstat  ::= import modpath [ as Name ]
              | import modpath '(' importname { ',' importname } [','] ')'
importname  ::= Name [ as Name ]
modpath     ::= Name { '.' Name }
block       ::= { stat } [ laststat ]               -- 문장마다 새 줄 (1.2)

stat        ::= varlist '=' explist
              | var compop exp                              (복합 대입, 3.4)
              | call
              | do block end
              | while exp do block end
              | if exp then block { elseif exp then block } [ else block ] end
              | for Name '=' exp ',' exp [ ',' exp ] do block end
              | for Name [ ',' Name ] in exp do block end
              | func Name funcbody                          (지역 함수 선언, 3.3)
              | let namelist [ '=' explist ]
              | const namelist '=' explist
              | classdecl                                   (class구문.md)

laststat    ::= return [ explist ] | break

varlist     ::= var { ',' var }
var         ::= Name | prefixexp '[' exp ']' | prefixexp '.' Name
namelist    ::= Name { ',' Name }
explist     ::= exp { ',' exp }

exp         ::= ifexp | opexp
ifexp       ::= if exp then exp { elseif exp then exp } else exp      (if 식, 3.8.1)
opexp       ::= nil | false | true | Number | String | Interp | '...'
              | func funcbody
              | prefixexp
              | list | dict
              | opexp binop opexp
              | unop opexp

prefixexp   ::= var | call | '(' exp ')' | String | Interp | list | dict
              | self                                    (메서드 안에서만)
call        ::= prefixexp args
              | prefixexp ':' Name args                 (내장 자료형 함수, 3.10)
              | super '.' Name args                     (메서드 안에서만, class구문.md 3.4)
args        ::= '(' [ explist ] ')'

funcbody    ::= '(' [ parlist ] ')' block end
parlist     ::= namelist [ ',' '...' ] | '...'

list        ::= '{' [ exp { fieldsep exp } [ fieldsep ] ] '}'
dict        ::= '{' '=' '}'
              | '{' dictfield { fieldsep dictfield } [ fieldsep ] '}'
dictfield   ::= Name '=' exp | '[' exp ']' '=' exp
fieldsep    ::= ','

binop       ::= '+' | '-' | '*' | '/' | '//' | '%'
              | '<' | '<=' | '>' | '>=' | '==' | '~='
              | and | or
unop        ::= '-' | not
compop      ::= '+=' | '-=' | '*=' | '/=' | '//=' | '%='
Interp      ::= '`' { 글자 | 이스케이프 | '{' exp '}' } '`'     (1.9)
```

Lua 문법에서 달라진 곳:

- `local` 대신 `let`, `const` 문장이 있다.
- `prefixexp ':' Name args`는 Lua의 메서드 호출이 아니라 **내장 자료형 함수 호출**이다(3.10). 메서드 정의 `funcname ':' Name`은 없다.
- `;`가 없다. 문장은 줄로 나눈다(한 줄에 한 문장, 1.2).
- `tableconstructor`가 `list`와 `dict`로 나뉜다. 원소 구분자는 `,`만 된다.
- 일반 `for`는 이름이 1~2개이고 `in` 뒤에 식이 **하나**다(3.7).
- `func a.b.f() … end`처럼 필드에 함수를 정의하는 문장은 없다. `a.b.f = func() … end`로 대입한다(3.9).
- `..` 연산자가 없다.
- 복합 대입 `var compop exp`가 있다(문장만, 대상 하나, 3.4).
- if 식 `if … then … else …`가 있다. 연산자의 피연산자로 쓰려면 괄호로 감싼다(`opexp`에는 `ifexp`가 없다, 3.8.1).
- 보간 문자열 `Interp`가 있다(1.9).

### 2.3 리스트와 딕셔너리 리터럴 읽기

`{`를 만나면 첫 항목으로 종류를 정한다.

| 처음 나온 것 | 종류 |
|---|---|
| `}` (바로 닫힘) | 빈 리스트 `{}` |
| `=` 다음 `}` | 빈 딕셔너리 `{=}` |
| `Name '='` 또는 `'[' exp ']' '='` | 딕셔너리 |
| 그 밖의 식 | 리스트 |

- 한 리터럴 안에서 종류가 섞이면 컴파일 오류다: `{1, x = 2}` → `cannot mix list items and dict fields`.
- **원소 구분자는 `,` 하나뿐이다.** Lua와 달리 `;`는 리터럴 안에서 쓸 수 없다(컴파일 오류). MATLAB식 행 구분(`{1, 2; 3, 4}`)으로 쓴 경우를 위해 메시지가 행 리스트를 알려 준다: `';' cannot separate items; for rows write {{1, 2}, {3, 4}}`.
- 딕셔너리에서 같은 키를 두 번 쓰면 컴파일 오류다(`{x = 1, ['x'] = 2}`도 같은 키). 계산한 키(`[k]`)가 겹치면 리터럴을 만들 때 실행 오류다(`duplicate key 'x' in dict literal`). 같은 키를 덮어쓰려면 만든 뒤에 대입한다.
- 딕셔너리 키는 문자열만 된다. 리터럴의 `[exp]`가 문자열이 아닌 상수(`[1] = …`, `[true] = …`)면 컴파일 오류, 계산한 값이 문자열이 아니면 실행 오류다.
- `Name '='`를 알아보려면 토큰을 두 개 미리 본다(`x = 1`과 `x == 1`을 구분).

### 2.4 연산자 우선순위

아래로 갈수록 먼저 묶인다.

| 순위 | 연산자 | 결합 |
|---|---|---|
| 1 | `or` | 왼쪽 |
| 2 | `and` | 왼쪽 |
| 3 | `<` `>` `<=` `>=` `~=` `==` | 왼쪽 |
| 4 | `+` `-` | 왼쪽 |
| 5 | `*` `/` `//` `%` | 왼쪽 |
| 6 | `not` `-` (단항) | |

- if 식은 표 밖이다. 식 전체 자리에만 오고, 갈래마다 식을 끝까지 읽는다: `if a then 1 else 2 + 3`의 `else` 갈래는 `2 + 3`. 연산자 옆에 두려면 괄호: `(if a then 1 else 2) + 3`, `1 + (if a then 2 else 3)`.
- `a < b < c`는 `(a < b) < c`로 묶이고, 실행하면 불리언과 숫자 비교라 오류다. 컴파일러가 **경고**한다.
- `a and false or c`, `a and nil or c`처럼 `and` 바로 뒤가 `false`·`nil` 리터럴이고 그 뒤에 `or`가 오면 컴파일러가 **경고**한다: `'and false or' always gives the or side; use an if expression`. `and`가 거짓을 내면 언제나 `or` 쪽으로 넘어가기 때문이다.
- `not a == b`는 `(not a) == b`로 묶인다. 거의 언제나 `not (a == b)`(= `a ~= b`)를 뜻한 실수이므로 컴파일러가 **경고**한다.
- 우선순위 오르기 구현값(왼쪽, 오른쪽): `+ -` (4, 4), `* / // %` (5, 5), 비교 (3, 3), `and` (2, 2), `or` (1, 1), 단항 6.

### 2.5 파서를 만들 때의 주의점

**1) 왼쪽 재귀 없애기.**

```ebnf
primaryexp  ::= Name | '(' exp ')' | String | Interp | list | dict
suffixedexp ::= primaryexp { '.' Name | '[' exp ']' | args | ':' Name args }
```

문장 위치에서 `suffixedexp` 다음이 `=` 또는 `,`이면 대입문, 복합 대입 기호(`+=` 등)면 복합 대입문이다. 대입 대상은 `Name`, `.Name`, `[exp]`로 끝나야 한다. 그렇지 않으면 마지막 접미사가 호출이어야 한다.

**2) 식만 있는 문장은 함수 호출만 된다.** `x + 1`만 있는 줄은 오류다.

**3) `return`과 `break`는 블록의 마지막 문장이어야 한다.** 뒤에 문장이 있으면 컴파일 오류: `unreachable code after 'return'; delete it or put the return inside an if`.

**4) 줄 규칙.** 파서는 토큰마다 줄 번호를 들고 다닌다. 검사는 세 가지뿐이다.

- 문장을 하나 읽은 뒤, 같은 블록에서 다음 문장의 첫 토큰이 앞 문장의 마지막 토큰과 같은 줄이면 오류(`two statements on one line; put each on its own line`). 블록을 닫는 `end`·`else`·`elseif`는 문장이 아니므로 같은 줄에 와도 된다. 클래스 본문의 멤버도 같다.
- `suffixedexp`에서 `args`의 `(`가 앞 토큰과 다른 줄에 있으면 접미사로 읽지 않고 식을 끝낸다. 그래서 Lua의 "모호한 호출"이 생기지 않는다.
- `return` 바로 다음 토큰이 다른 줄에 있으면 값이 없는 `return`으로 읽는다.

```lua
let a = f
(g)()          -- 두 문장: let a = f, 그리고 (g)() 호출
```

**5) `...`는 가변 인자 함수 안에서만** 쓴다. 파일의 최상위는 가변 인자 함수가 아니다.

**6) 문법 설탕.**

| 쓴 것 | 같은 뜻 |
|---|---|
| `a.name` | 딕셔너리는 `a['name']`, 객체는 필드·메서드, 모듈은 내보낸 이름. 클래스에 쓰면 오류 (3.9) |
| `func f() … end` | 지역 함수 선언. 다시 대입할 수 없고, 같은 블록 안에서 끌어올려진다 (3.3) |

### 2.6 추상 구문 트리 (권장)

| 구분 | 노드 |
|---|---|
| 문장 | `Let(names, exps)`, `Const(names, exps)`, `Assign(targets, exps)`, `CompoundAssign(target, op, exp)`, `CallStat`, `Do`, `While`, `If`, `NumFor(var, start, limit, step, block)`, `ForIn(names, exp, block)`, `FuncDecl(name, func)`, `Class(...)`, `Return`, `Break` |
| 식 | `Nil`, `True`, `False`, `Number`, `String`, `Vararg`, `Func(params, isVararg, block)`, `ListLit(items)`, `DictLit(keys, values)`, `BinOp`, `UnOp`, `And`, `Or`, `Paren`, `IfExp(conds, values, elseValue)`, `Interp(parts)` (문자열 조각과 식이 번갈아) |
| 이름·접근 | `Local(slot)`, `Upval(index)`, `Builtin(name)`, `Dot(obj, name)`, `Index(obj, key)`, `Call(fn, args)`, `DotCall(obj, name, args)`, `ColonCall(value, name, args)` |

- 전역이 없으므로 이름은 컴파일할 때 모두 `Local`, `Upval`, `Builtin`(미리 준비된 이름) 중 하나로 정해진다.
- `a.f(args)`는 `Call(Dot(a, 'f'), args)`가 아니라 `DotCall`로 만든다. `a`를 한 번만 계산하고, `f`를 객체의 필드에서 찾았는지 클래스에서 찾았는지로 `self`를 넘길지 정해야 하기 때문이다(3.9).

---

## 3. 의미 규칙

자료형별 규칙은 [언어명세.md](언어명세.md)에 있다. 여기서는 문장과 식의 의미를 정한다.

### 3.1 이름과 범위

- 이름은 **지역 → 바깥 함수의 지역(업밸류) → 미리 준비된 이름** 순서로 찾는다.
- 미리 준비된 이름: 표준 함수와 모듈([표준함수.md](표준함수.md)), 그리고 호스트가 등록한 이름(5장). **읽기만** 된다.
- 어디에도 없는 이름은 **컴파일 오류**다(읽기, 쓰기 모두). `undeclared variable 'scroe'`.
- 메서드 안에서는 지역 이름이 아닌 맨 이름이 그 클래스의 필드·메서드 이름과 같으면 컴파일 오류다(`'speed' is a field; write self.speed`). 필드·메서드는 언제나 `self.`로 쓴다([class구문.md](class구문.md) 3.2).
- `let`·`const` 이름은 **다음 문장부터** 보인다. `let x = x`의 오른쪽 `x`는 바깥 것이다.
- 블록(`do`, `while`, `if`, `for`, `func` 본문)마다 범위가 새로 생긴다.
- 같은 범위에 같은 이름을 다시 선언하면 오류, 안쪽 범위에서 바깥 지역 이름을 가리면 경고다.
- **미리 준비된 이름(표준 함수·모듈, 호스트가 등록한 이름)과 같은 이름을 선언하면 경고**다: `'list' shadows a built-in name`. 오류가 아니다.
  - 해당하는 선언: `let`, `const`, `func Name`, `class Name`, 함수 매개변수, `for` 변수, `import … as`, 괄호 import로 가져온 이름(`import m (print)`).
  - 그 범위 안에서는 선언한 지역 이름이 쓰이고, 미리 준비된 `list` 모듈은 보이지 않는다.
  - `:` 호출은 이름을 거치지 않으므로 영향이 없다: `let list = {3, 1}` 뒤에도 `list:sort()`는 된다. 가려져서 못 쓰게 되는 것은 `list.push`처럼 함수를 값으로 꺼내는 일뿐이다.
  - 객체 필드·딕셔너리 키는 이름이 아니므로 경고도 없다: `self.list`, `{str = 'a'}`.
  - 미리 준비된 이름에 **대입**하는 것(`print = nil`, 선언 없이)은 여전히 컴파일 오류다(3.4).
  - 예외로 `global`만은 선언할 수 없다(아래).
- **공용 딕셔너리 `global`**: 사용자가 모든 파일에서 함께 쓰는 값은 미리 준비된 딕셔너리 `global`에 키로 넣는다.
  - `global`은 프로그램 시작 때 빈 딕셔너리 `{=}`이고 모든 파일이 **같은 딕셔너리**를 본다. `type(global)`는 `'dict'`.
  - 읽기·쓰기는 보통 딕셔너리와 같다: `global.score = 0`, `global.score += 10`, `global['best time'] = 12.5`. 없는 키를 읽으면 실행 오류이므로 `global:get('score', 0)`, `global:has('score')`를 쓴다.
  - 이름 찾기와는 **무관하다.** `global.score`를 만들어도 그냥 `score`라고 쓰면 여전히 `undeclared variable 'score'`다(컴파일 때 이름을 확인하는 규칙이 유지된다).
  - `global` 자체에는 대입할 수 없고, `global`이라는 이름으로 선언할 수도 없다(`global = {=}`, `let global` → 컴파일 오류). 어느 파일 어느 범위에서든 `global`이 같은 딕셔너리이게 하려는 것이다. 내용은 바꿀 수 있고, `freeze(global)`로 잠글 수도 있다.
  - 호스트도 `global`을 읽고 쓸 수 있다(저장 데이터, 설정 넘기기 등).
  - 권장: 값과 함수를 나누는 기본 방법은 `import`다. `global`은 점수·설정처럼 여러 파일이 **함께 바꾸는 상태**에만 쓴다.
- **클로저**: 안쪽 함수는 바깥 지역 변수를 참조로 잡는다. 반복문 변수는 반복마다 새로 만든다.

### 3.2 `let`과 `const`

- `let a, b = 1, 2`: 값이 모자라면 `nil`, 남으면 버린다. `let a`는 `nil`.
- `const`는 값을 반드시 준다. 그 이름에 다시 대입하면 컴파일 오류다. 이름만 고정되고 리스트·딕셔너리 내용은 바꿀 수 있다.
- 리터럴과 그 산술식만으로 된 `const`는 컴파일할 때 값을 계산해 넣는다.

### 3.3 함수 선언

```lua
func add(a, b) return a + b end              -- 지역 함수 선언
let twice = func(x) return x * 2 end         -- 람다 (함수 값을 변수에)
player.update = func(e) … end                -- 필드에 함수 대입 (선언이 아님)
```

| 규칙 | 내용 |
|---|---|
| 범위 | `func foo()`는 그 블록의 **지역 이름** `foo`를 만든다. 전역 함수는 없다 |
| 다시 대입 | **안 된다** (`const`처럼). `foo = …`는 컴파일 오류. 바꿔 끼울 함수는 `let f = func … end` |
| 중복 | 같은 블록에 같은 이름(다른 `func`, `let`, `const`, `class`)이 있으면 컴파일 오류. 안쪽 블록에서 바깥 지역 이름을 가리거나 미리 준비된 이름(`print`, `list` 등)과 같은 이름이면 경고 (3.1) |
| 순서 | 같은 블록의 `func`·`class` 이름은 **블록 어디서나** 보인다(끌어올림). 서로 부르는 함수, 서로를 만드는 클래스를 순서와 상관없이 쓸 수 있다. `class`는 선언문이 실행될 때 만들어지므로, 그 전에 실제로 쓰면 실행 오류다(`class 'Bullet' used before its declaration`) |
| `let`·`const` | 함수 안에서도 **위에 선언된 것만** 보인다(다른 곳과 같은 규칙). 함수보다 아래에 선언된 `let`을 쓰면 컴파일 오류: `'limit' is declared below function 'f'; move it above`. 위에 선언됐어도, 끌어올린 함수가 그 선언문이 **실행되기 전에** 불려서 읽으면 실행 오류다: `'debug' used before its declaration` (클래스와 같은 규칙) |
| 람다 | `let f = func … end`. 이름 `f`는 다음 문장부터 보이므로 람다 본문에서 `f`를 부를 수 없다(재귀는 선언문으로) |
| `let func` | 없다(컴파일 오류) |

```lua
print(isEven(10))                -- 가능: 아래 선언이 끌어올려진다

func isEven(n)
    if n == 0 then return true end
    return isOdd(n - 1)
end
func isOdd(n)
    if n == 0 then return false end
    return isEven(n - 1)
end
```

조건에 따라 다른 함수를 쓰려면 람다를 대입한다. `if` 블록 안의 `func speed()`는 그 블록의 지역이라 밖에서 보이지 않는다.

```lua
let speed = if hard then func() return 10 end else func() return 5 end
```

```lua
print(f())              -- 실행 오류: 'debug' used before its declaration
let debug = true
func f() return debug end
```

구현(끌어올림): 블록을 컴파일할 때 먼저 그 블록의 `func Name` 선언을 모아 지역 칸을 잡고, 블록 시작 코드에서 클로저를 만든다. 함수가 같은 블록의 `let`을 업밸류로 잡으려면 그 `let`이 함수 선언보다 위에 있어야 한다(위 규칙). 끌어올린 함수가 잡는 칸은 "아직 선언 전" 표시로 시작하고 선언문이 실행될 때 값이 들어간다. 표시가 남은 칸을 읽으면 오류를 낸다. 클래스 이름 칸도 같은 방식이다.

### 3.4 대입

- 오른쪽 식을 **모두 계산한 뒤** 왼쪽에 대입한다. `a, b = b, a`가 된다.
- 대입 대상은 `let` 변수, 리스트 원소(`l[i]`, 범위 안), 딕셔너리 키(`d.k`, `d[k]`, 없으면 새로 생김), 객체 필드(`o.f`, 클래스에 선언된 것만)다.
- `const` 이름, 미리 준비된 이름, 선언하지 않은 이름에는 대입할 수 없다(컴파일 오류).
- 딕셔너리에 `nil`을 대입하면 오류다(`d:remove(k)`로 지운다).

**복합 대입** `a op= e`

| 기호 | 뜻 |
|---|---|
| `+=` | `a = a + (e)`. 문자열끼리면 연결: `s += '!'` |
| `-=` `*=` `/=` `//=` `%=` | `a = a op (e)` |

- 오른쪽은 괄호로 감싼 것처럼 계산한다: `x *= 1 + 2`는 `x = x * (1 + 2)`.
- 대상을 가리키는 부분은 **한 번만** 계산한다: `t[f()] += 1`에서 `f`는 한 번 불린다. 순서는 ① 대상의 그릇과 키 → ② 지금 값 읽기 → ③ 오른쪽 식 → ④ 연산 → ⑤ 쓰기.
- 대상은 하나, 오른쪽 식도 하나다(`a, b += 1`은 문법 오류). 오른쪽이 여러 값을 돌려주면 첫 값만 쓴다.
- **문장**이다. 식 안에 쓸 수 없다(`let y = (x += 1)`은 문법 오류). 값을 돌려주지 않는다.
- 대상 규칙은 보통 대입과 같다: `const`·함수 선언 이름·import 이름·미리 준비된 이름에는 쓸 수 없다(컴파일 오류).
- 먼저 읽으므로 없는 키·범위 밖 인덱스는 오류다: `d.hits += 1`에서 키 `'hits'`가 없으면 `key 'hits' not found in dict`. 처음 값이 필요하면 `d.hits = d:get('hits', 0) + 1`.
- `..=`, `++`, `--`(주석이다)는 없다.

### 3.5 다중 반환값과 가변 인자

| 위치 | 여러 값을 돌려주는 호출이나 `...`의 결과 |
|---|---|
| 식 목록의 **마지막** (대입 오른쪽, 인자, `return`, 리스트 리터럴의 마지막 원소) | **모든 값**으로 펼친다 |
| 식 목록의 중간 | 첫 값 하나 |
| 괄호 `(f())` | 첫 값 하나 (없으면 `nil`) |
| 다른 식 안 (`f() + 1`) | 첫 값 하나 |

- `{...}`는 받은 인자들의 리스트다(`nil`도 원소). `len({...})`가 개수다.
- `unpack(l)`은 리스트를 여러 값으로 펼친다.
- 딕셔너리 리터럴의 값 자리에서는 펼치지 않는다(첫 값 하나).
- 규칙은 Lua와 같다: **맨 끝 자리에서만 펼쳐진다.** 덤 값이 딸려 나오는 실수를 막으려고, 표준 함수는 값을 하나만 돌려주는 것이 원칙이다. 여러 값을 돌려주는 표준 함수는 `s:match`, `pcall`, `unpack`뿐이다([표준함수.md](표준함수.md)).

### 3.6 함수 호출

- 함수식을 먼저, 그다음 인자를 왼쪽부터 계산한 뒤 호출한다.
- 인자가 모자라면 `nil`, 남으면 버린다(가변 인자 함수는 `...`로 받는다).
- 꼬리 호출은 보장하지 않는다. `return f(x)`도 다른 호출과 같이 스택을 쓴다. 그래서 재귀가 얼마나 깊이 갈 수 있는지는 `return` 모양과 상관없고, 오류가 나면 호출 경로가 모두 보인다(Lua와 다른 점). 인터프리터가 속으로 최적화할 수는 있지만 코드는 그것에 기대면 안 된다.
- 호출 깊이 한계를 넘으면 `stack overflow; check for recursion that never stops` 오류.
- **스타일: 반복문으로 되는 일은 반복문으로 한다.** 재귀는 깊이를 미리 모르는 나무 구조(리스트 안의 리스트, 메뉴 트리)와 탐색(칠하기, 순열, 퍼즐 풀이)에 쓴다. 재귀하는 함수는 `func`로 선언한다(람다는 자기 이름을 부를 수 없다, 3.3).

### 3.7 반복문

**숫자 `for`**

```lua
for i = 1, 10 do … end                 -- 1부터 10까지 (끝값 포함)
for i = 10, 0, -2 do … end
```

- 시작, 끝, 간격(기본 1)은 반복 전에 한 번만 계산하고 숫자여야 한다. 간격이 0이면 오류.
- 끝값을 **포함**한다(`for i = 1, 3`은 1, 2, 3).
- **스타일: 리스트·문자열을 돌 때는 일반 `for`를 쓴다.** 번호가 필요하면 `for i, v in l`. 숫자 `for`는 **숫자 범위**를 돌 때 쓴다: 횟수 세기(`for i = 1, n`), 좌표(`for y = 0, H - 1`), 뒤에서부터 지우기(`for i = len(l) - 1, 0, -1`). 이렇게 하면 0부터 세는 번호와 끝값 포함 규칙이 부딪히는 `len(l) - 1`을 쓸 일이 거의 없다.
- 숫자를 차례로 도는 반복은 숫자 `for` 하나뿐이다(`range` 함수는 없다).
- 반복 변수는 반복마다 새 지역이다. 블록 안에서 바꿔도 반복 횟수는 그대로다.

**일반 `for`**

```lua
for v in l do … end            -- 리스트: 값
for i, v in l do … end         -- 리스트: 번호(0부터), 값
for k, v in d do … end         -- 딕셔너리: 키, 값 (넣은 순서)
for k in d:keys() do … end     -- 딕셔너리의 키만: 키 리스트를 돈다
for ch in s do … end           -- 문자열: 글자
for i, ch in s do … end        -- 문자열: 번호, 글자
```

`in` 뒤의 식을 한 번 계산하고 종류에 따라 돈다.

| 종류 | 이름 1개 | 이름 2개 |
|---|---|---|
| 리스트 | 값 | 번호, 값 |
| 딕셔너리 | **오류**: `a dict needs two loop names; use for k, v in d, or for k in d:keys()` | 키, 값 |
| 문자열 | 글자 | 번호, 글자 |
| 함수 | **오류**: `cannot loop over a func; did you mean getEnemies()?` | |
| 그 밖 | **오류**: `cannot loop over a num` | |

- 리스트를 도는 중에 길이를 바꾸거나 딕셔너리 키를 넣고 빼면 **오류**다. 값을 바꾸는 것은 된다.
- **이름이 하나면 언제나 "값"이다**(리스트의 원소, 문자열의 글자). 딕셔너리는 키와 값 중 무엇을 줄지 갈리므로 이름 둘로만 돈다. 키만 필요하면 `d:keys()`를 돈다.
- **반복자 함수는 없다.** `in` 뒤에 함수가 오면 오류다. 함수를 부르는 괄호를 빠뜨린 실수(`for e in getEnemies do`)가 무한 루프가 되지 않게 하려는 것이다. 메시지의 `getEnemies()`는 소스의 식을 그대로 보여 준다. 값을 차례로 만들어야 하면 리스트를 만들어 돌려주거나 `while`로 쓴다.

```lua
func countdown(n)
    let out = {}
    for i = n, 1, -1 do out:push(i) end
    return out
end
for v in countdown(3) do print(v) end    -- 3, 2, 1
```

**`while`**

```lua
while cond do … end
```

조건이 참인 동안 반복한다. 조건은 매번 반복 **전에** 본다. 한 번은 꼭 실행해야 하는 반복은 다음처럼 쓴다.

```lua
while true do
    let n = readInput()
    if n > 0 then break end
end
```

**반복문은 `for`와 `while` 두 가지뿐이다.** Lua의 `repeat … until`은 없다.

**`break`**는 가장 안쪽 `for`·`while`을 빠져나간다. **`if`**는 보통의 의미다.

### 3.8 연산

| 연산 | 규칙 |
|---|---|
| `+` | 숫자끼리 덧셈, **문자열끼리 연결**. 그 밖은 오류 |
| `- * / // %`, 단항 `-` | 숫자끼리만. `/`는 실수 나눗셈, 0으로 나누면 `inf`/`nan`. `//`·`%`는 0으로 나누면 오류 |
| `//` | 정수 나눗셈 `math.floor(a / b)`. 숫자끼리만. **0으로 나누면 오류** (`integer division by zero`) |
| `==`, `~=` | 종류가 다르면 같지 않다. 숫자·문자열·불리언·`nil`은 값, **리스트·딕셔너리는 내용**(안쪽까지), 객체·클래스·함수는 같은 대상인지. 같은 대상인지는 `isSame(a, b)` ([언어명세.md](언어명세.md) 8.1) |
| `< <= > >=` | 숫자끼리, 문자열끼리만 |
| `and`, `or` | 짧은 평가. 피연산자 자체를 돌려준다. 거짓은 `false`와 `nil`뿐 |
| `not` | 불리언 |
| `len(x)` | 길이는 연산자가 아니라 함수다. 문자열은 글자 수, 리스트는 원소 수, 딕셔너리는 키 수. 그 밖은 오류. `#`는 없다 |

### 3.8.1 if 식

```lua
let label = if isOn then 'ON' else 'OFF'
let grade = if score >= 90 then 'A' elseif score >= 80 then 'B' else 'C'
let drop = if isBoss then false else true       -- isBoss and false or true는 틀린 값(true)을 낸다
```

- 조건을 위에서부터 보고, 참인 첫 갈래의 식 **하나만** 계산한다. 나머지 갈래는 계산하지 않는다.
- `else`는 반드시 있어야 한다(`if expression needs 'else'`). `end`는 쓰지 않는다.
- 갈래마다 값 하나다. 여러 값을 돌려주는 호출은 첫 값만 쓴다.
- 문장 맨 앞의 `if`는 언제나 `if` **문**이다. if 식은 식 자리(대입 오른쪽, 인자, `return`, 리스트·딕셔너리 원소, 괄호 안)에만 온다.
- 연산자의 피연산자로 쓰려면 괄호로 감싼다: `(if a then 1 else 2) + 3`. `1 + if a then 2 else 3`은 문법 오류(2.4).
- `a and b or c`는 `b`가 `false`나 `nil`이면 `c`를 돌려준다. 값을 고를 때는 if 식을 쓴다.

### 3.8.2 문자열 보간

```lua
let hp, maxHp = 35, 100
print(`HP: {hp}/{maxHp} ({hp * 100 // maxHp}%)`)    -- HP: 35/100 (35%)
```

- `` `…{e}…` ``는 `'…' + toStr(e) + '…'`와 같다. `{e}`는 왼쪽부터 차례로 계산한다.
- `toStr` 규칙을 따른다: 숫자 `%.14g`, 리스트·딕셔너리는 `{…}` 모양, 객체는 `toStr()` 결과([표준함수.md](표준함수.md) 1.2.1). 그래서 숫자를 붙일 때 `toStr`을 직접 쓸 일이 줄어든다.
- `{e}`가 여러 값을 돌려주면 첫 값만 쓴다.
- 결과는 보통 문자열이다. 자리가 없는 보간 문자열(`` `abc` ``)은 `'abc'`와 같다.
- **스타일: 값을 끼워 넣는 문자열은 보간이 기본이다.** `'%.1f':format(x)`는 소수점 자리수·폭 같은 **형식**이 필요할 때만, `+`는 문자열끼리 이을 때만 쓴다. `'점수: ' + toStr(n)`보다 `` `점수: {n}` ``.

구현: 어휘 분석기는 `` ` ``를 만나면 `{`까지의 글자를 `InterpBegin(text)` 토큰으로 내고, 그 뒤는 보통 토큰으로 읽는다. `{`/`}` 깊이를 세다가 이 자리를 연 `{`에 짝이 되는 `}`를 만나면 다시 글자를 읽어 `InterpMid(text)` 또는 `InterpEnd(text)`를 낸다. 보간이 겹칠 수 있으므로 깊이는 스택으로 둔다. 실행 코드는 조각들을 `toStr`로 바꿔 한 번에 잇는다(중간 문자열을 만들지 않는다).

### 3.9 점(`.`) 접근과 메서드

Sofia에는 메서드용 `:`가 없다. **메서드는 클래스로 만든 객체에만 있고, 클래스 본문에서만 정의한다.** 문자열·리스트·딕셔너리를 다루는 함수는 모두 모듈(`str`, `list`, `dict`)에 있고 `:`로 부른다(3.10). `a.name`의 뜻은 `a`의 종류로 정해진다.

**읽기 `a.name`**

| `a`의 종류 | 뜻 |
|---|---|
| 딕셔너리 | 키 `'name'`의 값. 없으면 오류 |
| 객체 | 객체의 필드 → 클래스의 메서드(부모까지) 순서로 찾는다. 없으면 오류. 메서드면 **묶인 메서드**(아래) |
| 클래스 | **오류**: 클래스에는 필드가 없다 (`class 'Enemy' has no fields; use an obj field or a module-level name`) |
| 리스트, 문자열, 그 밖 | **오류**: 필드가 없다. 이름이 그 자료형의 모듈 함수면 `:` 형태를 알려 준다: `list value has no field 'push'; use l:push(...)` (3.10.2) |

**호출 `a.name(args)`** (AST의 `DotCall`)

| `a`의 종류 | 호출 |
|---|---|
| 객체 | 클래스에서 찾은 **메서드**면 `self = a`로 부른다. 객체 필드에 넣은 함수면 그대로 `f(args)` |
| 딕셔너리 | 키의 함수를 그대로 `f(args)` (`d.f(x)`) |
| 모듈 | 내보낸 함수를 그대로 `f(args)` (`math.floor(x)`, `geom.area(2)`). 모듈은 값이 아니라 이름 묶음이다 |
| 그 밖 | 오류 (위 읽기와 같다) |

**정리: `self`가 넘어가는 것은 클래스에 정의된 메서드를 객체로 부를 때뿐이다.** 이것은 실행 중 함수 값의 종류가 아니라 **어디서 찾았는지**로 정해진다.

- 호출 노드는 `a`를 **한 번만** 계산한다.

**묶인 메서드**: 메서드를 부르지 않고 값으로 꺼내면(`let f = enemy.hit`) `enemy`가 묶인 함수가 된다. `f()`는 `enemy.hit()`과 같다. 같은 객체에서 같은 메서드를 꺼내면 언제나 **같은 값**이므로 `enemy.hit == enemy.hit`은 `true`다(객체가 한 번 만든 묶인 함수를 기억해 둔다).

**필드에 함수 넣기 `a.name = func(params) … end`**

- 보통의 대입이다. 들어가는 것은 **보통 함수**이고 `self`가 없다. `func a.name() … end` 같은 줄임 문장은 없다(컴파일 오류: `use a.name = func(...) ... end`). 그래서 `func`로 시작하는 정의는 언제나 지역 함수(블록 안) 또는 메서드(클래스 본문 안)다.
- `a`가 딕셔너리면 키에 들어간다. 객체면 **클래스에 선언된 필드**에만 넣을 수 있다(선언하지 않은 필드는 오류). 클래스면 오류다(`class 'Enemy' cannot be changed`, [class구문.md](class구문.md) 3.1).
- 객체마다 다른 함수가 필요하면 그 자리를 필드로 선언해 둔다(`let onClick`). 필드에 든 함수는 `self` 없이 불리므로 객체는 바깥 이름으로 가리킨다([class구문.md](class구문.md) 3.5).
- 메서드에는 대입할 수 없다(`cannot assign to method 'hit' of Enemy`). 필드와 메서드는 이름이 겹치지 않는다.
- `self`는 예약어이고 클래스 본문의 메서드(와 그 안의 중첩 함수) 안에서만 쓸 수 있다. 그 밖에서 쓰면 컴파일 오류다(`'self' can only be used inside a method`).
- **`_`로 시작하는 이름은 `self._이름`으로만** 쓴다(숨긴 멤버, [class구문.md](class구문.md) 3.10). `.` 뒤의 이름이 `_`로 시작하는데 앞이 `self`나 `super`가 아니면 컴파일 오류다: `'_hp' is private; use self._hp in a method, or d['_hp'] for a dict key`. 자료형을 보지 않고 모양만 보므로 딕셔너리도 같다(`_` 키는 `d['_x']`). 앞이 모듈 이름이면(모듈 이름은 컴파일 때 언제나 안다) 모듈 메시지 `'_cache' is private to module 'geom'`를 낸다([import.md](import.md) 3장).

### 3.10 콜론(`:`) 호출: 내장 자료형 함수

`x:f(args)`는 **`x`의 자료형에 맞는 모듈(`str`·`list`·`dict`)의 함수 `f`를 `x`와 `args`로 부른다.** 문자열·리스트·딕셔너리 함수를 부르는 **유일한 방법**이다. Lua의 메서드 호출과 모양은 같지만 뜻은 다르다.

| `x`의 자료형 | `x:f(args)`의 뜻 | 예 |
|---|---|---|
| 문자열 | `str` 모듈의 `f` | `name:trim():upper()` |
| 리스트 | `list` 모듈의 `f` | `enemies:push(e)`, `scores:sort()` |
| 딕셔너리 | `dict` 모듈의 `f` | `opt:get('size', 50)`, `d:has('x')` |
| 객체 | **오류**: `obj value cannot use ':'; use enemy.hit(...)` | 객체 메서드는 `.`로 |
| 숫자, 불리언, `nil`, 함수, 클래스 | **오류**: `num value has no functions` | |

- 함수 이름 확인은 3.10.1, 기호를 잘못 골랐을 때의 메시지는 3.10.2.
- `x`는 한 번만 계산한다. 결과를 이어 부를 수 있다: `cells:slice(0, W):join('')`.
- `:` 뒤에는 **반드시 호출이 온다.** `let f = l:push`는 문법 오류다. 함수를 값으로 넘길 때는 모듈에서 꺼낸다: `names:map(str.upper)`.
- **모듈 이름으로 부르는 형태는 없다.** `str.upper(s)`, `list.push(l, v)`처럼 첫 인자가 그 자료형인 함수를 모듈 이름으로 부르면 컴파일 오류다(`cannot call str.upper(s) by module name; use s:upper()`). 모듈 이름은 함수를 값으로 꺼낼 때(`str.upper`)와 값을 첫 인자로 받지 않는 `str.fromCode(...)`에만 쓴다. 한 가지 일에 한 가지 방법을 두려는 것이다.
- 딕셔너리는 `.`가 키 읽기이므로, `d.has`는 키 `'has'`이고 `d:has(k)`는 딕셔너리 함수 `has`다. `:`와 `.`가 겹치지 않는다.
- 리터럴에 바로 쓸 수 있다: `'a,b':split(',')`, `{1, 2}:contains(1)`, `'%d점':format(n)`.

#### 3.10.1 함수 이름 확인

`str`·`list`·`dict` 모듈의 함수 목록은 고정이므로, `x:f()`의 `f`는 **컴파일할 때** 확인한다.

| 경우 | 언제 | 메시지 |
|---|---|---|
| `f`가 세 모듈 어디에도 없다 (`l:pushh(v)`, `enemy:hit(1)`). 받는 쪽이 리터럴이면 아래 두 줄이 먼저다 | **컴파일** | `no str/list/dict function named 'pushh'; did you mean 'push'? for an obj method use l.pushh(...)` |
| 받는 쪽이 리터럴이고 그 자료형 모듈에 `f`가 없다 (`'abc':push(1)`) | **컴파일** | `str value has no function 'push'` |
| 받는 쪽이 숫자·불리언·`nil` 리터럴 (`(5):floor()`) | **컴파일** | `num value has no functions` |
| `f`는 어느 모듈엔가 있지만 `x`의 자료형 모듈에는 없다 (`l`이 리스트인데 `l:upper()`) | 실행 | `list value has no function 'upper'` |

- 받는 쪽이 숫자·불리언·`nil` 리터럴이면 셋째 줄, 문자열·리스트·딕셔너리 리터럴이면 둘째 줄의 메시지를 낸다(첫째 줄보다 먼저 본다).
- `did you mean`은 세 모듈의 함수 이름 중 철자가 가까운 것(편집 거리 2 이하)이 있을 때만 붙인다. 가장 가까운 거리의 이름이 여럿이면 알파벳 순서로 모두 보여 준다(`'get' or 'has'`). 받는 쪽이 리터럴이 아니면(자료형을 컴파일 때 모르므로) 객체 메서드 안내 `for an obj method use x.f(...)`도 언제나 붙인다. 예: `enemy:hit(1)` → `no str/list/dict function named 'hit'; did you mean 'get' or 'has'? for an obj method use enemy.hit(...)`.
- 그래서 오타는 실행하기 전에 잡힌다. 실행 오류로 남는 것은 자료형을 잘못 짐작한 경우뿐이다.

#### 3.10.2 `.`와 `:`를 잘못 골랐을 때

객체는 `.`, 문자열·리스트·딕셔너리 함수는 `:`다. 반대로 쓰면 맞는 형태를 알려 준다.

| 코드 | 언제 | 메시지 |
|---|---|---|
| `l.push(v)` (`l`이 리스트) | 실행 | `list value has no field 'push'; use l:push(...)` |
| `'abc'.upper()` (리터럴) | **컴파일** | `str value has no field 'upper'; use 'abc':upper(...)` |
| `enemy:remove()` (`enemy`가 객체, `remove`는 `list`·`dict`에도 있는 이름) | 실행 | `obj value cannot use ':'; use enemy.remove(...)` |
| `d.has('x')` (`d`가 딕셔너리, 키 `'has'`가 없음) | 실행 | `key 'has' not found in dict; for the dict function use d:has(...)` |
| `let d = {}` 다음 `d.x = 1` (`d`가 **빈 리스트**) | 실행 | `list value has no field 'x'; an empty dict is {=}, not {}` |

- `enemy:hit(1)`처럼 세 모듈에 없는 이름이면 실행 전에 3.10.1의 컴파일 오류로 잡힌다. 이 표의 객체 줄은 이름이 모듈 함수와 겹칠 때만 남는다.
- 메시지 안내의 `l`, `enemy`, `d`는 **소스 코드의 받는 쪽 식을 그대로** 보여 준다(컴파일러가 노드에 식의 원문을 기록해 둔다. 40글자가 넘으면 `x`로 줄인다).
- `.` 뒤의 이름이 그 자료형의 모듈 함수가 아니면 안내 없이 `list value has no field 'foo'`만 낸다.
- 딕셔너리의 `d.has`는 키 읽기로 유효한 코드다. 키 `'has'`가 없을 때만, 그리고 `has`가 `dict` 모듈 함수일 때만 안내를 붙인다.
- **빈 리스트**에 `.name` 읽기·쓰기나 문자열 인덱스(`d['x']`)를 쓰면 `; an empty dict is {=}, not {}`를 붙인다. 다른 언어처럼 `{}`를 빈 딕셔너리로 알고 쓴 경우가 대부분이기 때문이다.

구현: `ColonCall(value, name, args, srcText)` 노드. 컴파일러는 세 모듈 함수 이름의 합집합 표로 `name`을 확인한다(3.10.1). 실행할 때 `value`의 자료형으로 모듈(`str`, `list`, `dict`)을 고르고, 그 모듈의 `name` 함수를 `(value, args...)`로 부른다. 모듈은 고정이므로 자료형별 함수 표를 한 번 만들어 두면 된다. `DotCall`·`Index` 노드도 `srcText`를 가져 3.10.2의 안내에 쓴다.

### 3.11 오류

- `error(msg [, level])`: 문자열이면 앞에 `"파일:줄: "`을 붙인다.
- `pcall(f, ...)` → `true, 결과…` 또는 `false, msg`.
- 실행 오류의 메시지 예:

| 상황 | 메시지 |
|---|---|
| 범위 밖 인덱스 (음수 포함) | `list index 5 out of range (length 3)`, `list index -1 out of range (length 3)` |
| 없는 키·필드 | `key 'x' not found in dict`, `field 'hp' not found in Enemy obj` |
| 타입이 맞지 않는 연산 | `cannot add str and num; convert with toStr()` |
| `nil` 접근 | `cannot index nil (local 'p'); check p ~= nil first` |
| 잠긴 값 수정 | `cannot modify a frozen list; change a copy (l:copy())` |
| 반복 중 변경 | `cannot change list length while looping over it; loop over l:copy(), or remove backwards with a numeric for` |
| `.`와 `:`를 잘못 고름 | `list value has no field 'push'; use l:push(...)`, `obj value cannot use ':'; use enemy.hit(...)` (3.10.2) |
| `{}`를 딕셔너리로 씀 | `list value has no field 'x'; an empty dict is {=}, not {}` (3.10.2) |

- 잡히지 않은 오류는 메시지와 호출 경로를 출력하고 프로그램을 멈춘다.

**메시지 형식** (컴파일 오류, 실행 오류, 경고 모두)

- `무엇이 잘못됐나` 또는 `무엇이 잘못됐나; 고치는 법`. 고치는 법은 언제나 `; ` 뒤에 둔다. 예: `cannot add str and num; convert with toStr()`.
- 괄호 안에는 **사실만** 쓴다: `(length 3)`, `(got nil)`, `(local 'p')`. 안내는 괄호에 넣지 않는다.
- 부정은 `cannot`으로 쓴다(`can't`, `attempt to`는 쓰지 않는다). 자료형은 `type()`의 이름(`num`, `str`, `list`, `dict`, `obj` …)으로 부른다.
- 인자 오류는 `argument N of 함수 must be a 자료형 (got 자료형)`. `N`은 괄호 안 인자의 번호이고 `:` 앞의 받는 값은 세지 않는다. 함수는 소스에 쓴 모양 그대로 보여 준다: `argument 1 of math.floor must be a num (got str)`, `argument 1 of l:remove must be a num (got nil)`.
- 철자 안내는 `; did you mean 'x'?`. 후보가 여럿이면 `'a' or 'b'`.

---

## 4. 프로그램 구성

- 프로그램은 `.sf` 파일들이다. 시작 파일(기본 `main.sf`)을 위에서 아래로 실행한다.
- 다른 파일은 파일 맨 위의 `import`로 가져온다. 자세한 규칙은 [import.md](import.md).
  - `import a.b`는 프로젝트 폴더 기준 `a/b.sf`를 **한 번만** 실행하고, 이름 `b`로 그 모듈을 쓴다.
  - 파일 최상위의 `let`·`const`·`func`·`class`가 내보내는 이름이다. `_`로 시작하면 숨긴다. 최상위 `return`은 없다.
  - `import a.b (x, y as z)`는 모듈의 `const`·`func`·`class` 이름을 직접 가져온다. 모듈의 `let`은 `b.x`로만 읽는다.
  - 모듈 이름은 값이 아니라 이름 공간이다. `b.x` 모양으로만 쓴다(`print(b)`는 컴파일 오류). 표준 모듈(`math` 등)도 같다.

```lua
-- util.sf
func clamp(x, lo, hi) return math.max(lo, math.min(hi, x)) end

-- main.sf
import util
import util (clamp as c)
print(util.clamp(15, 0, 10))     -- 10
print(c(-3, 0, 10))              -- 0
```

- 파일끼리 값을 나눌 때는 모듈이 내보낸 이름을 쓴다. 전역 변수는 없고, 여러 파일이 함께 바꾸는 상태는 공용 딕셔너리 `global`에 둔다(3.1).
- 없는 모듈·없는 이름·순환 import는 모두 **컴파일 오류**다.

---

## 5. 호스트 연결

Sofia는 다른 프로그램(게임 엔진 등)에 넣어 쓰는 언어다. 호스트는 다음을 할 수 있다.

- **미리 준비된 이름 등록**: 클래스(`Rect`, `Timer` …), 함수, 상수를 등록한다. Sofia 코드에서 읽기 전용이다. 컴파일할 때 이름을 확인하므로, 호스트는 컴파일 **전에** 등록해야 한다.
- **Sofia 함수 부르기**: 콜백(`obj.update`, `obj.onTap`)을 호스트가 부른다. Sofia 코드의 `obj.update(e)`와 같은 규칙이다: 클래스 메서드면 `self`를 넘기고, 필드에 넣은 함수면 넘기지 않는다. 콜백은 보통 **호스트 클래스를 상속한 클래스의 메서드**로 정의한다(`class Bullet(Circle) func update(e) … end end`).
- **실행 방식**: Sofia 자체에는 이벤트 루프가 없다. 시작 파일을 실행한 뒤 호스트가 프레임·입력마다 콜백을 부르는 식으로 동작한다. 콜백은 끝까지 실행되고 돌아와야 한다(기다리는 함수 없음).

---

## 부록 A. 문법 시험용 코드 조각

받아들여야 하는 것 (조각마다 따로다. 같은 이름이 다시 나와도 서로 다른 프로그램이다):

```lua
let a = 'hello'
const MAX = 10
let nums = {1, 2, 3,}
let empty, none = {}, {=}
let p = {x = 1, ['y z'] = 2}
let r = Rect(100, 50).setXY(540, 300).setRot(15)
class Mover(Rect) func update(e) if self.getX() > 1000 then return true end end end
for i, v in nums do print(i, v) end
for i = 1, 3 do print(i) end
for k, v in p do print(k, v) end
for i = len(nums) - 1, 0, -1 do nums:remove(i) end
let s = 'a' + 'b'
let t = `점수 {s}: {len(nums) * 10}점`
let u = `중괄호 \{ \}, 백틱 \``
score += 10
d.hits -= 1
nums[0] *= 2
name += '님'
let v = if a then 1 elseif b then 2 else 3
let w = (if a then 1 else 2) + 3
print(if ok then 'yes' else 'no')
let row, col = i // W, i % W
star.waveScale({peak = 1.3})
let n = '%d점':format(95)
let has = {1, 2}:contains(2)
let total = scores
    :map(double)                -- : . [ 는 다음 줄에서 이어도 된다
let a = f
(g)()                           -- 두 문장 (줄 맨 앞의 ( 는 새 문장)
let x, y = r.getXY()
func helper(v) return v * 2 end         -- 지역 함수
let sq = func(v) return v * v end       -- 람다
let args = {...}                -- 가변 인자 함수 안에서
--[[ 긴 주석 --]]
----[[ 줄 주석
class Enemy(Group)
    let hp = 0
    let drops, target = {}, nil
    func init(hp)
        super.init()
        self.hp = hp
    end
end
let list = {3, 1}               -- 경고: 미리 준비된 이름을 가림 (오류는 아님)
func f(str) return str end      -- 경고: 매개변수도 같다
let up = names:map(str.upper)   -- 함수를 값으로 꺼내기는 된다
```

거부해야 하는 것 (조각마다 따로다):

```lua
x = 1                   -- 선언하지 않은 이름에 대입
print(undefinedName)    -- 선언하지 않은 이름 읽기
local a = 1             -- local은 없다 (local은 이름으로 읽혀 오류)
let func f() end        -- let func는 없다
let global = {=}        -- global은 선언할 수 없다
func g() end
g = nil                 -- 함수 선언 이름에 대입
let k = l:push         -- ':' 뒤에는 호출이 와야 한다
let s = 'a' .. 'b'      -- '..'은 없다
let m = {1, x = 2}      -- 리스트와 딕셔너리를 섞음
let g = {1, 2; 3, 4}    -- 리터럴 안의 ;는 없다: {{1, 2}, {3, 4}}
let o = {x = 1; y = 2}  -- 딕셔너리도 ,만
let d = {x = 1, x = 2}  -- 같은 키 두 번
const C                 -- 값 없는 const
MAX = 20                -- const에 대입
global = {=}            -- global 자체에 대입
score = 1               -- global.score가 있어도 이름 score는 선언되지 않은 이름
print = nil             -- 미리 준비된 이름에 대입
x + 1                   -- 식만 있는 문장
print 'hi'              -- 호출 줄임은 없다: print('hi')
import math             -- 표준 모듈은 import하지 않는다
let x = 1
import util             -- import는 파일 맨 위에만
f{x = 1}                -- 호출 줄임은 없다: f({x = 1})
return 1 print(2)       -- 한 줄에 두 문장 (그리고 return 뒤에 문장)
return
print('x')              -- return 뒤의 문장: 도달하지 않는 코드 (반환값으로 읽지 않는다)
repeat x = x + 1 until x > 3   -- repeat은 없다
a, b += 1               -- 복합 대입은 대상 하나
let y = (x += 1)        -- 복합 대입은 문장이다
x++                     -- ++는 없다: x += 1
s ..= 'a'               -- ..=는 없다: s += 'a'
let v = if a then 1     -- if 식에는 else가 필요하다
let w = 1 + if a then 2 else 3   -- if 식은 괄호로 감싼다
let e = `{}`            -- 빈 보간
let f = `여는 { 하나`   -- 이스케이프하지 않은 {
let s = [==[ a ]==]     -- 단계 있는 긴 괄호는 없다
class A hp = 3 end      -- 필드는 let으로 선언한다: let hp = 3
class P
    let hp = 1
    func f() self.mp = 2 end   -- 선언하지 않은 필드
end
class B static func f() end end   -- static은 없다: 모듈 최상위 func
e._hp = 0               -- 숨긴 멤버는 self._hp로만
let t = d._tmp          -- 딕셔너리도 같다: d['_tmp']
func Enemy.extra() end  -- func a.b() 문장은 없다 (그리고 클래스는 바꿀 수 없다)
let x = nums[-1]        -- 음수 인덱스는 없다 (실행 오류): nums[len(nums) - 1]
let self = 1            -- self는 예약어
if type(x) == 'number' then end   -- 'number'는 자료형 이름이 아니다: 'num'
let u = str.upper('a')  -- 모듈 이름으로 부르지 않는다: 'a':upper()
func h() return self end   -- 메서드 밖의 self
let p = 2 ^ 10          -- ^는 없다: math.pow(2, 10)
x ^= 2                  -- ^=도 없다
print(math)             -- 모듈 이름은 값이 아니다
let a = 1; let b = 2    -- ;는 없다: 줄을 나눈다
let a = 1 let b = 2     -- 한 줄에 두 문장
if hit then hp -= 1 score += 5 end   -- 블록 안 두 문장도 줄을 나눈다
```
