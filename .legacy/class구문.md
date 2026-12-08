# SofiaScript 클래스

- 작성: 2026-11-24 (독립 언어 기준으로 다시 씀), 개정: 2026-11-25 (`static` 없앰 / `class`·`self`·`super` 예약어, 클래스 이름 끌어올림, 특수 메서드 `toStr` / **필드는 본문에 `let`으로 선언한 것만**)
- 관련 문서: [grammar.md](grammar.md) (문법), [언어명세.md](언어명세.md) (자료형)

Sofia는 클래스를 언어 구문으로 제공한다. 클래스로 만든 값은 리스트·딕셔너리와 다른 **객체** 자료형이다.

규칙은 세 줄로 요약된다.

1. 클래스 본문에는 **필드 선언(`let`)과 메서드(`func`)**만 쓴다.
2. 객체의 필드는 **본문에 선언한 것뿐**이다. 선언하지 않은 필드는 `init`에서도, 클래스 밖에서도 만들 수 없다.
3. 클래스 전체가 함께 쓰는 값·함수는 **모듈 최상위**의 `let`·`const`·`func`로 둔다.

---

## 1. 한눈에 보기

```lua
let enemyCount = 0                       -- 클래스 전체가 함께 쓰는 값: 모듈 최상위

class Enemy(Sprite)                      -- Sprite를 상속
    let hp = 3                           -- 필드 선언과 기본값
    let target                           -- 기본값 없음: nil
    let drops = {}                       -- 객체마다 새 리스트

    func init(hp)                        -- 생성자. self는 자동
        super.init('enemy.png')          -- 부모 생성자
        self.hp = hp                     -- 선언된 필드에 값을 넣는다
        enemyCount += 1
    end

    func hit(damage)
        self.hp -= damage
        if self.hp <= 0 then self.die() end
    end

    func die()
        enemyCount -= 1
        self.remove()
    end

    func toStr()
        return `Enemy(hp={self.hp})`
    end
end

func spawnEnemies(n)                     -- 클래스에 딸린 도우미 함수도 모듈 최상위
    let wave = {}
    for i = 1, n do wave:push(Enemy(3)) end
    return wave
end

let e = Enemy(5)
e.hit(2)
print(e.hp, enemyCount)                  -- 3 1
print(e)                                 -- Enemy(hp=3)
let wave = spawnEnemies(10)
```

다른 파일에서는 `import enemy (Enemy, spawnEnemies)`로 클래스와 함수를 가져온다. `let`인 `enemyCount`는 괄호로 가져올 수 없고, `import enemy` 후 `enemy.enemyCount`로 읽기만 한다([import.md](import.md) 4.2).

---

## 2. 문법

### 2.1 규칙 (EBNF)

[grammar.md](grammar.md) 2.2의 `stat`에 `classdecl`이 들어간다.

```ebnf
classdecl   ::= class Name [ '(' exp ')' ] { member } end    -- 멤버마다 새 줄
member      ::= let namelist [ '=' explist ]               (필드 선언, 3.2)
              | func Name funcbody                         (메서드, 3.5)

prefixexp   ::= ... | self                                 (메서드 안에서만)
call        ::= ... | super '.' Name args                  (메서드 안에서만, 3.4)
```

### 2.2 예약어

`class`, `self`, `super`는 예약어다([grammar.md](grammar.md) 1.5). 어디서든 이름으로 쓸 수 없다.

| 낱말 | 쓰는 자리 |
|---|---|
| `class` | 클래스 선언 `class Name … end` |
| `self` | 클래스 본문의 메서드 안(그 안의 중첩 함수 포함). 지금 객체 |
| `super` | 클래스 본문의 메서드 안. `super.name(...)` 모양으로만 쓴다 |

### 2.3 본문 규칙

- 본문에는 **`let` 필드 선언과 `func` 메서드만** 온다. 순서는 자유지만, 필드를 위에 모아 쓰는 것을 권한다.
- 그 밖의 것은 컴파일 오류이고, 흔한 실수에는 고칠 방법을 알려 준다.

| 쓴 것 | 오류 |
|---|---|
| `hp = 3` | `use 'let hp = 3' to declare a field` |
| `static count = 0`, `static func f()` | `'static' is not supported; use a module-level let or func` |
| `const MAX = 3` | `'const' is not allowed in a class body; use a module-level const` |
| `print(1)`, `if …` 등 실행문 | `only fields (let) and methods (func) are allowed in a class body` |

- 같은 클래스 안에서 같은 이름을 두 번 쓰면 컴파일 오류다(필드끼리, 메서드끼리, 필드와 메서드 사이 모두).

---

## 3. 의미

### 3.1 선언

- `class A … end`는 **지역 이름 `A`를 선언**한다(`let`과 같은 블록 범위). 전역 클래스는 없다.
- `A`는 **`const`처럼 다시 대입할 수 없다.**
- `A`는 본문을 읽기 전에 선언되므로 메서드 안에서 `A`를 쓸 수 있다.
- **클래스 이름은 끌어올려진다.** `func`처럼 같은 블록 어디서나 보이므로, 한 파일의 두 클래스가 서로를 쓸 수 있다(`Enemy`가 `Bullet`을 만들고, `Bullet`이 `isObj(t, Enemy)`를 쓴다). 클래스는 선언문이 실행될 때 만들어지므로, 그 전에 실제로 쓰면 실행 오류다(`class 'Bullet' used before its declaration`). 메서드·함수 본문은 보통 나중에 불리므로 문제가 없다.
- 부모 식 `(exp)`는 선언할 때 바로 계산하므로, 부모 클래스는 **위에** 선언되어 있어야 한다. 클래스가 아니면 실행 오류(`class 'Enemy': parent is not a class (got nil)`)다.
- 메서드와 필드 기본값 식은 클로저다. 클래스 선언보다 **위에 있는** 지역 이름(모듈 최상위 `let` 등)을 쓸 수 있다.
- 파일 최상위에서 선언한 클래스는 내보내진다. 다른 파일에서는 `import enemy (Enemy)`로 가져온다([import.md](import.md)).
- 부모는 하나만 쓴다. `class A(B, C)`는 컴파일 오류(`class can inherit from only one parent`)다. 괄호 안이 비면(`class A()`) 컴파일 오류다. 부모가 없으면 괄호를 쓰지 않는다.
- `class Enemy(Sprite)`는 객체를 만드는 호출 `Enemy(…)`와 모양이 비슷하지만, 앞에 `class`가 있으므로 언제나 선언이다.
- `type(A)`는 `'class'`, `type(A(...))`는 `'obj'`다.
- **클래스는 선언으로 완성된다.** 나중에 메서드나 필드를 더하거나 값을 넣을 수 없다: `Enemy.m = func() … end`, `Enemy.x = 1` → `class 'Enemy' cannot be changed`. `A`가 클래스 선언·import한 클래스 이름이면 컴파일 오류, 그 밖에는 실행 오류다.

### 3.2 필드

필드는 **클래스 본문에 `let`으로 선언한 것만** 있다.

```lua
class Player
    let name                  -- 기본값 nil
    let hp, mp = 100, 50      -- 여러 개를 한 줄에
    let items = {}            -- 객체마다 새 리스트

    func init(name)
        self.name = name
    end
end
```

| 규칙 | 내용 |
|---|---|
| 선언 | `let 이름 [= 기본값]`. 기본값이 없으면 `nil` |
| 기본값 계산 | **객체를 만들 때마다** 새로 계산한다. 그래서 `let items = {}`는 객체마다 다른 리스트이고, 여러 객체가 모르는 사이에 같은 리스트를 나눠 쓰는 일이 없다 |
| 기본값 식에서 쓸 수 있는 것 | 리터럴, 클래스 위에 선언된 이름(모듈 `const`·`let`·`func` 등). `self`와 생성자 인자는 쓸 수 없다(인자에 따라 다른 값은 `init`에서 넣는다) |
| 읽기·쓰기 | `obj.x`, `obj.x = v`, 메서드 안에서 `self.x`. 이름이 `_`로 시작하면 `self._x`로만 (3.10) |
| 선언하지 않은 필드 | 읽기도 쓰기도 오류다. `self.x`이고 클래스를 컴파일 때 알 수 있으면 **컴파일 오류**, 그 밖에는 실행 오류: `field 'helath' not found in Player obj; did you mean 'health'?` |
| 상속 | 자식은 부모의 필드를 모두 가진다. 부모와 같은 이름의 필드를 다시 선언하면 컴파일 오류다. 기본값을 바꾸려면 자식의 `init`에서 대입한다 |
| 메서드와 같은 이름 | 컴파일 오류(부모의 메서드·필드 포함). 한 이름은 언제나 필드이거나 메서드 둘 중 하나다 |

- 필드는 선언되어 있으면 언제나 **있다**(값이 `nil`일 수는 있다). 그래서 "필드가 있는가"를 물을 필요가 없고, 값이 비었는지는 `obj.target ~= nil`로 본다.
- **메서드 안에서 필드·메서드는 언제나 `self.`를 붙여 쓴다.** 메서드 안의 맨 이름이 그 메서드의 지역 이름(매개변수, `let`, `for` 변수)이 아닌데 그 클래스(부모 포함)의 필드·메서드 이름과 같으면 컴파일 오류다: `'speed' is a field; write self.speed`, `'die' is a method; write self.die(...)`. `self.`를 빠뜨렸을 때 모듈 최상위의 같은 이름을 조용히 집는 일을 막는다.
  - 매개변수가 필드와 같은 이름인 것은 된다: `func init(hp) self.hp = hp end`의 `hp`는 매개변수다.
  - 그래서 메서드 안에서는 필드·메서드와 같은 이름의 바깥 이름(모듈 최상위 `let`·`func` 등)을 쓸 수 없다. 바깥 이름을 바꾼다.
  - 특별한 메서드 이름 `init`, `toStr`은 검사하지 않는다. 메서드 안에서 내장 함수 `toStr(x)`를 쓸 수 있다.
  - 부모를 컴파일 때 모르면(부모 식이 클래스 이름이 아니면) 그 클래스 본문에 선언된 이름만 검사한다.
- 객체에 임시 값을 붙이는 일(`e.tag = 'boss'`)은 할 수 없다. 그런 값이 필요하면 필드로 선언하거나, 딕셔너리 필드(`let extra = {=}`)를 하나 둔다.
- **클래스에는 필드가 없다.** 필드는 객체의 것이다. `Enemy.x`는 오류다(`class 'Enemy' has no fields; use an obj field or a module-level name`). 클래스 값으로 할 수 있는 것은 객체 만들기 `Enemy(...)`, 상속, `isObj(obj, Enemy)`, `type`, `toStr`뿐이다.

**필드가 아닌 값은 어디에 두나**

| 하려는 것 | 두는 곳 | 예 |
|---|---|---|
| 객체마다 다른 값 | 필드 | `let hp = 100` |
| 클래스 전체가 함께 쓰는 값 (다른 언어의 static 필드) | 모듈 최상위 `let` | `let playerCount = 0` |
| 클래스마다 다른 고정 값 (자식이 바꿀 수 있음) | 메서드 | `func maxHp() return 100 end` |
| 바뀌지 않는 상수 | 모듈 최상위 `const` | `const MAX_LEVEL = 99` |
| 객체 없이 부르는 함수 (다른 언어의 static 함수) | 모듈 최상위 `func` | `func spawnEnemies(n)` |

```lua
class Animal
    let name
    func sound() return '...' end
    func speak() return `{self.name}: {self.sound()}` end
end
class Cat(Animal)
    func sound() return '야옹' end          -- 클래스마다 다른 고정 값은 메서드로 덮어쓴다
end
```

### 3.3 객체 만들기와 `init`

`A(args)`를 부르면:

1. 새 객체를 만든다(클래스는 `A`).
2. 선언된 필드에 **기본값을 넣는다.** 부모의 필드부터, 선언한 순서대로 계산한다.
3. `init` 메서드를 찾는다(`A`부터 부모 쪽으로). 있으면 `self`를 그 객체로 하여 `init(args)`를 부른다.
4. 객체를 돌려준다. `init`의 반환값은 버린다.

- 자식이 `init`을 정의하지 않으면 **부모의 `init`이 그대로 쓰인다**(보통의 메서드 상속과 같다).
- 자식이 `init`을 정의하면 부모 `init`은 자동으로 불리지 않는다. 필요하면 `super.init(...)`을 부른다.
- `init`은 선언된 필드에 **값을 넣기만** 한다. 새 필드를 만들 수 없다.
- `init`이 하나도 없는데 인자를 넘기면 오류다(`class 'A' has no init; got 2 arguments`). 기본값만 있는 객체는 `A()`로 만든다.

### 3.4 `super`

메서드 안에서 `super.name(args)`는 **부모 클래스의 `name` 메서드를 지금의 `self`로** 부른다.

| 쓴 것 | 뜻 |
|---|---|
| `super.init(a, b)` | 부모의 `init`을 `self`로 부른다 |
| `super.hit(1)` | 부모의 `hit`을 `self`로 부른다 (덮어쓴 메서드에서 부모 동작을 이어 할 때) |

- 부모는 **메서드가 정의된 클래스의 부모**로 정해진다(`self`의 실제 클래스가 아니다). 그래서 여러 단계 상속에서도 무한 재귀가 없다.
- 부모가 없는 클래스, 메서드 밖에서 `super`를 쓰면 컴파일 오류다.
- 메서드 안의 중첩 함수에서도 쓸 수 있다(바깥 메서드의 `self`를 쓴다).
- `super`는 값이 아니다. `let p = super`는 컴파일 오류다(`'super' can only be used as super.name(...)`).
- 부모의 **필드**는 `super`가 아니라 `self.x`로 쓴다(자식이 같은 필드를 가지므로).

### 3.5 메서드 찾기와 부르기

`obj.name`은 다음 순서로 찾는다([grammar.md](grammar.md) 3.9).

1. 객체의 필드(클래스와 부모가 선언한 것)
2. 객체의 클래스 → 부모 → … 의 메서드
3. 없으면 오류: `field 'name' not found in Enemy obj`

- 필드와 메서드는 이름이 겹치지 않으므로(3.2) 둘 중 한 곳에서만 찾아진다.
- **`self`가 넘어가는지는 어디서 찾았는지로 정해진다.** 메서드를 부르면 `self = obj`로 부르고, 필드에 든 함수를 부르면 그냥 부른다.
- 메서드를 부르지 않고 꺼내면 `obj`가 묶인 **묶인 메서드**다(`Timer(1000, e.die)`). 같은 객체에서 같은 메서드를 꺼내면 언제나 **같은 값**이다: `e.die == e.die`는 `true`. 그래서 콜백을 등록한 값 그대로 해제할 수 있다.
- 메서드를 이어 부르려면 메서드 끝에서 `return self`를 한다. 그러면 `e.setHp(3).hit(1)`처럼 이어 부를 수 있다.
- 메서드에는 대입할 수 없다: `e.hit = f` → `cannot assign to method 'hit' of Enemy`.
- **객체마다 다른 함수**가 필요하면 그 자리를 필드로 선언하고 함수를 넣는다. 필드에 든 함수는 `self` 없이 불리므로 객체는 바깥 이름으로 가리킨다.

```lua
class Button
    let label
    let onClick               -- 객체마다 다른 함수를 넣을 자리

    func init(label, onClick)
        self.label = label
        self.onClick = onClick
    end
end

let ok = Button('확인', func() print('저장') end)
ok.onClick()                  -- 저장   (필드의 함수: self 없이 불린다)
```

### 3.6 덮어쓰기

자식이 부모와 같은 이름의 메서드를 정의하면 자식 것이 쓰인다. 부모 것은 `super.name(...)`으로 부른다.

```lua
class Boss(Enemy)
    func hit(damage)
        super.hit(damage / 2)        -- 보스는 피해를 절반만
    end
end
```

- 덮어쓰기는 메서드끼리만 된다. 부모의 필드를 메서드로, 메서드를 필드로 바꿀 수 없다(컴파일 오류).

### 3.7 특별한 메서드

| 메서드 | 불리는 때 |
|---|---|
| `init(...)` | `A(...)`로 객체를 만들 때 (기본값을 넣은 뒤) |
| `toStr()` | 전역 함수 `toStr(obj)`, `print(obj)`, 보간 `` `{obj}` ``가 부른다(같은 이름이라 기억하기 쉽다). 문자열을 돌려줘야 한다. 아니거나 `toStr` 안에서 오류가 나면 그 오류가 `toStr`·`print`·보간을 부른 곳으로 그대로 전해진다 |

- 연산자 겹쳐 쓰기(`+`, `<`, `==` 등)는 없다. 객체의 `==`는 언제나 같은 대상인지만 비교한다(`isSame(a, b)`와 같다). 리스트·딕셔너리와 달리 객체는 내용으로 비교하지 않는다. 내용 비교가 필요하면 메서드를 직접 만든다(`a.sameAs(b)`).
- 소멸자는 없다. 쓰지 않는 객체는 메모리 수거가 정리한다. 정리 작업이 필요하면 `close()`, `remove()` 같은 메서드를 직접 만들어 부른다.

### 3.8 반드시 덮어쓸 메서드

추상 클래스(`virtual`, `abstract`) 문법은 없다. 자식이 꼭 만들어야 하는 메서드는 부모에서 오류를 내게 둔다.

```lua
class Shape
    func area() error('Shape.area() must be overridden', 2) end
    func describe() return '넓이 %.1f':format(self.area()) end
end

class Square(Shape)
    let s = 0
    func init(s) self.s = s end
    func area() return self.s * self.s end
end

Square(3).describe()   -- '넓이 9.0'
Shape().describe()     -- 실행 오류: Shape.area() must be overridden
```

- 자식이 `area`를 빠뜨리면 그 메서드를 쓰는 순간 오류가 나고, 메시지가 무엇을 빠뜨렸는지 알려 준다.
- 부모 클래스로 직접 객체를 만드는 것은 막지 않는다. 막아야 하면 `init`에서 직접 검사한다.

### 3.9 객체 다루기

| 할 일 | 방법 |
|---|---|
| 클래스 확인 (상속 포함) | `isObj(obj, Enemy)` |
| 값이 비었는지 | `obj.target ~= nil` (선언된 필드는 언제나 있다) |
| 읽기 전용으로 | `freeze(obj)`: 그 뒤 필드에 쓰면 오류 |
| 문자열로 | `toStr(obj)` (클래스에 `toStr` 메서드가 있으면 그 결과, 없으면 `'Enemy obj'`) |
| 복사 | 언어 기능은 없다. 필요하면 `copy()` 메서드를 만든다 |

- 객체의 필드 목록을 도는 기능(`for k, v in obj`)은 없다. 필드 묶음을 돌아야 하면 딕셔너리를 필드로 둔다.

### 3.10 숨긴 멤버 (`_`)

**이름이 `_`로 시작하는 필드와 메서드는 `self._이름`으로만 쓸 수 있다.** 키워드나 새 기호는 없다. 모듈의 `_` 이름이 밖에서 안 보이는 것([import.md](import.md) 3장)과 같은 규칙이다.

```lua
class Enemy(Sprite)
    let _hp = 3                  -- 숨긴 필드
    let target                   -- 공개 필드

    func hp() return self._hp end          -- 읽기만 하게 보여 준다
    func hit(d)
        self._hp -= d
        if self._hp <= 0 then self._die() end
    end
    func _die() self.remove() end          -- 숨긴 메서드
end

let e = Enemy()
print(e.hp())        -- 3
e.target = player    -- 공개 필드는 그대로
e._hp = 99           -- 컴파일 오류
e._die()             -- 컴파일 오류
```

| 규칙 | 내용 |
|---|---|
| 검사 | `.` 뒤의 이름이 `_`로 시작하면 앞이 `self`(또는 `super`)여야 한다. **컴파일 때 모양만 보고** 검사하므로 실행 비용이 없고, 실행에 따라 뜻이 달라지지 않는다. 오류: `'_hp' is private; use self._hp in a method, or d['_hp'] for a dict key` |
| 필드와 메서드 | 같은 규칙. 내부 도우미 메서드도 `_`로 숨긴다 |
| 자식 클래스 | 자식의 메서드에서도 `self._hp`로 쓴다(같은 객체다). `super._name(...)`도 된다 |
| 같은 클래스의 다른 객체 | 안 된다. `Vec.add(o)` 안에서 `o._x`는 오류다. 다른 객체의 값이 필요하면 메서드로 꺼내거나 그 필드를 공개로 둔다 |
| getter 이름 | 필드 `_hp`와 메서드 `hp()`는 이름이 다르므로 함께 쓸 수 있다(3.2의 "이름이 겹치면 안 됨"과 부딪히지 않는다) |
| 값으로 꺼내기 | 메서드 안에서 `self._die`를 꺼내 넘기는 것은 된다(`Timer(1000, self._die)`). 숨기는 것은 **이름**이다 |
| 딕셔너리, 모듈 | 검사가 모양만 보므로 `d._x`도 오류다. `_`로 시작하는 키는 `d['_x']`로 쓴다. 앞이 모듈 이름이면 모듈 메시지 `'_cache' is private to module 'geom'`를 낸다 |

- 숨길지는 쓰는 사람이 정한다. 값만 담는 클래스(`Vec`)나 바깥에서 넣는 필드(`onClick`)는 공개로 둔다. 바깥에서 몰래 바꾸면 안 되는 값(잔액, 체력)과 내부 도우미 메서드만 숨긴다.
- 특별한 메서드 `init`·`toStr`은 `_`로 시작하지 않으므로 그대로다.

---

## 4. 오류 규칙

| 상황 | 언제 | 메시지 예 |
|---|---|---|
| 본문에 `let` 없는 필드 (`hp = 3`) | 컴파일 | `use 'let hp = 3' to declare a field` |
| 본문에 `static` | 컴파일 | `'static' is not supported; use a module-level let or func` |
| 본문에 `const` | 컴파일 | `'const' is not allowed in a class body; use a module-level const` |
| 본문에 실행문 | 컴파일 | `only fields (let) and methods (func) are allowed in a class body` |
| 같은 이름 두 번 (필드·메서드, 부모 것 포함) | 컴파일 | `duplicate member 'hit' in class 'Enemy'` |
| 필드 기본값에 `self` | 컴파일 | `'self' cannot be used in a field default; set it in init` |
| 선언하지 않은 필드 (`self.helath = 1`) | 컴파일 (클래스를 알 때) / 실행 | `field 'helath' not found in Enemy obj; did you mean 'health'?` |
| 메서드에 대입 (`e.hit = f`) | 컴파일 (알 때) / 실행 | `cannot assign to method 'hit' of Enemy` |
| 클래스 이름에 대입 | 컴파일 | `cannot assign to class 'Enemy'` |
| 선언 뒤 클래스를 바꿈 (`Enemy.m = f`, `Enemy.x = 1`) | 컴파일 (이름을 알 때) / 실행 | `class 'Enemy' cannot be changed` |
| 부모를 둘 이상 씀 (`class A(B, C)`) | 컴파일 | `class can inherit from only one parent` |
| 부모가 없는 괄호 (`class A()`) | 컴파일 | `missing parent class in 'class A()'` |
| 부모 없는 클래스에서 `super` | 컴파일 | `'super' used in class 'A' without a parent` |
| 메서드 밖에서 `super` | 컴파일 | `'super' can only be used inside a method` |
| `super`를 값으로 씀 (`let p = super`) | 컴파일 | `'super' can only be used as super.name(...)` |
| 메서드 밖에서 `self` | 컴파일 | `'self' can only be used inside a method` |
| `init` 없는 클래스에 인자 | 실행 | `class 'A' has no init; got 2 arguments` |
| 선언문이 실행되기 전에 클래스를 씀 | 실행 | `class 'Bullet' used before its declaration` |
| 부모가 클래스가 아님 | 실행 | `class 'Enemy': parent is not a class (got nil)` |
| 클래스에서 필드 읽기 (`Enemy.count`) | 컴파일 (이름을 알 때) / 실행 | `class 'Enemy' has no fields; use an obj field or a module-level name` |
| 없는 필드·메서드 읽기 | 컴파일 (알 때) / 실행 | `field 'hp' not found in Enemy obj` |
| 메서드 안에서 `self.` 없이 필드·메서드 이름 (`speed`, `die()`) | 컴파일 | `'speed' is a field; write self.speed` |
| 숨긴 멤버를 `self` 밖에서 씀 (`e._hp`) | 컴파일 | `'_hp' is private; use self._hp in a method, or d['_hp'] for a dict key` |
| `toStr`이 문자열이 아닌 값을 돌려줌 | 실행 | `toStr() must return a str` |

---

## 5. 경고

| 경고 | 조건 |
|---|---|
| 부모 생성자를 부르지 않음 | 부모가 `init`을 가진 클래스에서 자식 `init`에 `super.init`이 없음 |

---

## 6. 구현 메모

- **클래스 값**: 이름, 부모, 필드 표(이름 → 칸 번호, 기본값 식), 메서드 표. 선언이 끝나면 바뀌지 않는다. 선언할 때 부모의 표를 복사하고 자기 것을 더한 **평평한 표**를 한 번 만들면, 찾을 때 부모 사슬을 돌 필요가 없다.
- **객체 값**: 클래스 참조, **필드 칸 배열**(크기 고정), `frozen` 표시, 묶인 메서드 캐시. 필드 수와 순서가 클래스마다 고정이므로 딕셔너리가 필요 없다.
- **필드 접근**: `self.x`처럼 클래스를 컴파일 때 알면 칸 번호로 바로 읽고 쓴다. 모르면 실행할 때 클래스의 필드 표에서 칸 번호를 찾는다(호출 자리마다 캐시해 두면 빠르다).
- **`obj.name(args)`**(`DotCall`): 이름이 필드면 그 칸의 값을 그대로 부르고, 메서드면 `self = obj`로 부른다. 함수 값에 "메서드" 표시를 붙일 필요가 없다.
- **묶인 메서드**: `obj.name`을 부르지 않고 읽을 때 만든다. 객체의 캐시(이름 → 묶인 함수)에 저장해 두고 다음에는 같은 값을 돌려준다. 그래서 `e.die == e.die`이고 `isSame(e.die, e.die)`도 `true`다.
- **숨긴 멤버**: 검사는 파서가 `.` 뒤의 이름과 앞 식(`self`인지)만 보고 끝낸다. 실행할 때는 보통 필드·메서드와 똑같다.
- **`super`**: 컴파일러가 메서드마다 "정의된 클래스의 부모"를 숨은 업밸류로 넣고, `super.name(args)`를 `부모 메서드 표의 name을 self로 부르기`로 바꾼다.
- **호스트 클래스**(`Sprite`, `Circle` 등)도 같은 클래스 값이어야 Sofia 클래스가 상속할 수 있다. 호스트는 메서드를 네이티브 함수로 채우고, 필요하면 필드도 선언해서 등록한다. 호스트가 부르는 콜백(`update`, `onTap`)은 **메서드**로 정의한다(호스트 클래스를 상속한 클래스에서). 호스트의 상수·도우미 함수는 클래스가 아니라 모듈·딕셔너리(`Color.YELLOW`)로 등록한다.

---

## 7. 예: 간단한 게임 객체

```lua
const BULLET_SPEED = 12

class Bullet(Circle)
    func init(x, y)
        super.init(8, {fill = Color.YELLOW})
        self.setXY(x, y)
    end

    func update(e)                                    -- 호스트가 프레임마다 부르는 메서드
        self.setY(self.getY() - BULLET_SPEED)
        if self.getY() < 0 then return true end      -- 호스트 규칙: true면 삭제
    end
end

class Player(Group)
    let bullets = {}                                  -- 객체마다 따로

    func init()
        super.init()
        self.setXY(540, 1600)
    end

    func fire()
        self.bullets:push(Bullet(self.getX(), self.getY()))
    end

    func onTap(e)
        self.fire()
    end
end

let p = Player()
```

`Circle`, `Group`, `Color`와 `update`·`onTap` 콜백 규칙은 호스트(게임 엔진)가 등록한 것이다([grammar.md](grammar.md) 5장).
