# SofiaScript 예제

- 작성: 2026-11-24
- 관련 문서: [examples2.md](examples2.md) (응용 예제), [grammar.md](grammar.md), [언어명세.md](언어명세.md), [class구문.md](class구문.md), [표준함수.md](표준함수.md)

지금까지 정한 규칙으로 쓴 예제 모음이다. 각 예제 아래의 `출력`은 기대하는 결과이며, 인터프리터 시험용 기준 출력으로 쓸 수 있다.

- `print`는 인자를 스페이스로 이어 한 줄로 찍는다.
- 숫자를 `+`로 문자열에 붙일 때는 `toStr`이 필요하다(자동 변환 없음). 보간 문자열 `` `{x}` ``은 알아서 바꾼다.

| # | 예제 | 다루는 것 |
|---|---|---|
| 1 | 안녕, Sofia | `let`, `const`, `print`, 문자열 `+`, 보간, `+=` |
| 2 | 숫자 | 산술, `/`, `//`, `%`, 변환 |
| 3 | 문자열 | 글자 단위, 0부터, 자르기, 패턴, 포맷 |
| 4 | 조건과 반복 | `if`, 숫자 `for`, `while`, `break` |
| 5 | 리스트 | 만들기, 인덱스, 리스트 함수, 반복 중 지우기 |
| 6 | 딕셔너리 | 문자열 키, 없는 키, `dict` 모듈, 넣은 순서 |
| 7 | 비교 | `==` 내용 비교, `isSame` |
| 8 | 함수 | 다중 반환, 가변 인자, 클로저, 리스트 돌려주기 |
| 9 | 클래스 | 필드 선언, 메서드, 모듈 최상위 값, `super`, `toStr`, 덮어쓸 메서드 |
| 10 | 모듈 | `import`, 내보내기, 이름 가져오기 |
| 11 | 오류 처리 | `pcall`, `error`, `assert` |
| 12 | 상수와 잠그기 | `const`, `freeze` |
| 13 | 종합: 단어 세기 | 문자열·딕셔너리·정렬 |
| 14 | 종합: 격자 게임판 | 리스트의 리스트, `//`, `%`, 클래스 |
| 15 | 호스트와 함께: 게임 객체 | 호스트 클래스 상속, 콜백 메서드, 묶인 메서드 |
| 16 | 복합 대입, if 식, 보간 | `+=` 등, `if … then … else`, `` `{x}` `` |
| 부록 | 오류가 나야 하는 코드 | 컴파일 오류와 실행 오류 |

---

## 1. 안녕, Sofia

```lua
-- main.sf
const NAME = 'Sofia'
let version = 1

print('안녕, ' + NAME + '!')
print('버전: ' + toStr(version))     -- + 로 붙일 때는 toStr

version += 1
print(`다음 버전: {version}`)        -- 보간은 알아서 바꾼다
```

출력

```
안녕, Sofia!
버전: 1
다음 버전: 2
```

---

## 2. 숫자

```lua
print(7 / 2, 7 // 2, 7 % 2)          -- 실수 나눗셈, 정수 나눗셈, 나머지
print(-7 // 2, -7 % 2)               -- 내림이므로 -4, 나머지는 b의 부호
print(math.pow(2, 10), 10 / 4)       -- 거듭제곱은 함수 (^ 연산자는 없다)

let sec = 135
print(`{sec // 60}분 {sec % 60}초`)

print(toNum('42') + 1)
print(toNum('abc'))
print(math.floor(3.7), math.ceil(3.2), math.round(2.5))
print(1 / 0, math.huge == 1 / 0)
```

출력

```
3.5 3 1
-4 1
1024 2.5
2분 15초
43
nil
3 4 3
inf true
```

---

## 3. 문자열

```lua
let s = '안녕 Sofia'

print(len(s))                 -- 글자 수
print(s[0], s[len(s) - 1]) -- 0부터, 마지막 글자는 len - 1
print(s:slice(0, 2))        -- 0 이상 2 미만
print(s:slice(3))           -- 3부터 끝까지
print(s:upper())

for i, ch in s:slice(0, 2) do
    print(i, ch)
end

print('a,b,,c':split(','))
print('  공백  ':trim() + '|')
print('%03d':format(7))

print(s:indexOf('Sofia'), s:indexOf('파이썬'))   -- 글자 그대로 찾기: 위치 또는 nil

print('점수: 95점':match('%d+'))
print('가나다abc':gsub('%k', '*'), len('가나다abc':matchAll('%k')))   -- 바꾼 문자열, 한글 글자 수
print('%s님의 점수는 %05.1f':format('김철수', 92.5))
print('가':code(), str.fromCode(44032 + 1))
```

출력

```
8
안 a
안녕
Sofia
안녕 SOFIA
0 안
1 녕
{'a', 'b', '', 'c'}
공백|
007
3 nil
95
***abc 3
김철수님의 점수는 092.5
44032 각
```

---

## 4. 조건과 반복

```lua
func grade(score)
    if score >= 90 then
        return 'A'
    elseif score >= 80 then
        return 'B'
    else
        return 'C'
    end
end
print(grade(95), grade(85), grade(70))

-- 숫자 for: 끝값을 포함한다
for i = 1, 3 do print('for', i) end
for i = 10, 0, -5 do print('down', i) end


-- while과 break
let n = 0
while true do
    n += 1
    if n * n > 20 then break end
end
print('n =', n)

-- 짝수만 합하기 (continue 대신 if)
let sum = 0
for i = 1, 10 do
    if i % 2 == 0 then sum += i end
end
print('짝수 합', sum)
```

출력

```
A B C
for 1
for 2
for 3
down 10
down 5
down 0
n = 5
짝수 합 30
```

---

## 5. 리스트

```lua
let fruits = {'사과', '배', '포도'}

print(len(fruits), fruits[0], fruits[len(fruits) - 1])

fruits:push('귤')
fruits:insert(1, '딸기')
print(fruits)

let removed = fruits:remove(2)       -- 2번째(배) 빼기
print(removed, fruits)
print(fruits:indexOf('포도'), fruits:contains('수박'))

for i, f in fruits do
    print(i, f)
end

-- 반복하며 지우기: 숫자 for로 뒤에서부터
let nums = {5, 12, 7, 20, 3}
for i = len(nums) - 1, 0, -1 do
    if nums[i] > 10 then nums:remove(i) end
end
print(nums)

-- 만들기·바꾸기
let squares = {}
for v = 1, 5 do squares:push(v * v) end
print(squares)
print(squares:filter(func(v) return v % 2 == 1 end))
print(squares:slice(1, 3))

let words = {'dog', 'cat', 'bird'}
words:sort()
print(words:join(', '))

-- 가운데 원소
let mid = {1, 2, 3, 4, 5}
print(mid[len(mid) // 2])

-- nil도 원소가 된다. 길이는 정확하다
let holes = {1, nil, 3}
print(len(holes), holes[1])
```

출력

```
3 사과 포도
{'사과', '딸기', '배', '포도', '귤'}
배 {'사과', '딸기', '포도', '귤'}
2 false
0 사과
1 딸기
2 포도
3 귤
{5, 7, 3}
{1, 4, 9, 16, 25}
{1, 9, 25}
{4, 9}
bird, cat, dog
3
3 nil
```

---

## 6. 딕셔너리

```lua
let player = {name = '김철수', hp = 100, level = 3}

print(player.name, player['hp'])
player.hp -= 30
player.gold = 50                      -- 새 키
print(len(player), player)

-- 식별자가 아닌 문자열 키
let images = {['star.png'] = 64, ['배경 1'] = 1024}
print(images['star.png'], images['배경 1'])

-- 없는 키는 오류이므로 has / get으로
print(player:has('mp'))
print(player:get('mp', 0))

-- 넣은 순서대로 돈다
for k, v in player do
    print(k, v)
end

player:remove('gold')
print(player:keys())

-- 숫자 id는 문자열로 바꿔 키로
let enemies = {=}
for id = 0, 2 do
    enemies[toStr(id)] = `enemy{id}`
end
print(enemies['2'], len(enemies))

-- 옵션 묶음
func makeButton(label, opt)
    let size = opt:get('size', 40)
    let color = opt:get('color', 'blue')
    return `{label} ({size}, {color})`
end
print(makeButton('OK', {size = 60}))
print(makeButton('취소', {=}))
```

출력

```
김철수 100
4 {name = '김철수', hp = 70, level = 3, gold = 50}
64 1024
false
0
name 김철수
hp 70
level 3
gold 50
{'name', 'hp', 'level'}
enemy2 3
OK (60, blue)
취소 (40, blue)
```

---

## 7. 비교: `==`와 `isSame`

```lua
let a = {1, 2, {3, 4}}
let b = {1, 2, {3, 4}}
let c = a

print(a == b)               -- 내용 비교 (안쪽까지)
print(isSame(a, b))           -- 같은 대상인가
print(isSame(a, c))

c:push(5)
print(len(a), a == b)           -- c와 a는 같은 리스트

print({x = 1, y = 2} == {y = 2, x = 1})   -- 순서는 상관없다
print({} == {=})                          -- 리스트와 딕셔너리는 다르다
print({1, 2}:contains(2), {{0, 0}, {1, 0}}:contains({1, 0}))

let pos = {0, 0}
if pos == {0, 0} then print('원점') end
```

출력

```
true
false
true
4 false
true
false
true true
원점
```

---

## 8. 함수

```lua
-- 여러 값 돌려주기
func minMax(l)
    let lo, hi = l[0], l[0]
    for v in l do
        if v < lo then lo = v end
        if v > hi then hi = v end
    end
    return lo, hi
end
let lo, hi = minMax({4, 9, 1, 7})
print(lo, hi)

-- 가변 인자
func average(...)
    let args = {...}
    if len(args) == 0 then return 0 end
    let total = 0
    for v in args do total += v end
    return total / len(args)
end
print(average(1, 2, 3, 4), average())

-- 함수를 값으로
func apply(f, x) return f(x) end
print(apply(func(v) return v * 10 end, 5))

-- 클로저: 바깥 변수를 기억한다
func makeCounter()
    let count = 0
    return func()
        count += 1
        return count
    end
end
let c1, c2 = makeCounter(), makeCounter()
print(c1(), c1(), c1(), c2())

-- 리스트를 만들어 돌려주는 함수 (for … in에는 함수가 아니라 리스트를 준다)
func evens(limit)
    let out = {}
    for n = 0, limit, 2 do out:push(n) end
    return out
end
for v in evens(6) do print('even', v) end

-- 서로 부르는 함수: 같은 블록의 함수 선언은 끌어올려진다
func isEven(n)
    if n == 0 then return true end
    return isOdd(n - 1)
end
func isOdd(n)
    if n == 0 then return false end
    return isEven(n - 1)
end
print(isEven(10), isOdd(7))

-- 조건에 따라 다른 함수: if 식으로 람다를 고른다
let hard = true
let speed = if hard then func() return 10 end else func() return 5 end
print(speed())

-- 재귀
func fact(n)
    if n <= 1 then return 1 end
    return n * fact(n - 1)
end
print(fact(10))
```

출력

```
1 9
2.5 0
50
1 2 3 1
even 0
even 2
even 4
even 6
true true
10
3628800
```

---

## 9. 클래스

```lua
let animalCount = 0                        -- 클래스 전체가 함께 쓰는 값: 모듈 최상위

class Animal
    let name                               -- 필드는 본문에 선언한다

    func init(name)
        self.name = name
        animalCount += 1
    end

    func sound() return '...' end          -- 클래스마다 다른 고정 값은 메서드로

    func speak()
        return `{self.name}: {self.sound()}`
    end

    func toStr()
        return `Animal({self.name})`
    end
end

class Dog(Animal)
    let breed
    let trick                              -- 객체마다 다른 함수를 넣을 자리

    func init(name, breed)
        super.init(name)                   -- 부모 생성자
        self.breed = breed
    end

    func sound() return '멍멍' end

    func speak()
        return super.speak() + '!'         -- 부모 메서드에 덧붙이기
    end
end

class Cat(Animal)                          -- init이 없으면 부모 init을 쓴다
    func sound() return '야옹' end
end

let d = Dog('바둑이', '진돗개')
let c = Cat('나비')

print(d.speak())
print(c.speak())
print(d.breed, animalCount)
print(toStr(d), c)
print(isObj(d, Animal), isObj(c, Dog))
print(type(Dog), type(d))

-- 메서드를 값으로 꺼내면 객체가 묶인다. 꺼낼 때마다 같은 값이다
let say = c.speak
print(say(), say == c.speak)

-- 객체마다 다른 함수: 선언된 필드에 넣는다. 보통 함수라 self가 없고 바깥 이름 d를 쓴다
d.trick = func(thing)
    return `{d.name}가 {thing}을(를) 물어 왔다`
end
print(d.trick('공'))

-- 리스트에 담아 한꺼번에
let zoo = {d, c, Dog('흰둥이', '삽살개')}
for a in zoo do print(a.speak()) end

-- 자식이 꼭 만들어야 하는 메서드: 부모에서 오류를 낸다
class Shape
    func area() error('Shape.area() must be overridden', 2) end
    func describe()
        return '넓이 %.1f':format(self.area())
    end
end

class Rect2(Shape)
    let w, h = 0, 0
    func init(w, h)
        self.w = w
        self.h = h
    end
    func area() return self.w * self.h end
end

class Circle2(Shape)
    let r = 0
    func init(r) self.r = r end
    func area() return math.pi * self.r * self.r end
end

for sh in {Rect2(3, 4), Circle2(1)} do print(sh.describe()) end
```

출력

```
바둑이: 멍멍!
나비: 야옹
진돗개 2
Animal(바둑이) Animal(나비)
true false
class obj
나비: 야옹 true
바둑이가 공을(를) 물어 왔다
바둑이: 멍멍!
나비: 야옹
흰둥이: 멍멍!
넓이 12.0
넓이 3.1
```

---

## 10. 모듈

```lua
-- geom.sf
const PI2 = math.pi * 2

func dist(x1, y1, x2, y2)
    let dx, dy = x2 - x1, y2 - y1
    return math.sqrt(dx * dx + dy * dy)
end

class Vec
    let x, y = 0, 0
    func init(x, y)
        self.x = x
        self.y = y
    end
    func add(o) return Vec(self.x + o.x, self.y + o.y) end
    func length() return dist(0, 0, self.x, self.y) end
    func toStr()
        return `({self.x}, {self.y})`
    end
end
```

```lua
-- main.sf
import geom
import geom (Vec)

print(geom.dist(0, 0, 3, 4))
let v = Vec(1, 2).add(Vec(2, 2))
print(v, v.length())
print('%.4f':format(geom.PI2))
```

출력

```
5
(3, 4) 5
6.2832
```

---

## 11. 오류 처리

```lua
func divide(a, b)
    if b == 0 then error('0으로 나눌 수 없다', 2) end
    return a / b
end

let ok, result = pcall(divide, 10, 2)
print(ok, result)

let ok2, msg = pcall(func() return divide(1, 0) end)   -- level 2: divide를 부른 이 줄
print(ok2, msg)

-- 없는 키, 범위 밖 인덱스도 잡을 수 있다
let ok3, msg3 = pcall(func()
    let d = {a = 1}
    return d.b
end)
print(ok3, msg3)

let ok4, msg4 = pcall(func() return {1, 2}[5] end)
print(ok4, msg4)

let ok5, msg5 = pcall(func() return 7 // 0 end)
print(ok5, msg5)

-- assert
func setHp(v)
    assert(type(v) == 'num', 'hp는 숫자여야 한다')
    return v
end
print(pcall(setHp, '100'))
```

출력 (`main.sf:줄:` 부분은 실제 줄 번호)

```
true 5
false main.sf:9: 0으로 나눌 수 없다
false main.sf:15: key 'b' not found in dict
false main.sf:19: list index 5 out of range (length 2)
false main.sf:22: integer division by zero
false main.sf:27: hp는 숫자여야 한다
```

---

## 12. 상수와 잠그기

```lua
const MAX_HP = 100
const W, H = 1080, 1920
const FRAME_MS = 1000 / 60            -- 컴파일할 때 계산된다

const config = {speed = 5}
config.speed = 10                     -- 내용은 바꿀 수 있다
print(config.speed)

const COLORS = freeze({RED = '#f00', BLUE = '#00f'})
print(isFrozen(COLORS))
let ok, msg = pcall(func() COLORS.RED = '#ff0000' end)
print(ok, msg)

print(MAX_HP, W * H, '%.2f':format(FRAME_MS))
```

출력

```
10
true
false main.sf:11: cannot modify a frozen dict; change a copy (d:copy())
100 2073600 16.67
```

---

## 13. 종합: 단어 세기

```lua
let text = [[
사과 배 사과 포도
배 사과 귤
]]

let counts = {=}
for word in text:matchAll('%S+') do               -- 공백이 아닌 글자 덩어리
    counts[word] = counts:get(word, 0) + 1
end

-- 많이 나온 순서로 정렬 (같으면 이름순)
let words = counts:keys()
words:sort(func(a, b)
    if counts[a] ~= counts[b] then return counts[a] > counts[b] end
    return a < b
end)

for i, w in words do
    print('%d. %s %s':format(i + 1, w, '*':rep(counts[w])))
end
print('단어 종류:', len(counts))
```

출력

```
1. 사과 ***
2. 배 **
3. 귤 *
4. 포도 *
단어 종류: 4
```

---

## 14. 종합: 격자 게임판

```lua
const W, H = 5, 4

class Board
    let cells = {}

    func init()
        for i = 1, W * H do self.cells:push('.') end
    end

    func set(x, y, ch)
        self.cells[y * W + x] = ch
        return self
    end

    func get(x, y) return self.cells[y * W + x] end

    func posOf(i)                      -- 1차원 번호 → 좌표
        return i % W, i // W
    end

    func count(ch)
        let n = 0
        for c in self.cells do
            if c == ch then n += 1 end
        end
        return n
    end

    func toStr()
        let rows = {}
        for y = 0, H - 1 do
            rows:push(self.cells:slice(y * W, (y + 1) * W):join(''))
        end
        return rows:join('\n')
    end
end

let b = Board()
b.set(0, 0, '@').set(4, 3, '$').set(2, 1, '#').set(2, 2, '#')
print(b)

let x, y = b.posOf(17)
print('17번 칸 =', x, y, b.get(x, y))
print('벽 개수', b.count('#'))
```

출력

```
@....
..#..
..#..
....$
17번 칸 = 2 3 .
벽 개수 2
```

---

## 15. 호스트와 함께: 게임 객체

Sofia를 게임 엔진(호스트)에 넣어 쓰는 예다. `Circle`, `Group`, `Text`, `Timer`, `Color`, `screen`과 `update`·`onTap` 콜백 규칙은 **호스트가 등록한 것**이다([grammar.md](grammar.md) 5장). 출력은 화면이므로 싣지 않는다.

```lua
-- main.sf
const SPEED = 12

class Bullet(Circle)
    func init(x, y)
        super.init(8, {fill = Color.YELLOW})
        self.setXY(x, y)
    end

    func update(e)
        self.setY(self.getY() - SPEED)
        if self.getY() < 0 then return true end      -- 호스트 규칙: true면 삭제
    end
end

class Player(Group)
    let body
    let shots = 0

    func init()
        super.init()
        self.body = Circle(40, {fill = Color.SKY_BLUE}).addTo(self)
        self.setXY(screen.centerX, screen.endY - 200)
    end

    func fire()
        Bullet(self.getX(), self.getY() - 50)
        self.shots += 1
    end

    func onTap(e)
        self.fire()
    end
end

let player = Player()

class ShotLabel(Text)                      -- 콜백은 호스트 클래스를 상속한 클래스의 메서드로
    func update(e)
        self.setString(`발사: {player.shots}`)   -- player는 이 클래스보다 위에 선언되어 있다
    end
end

let label = ShotLabel('발사: 0', {fontSize = 50}).setXY(screen.centerX, 100)

Timer(500, player.fire, math.huge)         -- 묶인 메서드를 콜백으로 (끝없이 반복)
```

---

## 16. 복합 대입, if 식, 보간

```lua
-- 복합 대입
let score = 0
score += 10
score *= 3
score -= 5
print(score)

let name = '용사'
name += '님'                     -- 문자열끼리는 연결
print(name)

let counts = {apple = 1}
counts.apple += 2
print(counts.apple)

let l = {1, 2, 3}
for i, v in l do l[i] *= 10 end        -- 번호가 필요해도 일반 for
print(l)

-- if 식
let hp, maxHp = 35, 100
let state = if hp <= 0 then '쓰러짐' elseif hp < maxHp // 2 then '위험' else '정상'
print(state)

let isBoss = true
let drop1 = isBoss and false or true      -- 경고: and가 false를 내면 언제나 or로 넘어간다
let drop2 = if isBoss then false else true
print(drop1, drop2)

-- 문자열 보간
print(`HP: {hp}/{maxHp} ({hp * 100 // maxHp}%)`)
print(`목록 {l}, 상태 {state}`)
print(`평균 {'%.1f':format(92.456)}점`)
print(`중괄호는 \{이렇게\}`)
print(`이름 {len(name)}글자`)
```

출력

```
25
용사님
3
{10, 20, 30}
위험
true false
HP: 35/100 (35%)
목록 {10, 20, 30}, 상태 위험
평균 92.5점
중괄호는 {이렇게}
이름 3글자
```

- `drop1`은 의도와 달리 `true`다. 값을 고를 때는 if 식을 쓴다.
- 보간의 `{l}`은 `toStr(l)`이므로 리스트도 바로 들어간다.

---

## 부록. 오류가 나야 하는 코드

**컴파일 오류**

| 코드 | 이유 |
|---|---|
| `score = 0` | 선언하지 않은 이름에 대입 (`let score = 0`) |
| `print(scroe)` | 선언하지 않은 이름 읽기 |
| `local a = 1` | `local`은 없다 |
| `let func f() end` | `let func`는 없다. `func f() end`가 지역 함수다 |
| `function f() end` | `function`은 예약어가 아니다. 함수는 `func`로 정의한다 |
| `global = {=}`, `let global = 1` | `global`에는 대입·선언할 수 없다 |
| `func f() end`<br>`f = nil` | 함수 선언 이름에 대입 |
| `func f() end`<br>`func f() end` | 같은 범위에 같은 이름 두 번 |
| `let fact = func(n) return fact(n - 1) end` | 람다 안에서 자기 이름은 아직 없다 (재귀는 `func fact(n)`으로) |
| `func f() return limit end`<br>`let limit = 1` | 함수 안에서도 `let`은 위에 있는 것만 보인다: `'limit' is declared below function 'f'; move it above` |
| `const A` | 값 없는 `const` |
| `const A = 1`<br>`A = 2` | `const`에 대입 |
| `print = nil` | 미리 준비된 이름에 대입 |
| `let s = 'a' .. 'b'` | `..`는 없다 |
| `let k = l:push` | `:` 뒤에는 호출이 와야 한다 |
| `a, b += 1` | 복합 대입은 대상 하나 |
| `let y = (x += 1)` | 복합 대입은 문장이다 |
| `x++`, `s ..= 'a'` | 없는 기호: `x += 1`, `s += 'a'` |
| `let v = if a then 1` | if 식에는 `else`가 필요하다 |
| `let w = 1 + if a then 2 else 3` | 연산자 옆의 if 식은 괄호로: `1 + (if a then 2 else 3)` |
| `` `{}` ``, `` `여는 { 하나` `` | 빈 보간, 이스케이프하지 않은 `{` (`\{`) |
| `l:pushh(v)` | 세 모듈 어디에도 없는 함수: `no str/list/dict function named 'pushh'; did you mean 'push'? for an obj method use l.pushh(...)` |
| `'abc':push(1)` | 리터럴의 자료형 모듈에 없는 함수: `str value has no function 'push'` |
| `'abc'.upper()` | 리터럴에 `.`: `str value has no field 'upper'; use 'abc':upper(...)` |
| `(5):floor()` | 숫자에는 `:` 함수가 없다: `num value has no functions` |
| `enemy:hit(1)` | 객체 메서드에 `:`: `no str/list/dict function named 'hit'; did you mean 'get' or 'has'? for an obj method use enemy.hit(...)` |
| `let p = 2 ^ 10`, `x ^= 2` | `^`는 없다: `math.pow(2, 10)` |
| `import geom (count)` (`count`가 `let`) | `'count' is a let in module 'geom'; read it as geom.count` |
| `print(math)`, `let g = geom` | 모듈 이름은 값이 아니다: `module 'math' is not a value; use math.name` |
| `print 'hi'`, `f{x = 1}` | 호출 줄임은 없다: `print('hi')`, `f({x = 1})` |
| `let geom = require('geom')` | `require`는 없다: 파일 맨 위에 `import geom` |
| `let m = {1, x = 2}` | 리스트와 딕셔너리를 섞음 |
| `let g = {1, 2; 3, 4}` | 리터럴 안의 `;`: `';' cannot separate items; for rows write {{1, 2}, {3, 4}}` |
| `let a = 1; let b = 2` | 문장 사이의 `;`: `';' is not used; put each statement on its own line` |
| `let a = 1 let b = 2`, `if hit then hp -= 1 score += 5 end` | 한 줄에 두 문장: `two statements on one line; put each on its own line` |
| `let d = {[1] = 'a'}` | 딕셔너리 키는 문자열만 |
| `let d = {x = 1, ['x'] = 2}` | 같은 키 두 번 |
| `repeat … until x` | `repeat`은 없다 |
| `class A`<br>`func f() end`<br>`print(1)`<br>`end` | 클래스 본문에는 필드와 메서드만: `only fields (let) and methods (func) are allowed in a class body` |
| `class A hp = 3 end` | `use 'let hp = 3' to declare a field` |
| `class P`<br>`let health = 1`<br>`func f() self.helath = 2 end`<br>`end` | 선언하지 않은 필드: `field 'helath' not found in P obj; did you mean 'health'?` |
| `class P`<br>`let hit = 1`<br>`func hit() end`<br>`end` | 필드와 메서드 이름이 같다: `duplicate member 'hit' in class 'P'` |
| `let speed = 5`<br>`class P`<br>`let speed = 1`<br>`func go() return speed end`<br>`end` | 메서드 안에서 `self.` 빠뜨림: `'speed' is a field; write self.speed` |
| `func f()`<br>`return`<br>`print('x')`<br>`end` | `unreachable code after 'return'; delete it or put the return inside an if` |
| `class P`<br>`let _hp = 1`<br>`end`<br>`P()._hp` | 숨긴 멤버를 `self` 밖에서 씀: `'_hp' is private; use self._hp in a method, or d['_hp'] for a dict key` |
| `class P let n = self.x end` | `'self' cannot be used in a field default; set it in init` |
| `class A static func f() end end` | `'static' is not supported; use a module-level let or func` |
| `class A end`<br>`A.m = func() end`, `A.x = 1` | `class 'A' cannot be changed` |
| `func d.f() end` | `func a.b()` 문장은 없다: `d.f = func() end` |
| `let self = 1`, `let class = 2` | 예약어 |
| `if type(x) == 'number' then end` | `'number' is not a type name; did you mean 'num'?` |
| `str.upper('a')`, `list.push(l, 1)` | 모듈 이름으로 부르지 않는다: `cannot call str.upper('a') by module name; use 'a':upper()` |
| `class A end`<br>`print(A.count)` | `class 'A' has no fields; use an obj field or a module-level name` |
| `func f() return self.x end` | `'self' can only be used inside a method` |
| `let s = [==[ a ]==]` | 단계 있는 긴 괄호는 없다: `long brackets with '=' are not supported` |
| `class A func f() super.f() end end` | 부모 없는 클래스에서 `super` |
| `class A(B, C) end` | 부모는 하나만 |
| `class A : B end` | 상속은 괄호로: `class A(B)` |

**경고** (실행은 된다)

| 코드 | 경고 |
|---|---|
| `let list = {3, 1}`, `func f(str) end`, `import util as math` | `'list' shadows a built-in name` — 그 범위에서는 선언한 이름이 쓰인다. `list:sort()` 같은 `:` 호출은 그대로 된다 |
| `let x = 1`<br>`do let x = 2 end` | 바깥 지역 이름을 가림 |
| `if not a == b then end` | `(not a) == b`로 묶인다: `a ~= b`를 쓴다 |
| `let v = ok and false or true` | `'and false or' always gives the or side; use an if expression` |
| `class B(A) func init() end end` (`A`에 `init`이 있음) | 부모 생성자를 부르지 않음 |

**실행 오류**

| 코드 | 메시지 |
|---|---|
| `print('10' + 1)` | `cannot add str and num; convert with toStr()` |
| `print({1, 2}[2])` | `list index 2 out of range (length 2)` |
| `let l = {1, 2}`<br>`print(l[-1])` | `list index -1 out of range (length 2)` (음수 인덱스는 없다) |
| `let l = {1}`<br>`l:remove(l:indexOf(9))` | `indexOf`가 `nil`을 돌려주므로 `argument 1 of l:remove must be a num (got nil)` |
| `print({x = 1}.y)` | `key 'y' not found in dict` |
| `let d = {=}`<br>`d[1] = 'a'` | `dict key must be a str (got num)` |
| `let d = {x = 1}`<br>`d.x = nil` | 딕셔너리에 `nil` 대입 (`d:remove('x')`를 쓴다) |
| `print(5 // 0)` | `integer division by zero` |
| `let d = {=}`<br>`d.hits += 1` | `key 'hits' not found in dict` (먼저 읽으므로) |
| `let s = 'a'`<br>`s += 1` | `cannot add str and num; convert with toStr()` |
| `let l = {1, 2}`<br>`for v in l do l:push(v) end` | `cannot change list length while looping over it; loop over l:copy(), or remove backwards with a numeric for` |
| `let l = {1}`<br>`l.push(2)` | `list value has no field 'push'; use l:push(...)` |
| `let s = 'abc'`<br>`s.upper()` | `str value has no field 'upper'; use s:upper(...)` |
| `let l = {1}`<br>`l:upper()` | `list value has no function 'upper'` |
| `enemy:remove()` | `obj value cannot use ':'; use enemy.remove(...)` |
| `let d = {x = 1}`<br>`d.has('x')` | `key 'has' not found in dict; for the dict function use d:has(...)` |
| `let d = {}`<br>`d.x = 1` | `list value has no field 'x'; an empty dict is {=}, not {}` |
| `freeze({1}):push(2)` | `cannot modify a frozen list; change a copy (l:copy())` |
| `class S func area() error('S.area() must be overridden', 2) end end`<br>`S().area()` | `S.area() must be overridden` |
| `class A end`<br>`print(A().hp)` | `field 'hp' not found in A obj` |
| `class A func hit() end end`<br>`let a = A()`<br>`a.hit = 3` | `cannot assign to method 'hit' of A` |
| `class A end`<br>`let a = A()`<br>`a.tag = 'boss'` | 선언하지 않은 필드: `field 'tag' not found in A obj` |
| `class A end`<br>`A(1, 2)` | `class 'A' has no init; got 2 arguments` |
| `let k = 'x'`<br>`let d = {x = 1, [k] = 2}` | `duplicate key 'x' in dict literal` |
| `print(5 % 0)` | `modulo by zero` |
| `for e in getEnemies do end` | `cannot loop over a func; did you mean getEnemies()?` |
| `for k in {x = 1} do end` | `a dict needs two loop names; use for k, v in d, or for k in d:keys()` |
| `print(f())`<br>`let debug = true`<br>`func f() return debug end` | `'debug' used before its declaration` |
