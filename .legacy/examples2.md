# SofiaScript 예제 2

- 작성: 2026-11-25
- 관련 문서: [examples.md](examples.md) (기본 예제), [grammar.md](grammar.md), [언어명세.md](언어명세.md), [class구문.md](class구문.md), [표준함수.md](표준함수.md), [import.md](import.md)

지금까지 정한 규칙만으로 쓴 예제다. 기본 문법을 하나씩 보이는 [examples.md](examples.md)와 달리, 여러 기능을 섞어 작은 문제를 푼다. 각 예제의 `출력`은 명세에서 계산한 기대 결과이며 인터프리터 시험용 기준 출력으로 쓸 수 있다.

| # | 예제 | 다루는 것 |
|---|---|---|
| 1 | FizzBuzz | if 식, 숫자 `for`, `%` |
| 2 | 문자열 가공 | `split`, `trim`, `format`, `indexOf`, `match`, `matchAll`, `gsub`(함수), `replace` |
| 3 | 시저 암호 | 글자 단위 `for`, `code`, `str.fromCode`, 음수 `%` |
| 4 | 점수 통계 | `for` 누적, `unpack`, `copy`, `sort`, `filter`, `map` |
| 5 | 인벤토리 | 딕셔너리, `get`, `has`, `remove`, `keys` |
| 6 | 고정 데이터 | `const`, `freeze`(얕게), 레코드 리스트 |
| 7 | 순위표 | 여러 기준 정렬, 안정 정렬 |
| 8 | 막대 그래프 | `format`의 폭·정렬, `rep` |
| 9 | 클로저 | 카운터 만들기, 메모, 반복 변수 잡기 |
| 10 | 재귀 | 하노이 탑, 순열 |
| 11 | 지뢰 찾기 숫자 | 문자열 리스트를 격자로, 범위 확인 |
| 12 | 미로 최단 경로 | 너비 우선 탐색, 큐, 경로 되짚기 |
| 13 | 벡터 클래스 | 필드 선언, 새 객체를 돌려주는 메서드, `return if`, `math` |
| 14 | 은행 계좌 | 상속, `super`, 숨긴 멤버 `_`, `error(…, 0)`, `pcall`, 모듈 최상위 값 |
| 15 | 상태 기계 | 상태 필드, 묶인 메서드를 `map`에 넘기기 |
| 16 | 명령어 해석 | `toNum`, `pcall`로 오류를 값으로, 딕셔너리 결과 |
| 17 | 템플릿 채우기 | `gsub`(함수), `d:get` |
| 18 | 모듈과 `global` | 여러 파일, `import`와 괄호 import, 공용 상태 |

---

## 1. FizzBuzz

```lua
let out = {}
for i = 1, 15 do
    out:push(if i % 15 == 0 then 'FizzBuzz'
             elseif i % 3 == 0 then 'Fizz'
             elseif i % 5 == 0 then 'Buzz'
             else toStr(i))
end
print(out:join(' '))
```

출력

```
1 2 Fizz 4 Buzz Fizz 7 8 Fizz Buzz 11 Fizz 13 14 FizzBuzz
```

- if 식이 인자 전체이므로 괄호가 필요 없다. 연산자 옆에 둘 때만 괄호로 감싼다.
- 숫자 `for`는 횟수를 셀 때 쓴다(1부터 15까지, 끝값 포함).

---

## 2. 문자열 가공

```lua
let line = '  김철수, 92.456 , warrior '
let parts = line:split(',')
print(len(parts))

let name = parts[0]:trim()
let score = toNum(parts[1]:trim())
let job = parts[2]:trim():upper()
print(`[{job}] {name}`)
print('%-6s|%6.1f|':format(name, score))      -- 폭은 글자 수

let msg = 'HP 35/100, MP 12/40'
print(msg:contains('MP'), msg:indexOf('MP'))  -- 글자 그대로: 위치 하나
print(msg:match('%d+/%d+'))                   -- 패턴: 맞는 부분

for m in msg:matchAll('%a+ %d+/%d+') do       -- 맞은 문자열들
    let kind, cur, full = m:match('(%a+) (%d+)/(%d+)')   -- 캡처는 match로
    print(kind, cur, full)
end

print(msg:gsub('%d+', func(d) return toStr(toNum(d) * 2) end))
print(msg:replace('/', ' of '))                -- 글자 그대로 바꾸기
```

출력

```
3
[WARRIOR] 김철수
김철수   |  92.5|
true 11
35/100
HP 35 100
MP 12 40
HP 70/200, MP 24/80
HP 35 of 100, MP 12 of 40
```

- `split`·`contains`·`indexOf`·`replace`는 글자 그대로, `match`·`matchAll`·`gsub`은 패턴이다.
- `matchAll`은 맞은 문자열 전체만 돌려준다. 캡처는 그 문자열에 `match`를 써서 꺼낸다.
- `gsub`은 새 문자열 하나만 돌려주므로 `print` 끝에 둬도 덤 값이 찍히지 않는다.

---

## 3. 시저 암호

```lua
func shift(ch, n)
    let c = ch:code()
    if c >= 65 and c <= 90 then                -- 'A'~'Z'
        return str.fromCode((c - 65 + n) % 26 + 65)
    elseif c >= 97 and c <= 122 then           -- 'a'~'z'
        return str.fromCode((c - 97 + n) % 26 + 97)
    end
    return ch                                  -- 영문자가 아니면 그대로
end

func caesar(s, n)
    let out = {}
    for ch in s do out:push(shift(ch, n)) end
    return out:join('')
end

let secret = caesar('Hello, Sofia!', 3)
print(secret)
print(caesar(secret, -3))
```

출력

```
Khoor, Vrild!
Hello, Sofia!
```

- `%`의 결과는 `b`의 부호를 따르므로 `n`이 음수여도 0~25가 나온다.
- `str.fromCode`는 값을 첫 인자로 받지 않으므로 모듈 형태로 부른다.
- 문자열을 `for ch in s`로 돌면 한 글자씩(한글도 한 글자) 나온다.

---

## 4. 점수 통계

```lua
let scores = {72, 95, 88, 61, 95, 79}

let total = 0
for v in scores do total += v end
let avg = total / len(scores)
print(`합계 {total}, 평균 {'%.1f':format(avg)}`)
print(`최고 {math.max(unpack(scores))}, 최저 {math.min(unpack(scores))}`)

let ranked = scores:copy()                     -- 원본은 두고 복사본을 정렬
ranked:sort(func(a, b) return a > b end)
print(ranked)
print(scores)
print(`88점은 {ranked:indexOf(88) + 1}등`)

let passed = scores:filter(func(v) return v >= 80 end)
print(passed, len(passed))
let tagged = {}
for i, v in scores do tagged:push(`{i}:{v}`) end   -- 번호가 필요하면 for
print(tagged:join(' '))
```

출력

```
합계 490, 평균 81.7
최고 95, 최저 61
{95, 95, 88, 79, 72, 61}
{72, 95, 88, 61, 95, 79}
88점은 3등
{95, 88, 95} 3
0:72 1:95 2:88 3:61 4:95 5:79
```

---

## 5. 인벤토리

```lua
let bag = {=}

func add(item, n)
    bag[item] = bag:get(item, 0) + n
end

func use(item)
    if not bag:has(item) then return false end
    bag[item] -= 1
    if bag[item] == 0 then bag:remove(item) end
    return true
end

add('potion', 3)
add('arrow', 20)
add('potion', 2)
print(bag)

print(use('potion'), use('key'))
for i = 1, 4 do use('potion') end
print(bag, len(bag))

-- 키 이름 순서로 돌기
let stock = {sword = 1, apple = 6, bow = 2}
let names = stock:keys()
names:sort()
for name in names do print(`{name}: {stock[name]}`) end
```

출력

```
{potion = 5, arrow = 20}
true false
{arrow = 20} 1
apple: 6
bow: 2
sword: 1
```

- 없는 키를 읽으면 오류이므로 `get(k, 기본값)`과 `has`를 쓴다.
- 딕셔너리는 넣은 순서로 돈다. 다른 순서가 필요하면 `keys()`를 정렬한다.

---

## 6. 고정 데이터

```lua
const LEVELS = freeze({
    {name = '숲', enemies = 3},
    {name = '동굴', enemies = 5},
})

for i, lv in LEVELS do
    print(`{i + 1}단계 {lv.name}: 적 {lv.enemies}`)
end

let ok = pcall(func() LEVELS:push({name = '성', enemies = 9}) end)
print(ok)                                      -- 잠긴 리스트는 바꿀 수 없다

LEVELS[0].enemies += 1                         -- freeze는 얕다: 안쪽 딕셔너리는 바뀐다
print(LEVELS[0].enemies, isFrozen(LEVELS), isFrozen(LEVELS[0]))
```

출력

```
1단계 숲: 적 3
2단계 동굴: 적 5
false
4 true false
```

- `const`는 이름만 고정하고, `freeze`는 내용을 잠근다. 둘은 따로다.

---

## 7. 순위표

```lua
let players = {
    {name = '하늘', score = 90, level = 3},
    {name = '바다', score = 75, level = 5},
    {name = '구름', score = 90, level = 2},
    {name = '별', score = 75, level = 5},
}

-- 점수 높은 순, 같으면 레벨 높은 순
players:sort(func(a, b)
    if a.score ~= b.score then return a.score > b.score end
    return a.level > b.level
end)

for i, p in players do
    print(`{i + 1}위 {p.name} {p.score}점 Lv.{p.level}`)
end
print(players:map(func(p) return p.name end):join(', '))
```

출력

```
1위 하늘 90점 Lv.3
2위 구름 90점 Lv.2
3위 바다 75점 Lv.5
4위 별 75점 Lv.5
하늘, 구름, 바다, 별
```

- `바다`와 `별`은 두 기준이 모두 같다. 정렬이 안정적이므로 원래 순서(`바다`가 먼저)를 지킨다.

---

## 8. 막대 그래프

```lua
let votes = {apple = 7, banana = 3, cherry = 5}

let total = 0
for k, v in votes do total += v end

let names = votes:keys()
names:sort(func(a, b) return votes[a] > votes[b] end)

for name in names do
    let n = votes[name]
    print('%-7s %-8s %d표 (%.1f%%)':format(name, '#':rep(n), n, n * 100 / total))
end
```

출력

```
apple   #######  7표 (46.7%)
cherry  #####    5표 (33.3%)
banana  ###      3표 (20.0%)
```

- 값을 끼워 넣기만 할 때는 보간, 폭·자리수가 필요할 때는 `format`이다.

---

## 9. 클로저

```lua
func makeCounter(start, step)
    let n = start
    return func()
        let cur = n
        n += step
        return cur
    end
end

let c1 = makeCounter(0, 1)
let c2 = makeCounter(100, -10)
print(c1(), c1(), c1())
print(c2(), c2())

-- 메모: 딕셔너리 키는 문자열이므로 toStr로 바꾼다
let memo = {=}
func fib(n)
    if n < 2 then return n end
    let key = toStr(n)
    if memo:has(key) then return memo[key] end
    let v = fib(n - 1) + fib(n - 2)
    memo[key] = v
    return v
end
print(fib(50))

-- 반복 변수는 반복마다 새로 생기므로 함수마다 다른 i를 잡는다
let fns = {}
for i = 1, 3 do fns:push(func() return i * 10 end) end
print(fns[0](), fns[1](), fns[2]())
```

출력

```
0 1 2
100 90
12586269025
10 20 30
```

- `fib`는 `memo`보다 아래에 선언되었으므로 `memo`를 쓸 수 있다(함수 안에서도 위에 있는 `let`만 보인다).

---

## 10. 재귀

```lua
-- 하노이 탑
let moves = {}
func hanoi(n, from, to, via)
    if n == 0 then return end
    hanoi(n - 1, from, via, to)
    moves:push(`{from}→{to}`)
    hanoi(n - 1, via, to, from)
end
hanoi(3, 'A', 'C', 'B')
print(len(moves))
print(moves:join(' '))

-- 순열
func permutations(items)
    if len(items) <= 1 then return {items:copy()} end
    let result = {}
    for i, first in items do
        let rest = items:copy()
        rest:remove(i)
        for p in permutations(rest) do
            p:insert(0, first)
            result:push(p)
        end
    end
    return result
end

let perms = permutations({'a', 'b', 'c'})
print(perms:map(func(p) return p:join('') end):join(' '))
```

출력

```
7
A→C A→B C→B A→C B→A B→C A→C
abc acb bac bca cab cba
```

- `for … in items`로 도는 중에 `items` 자체는 바꾸지 않는다. 바꾸는 것은 복사본 `rest`다.
- 둘 다 깊이가 입력에 따라 달라지는 탐색이라 재귀가 알맞다. 반복문으로 되는 일(합계, 횟수 세기)은 반복문으로 한다.

---

## 11. 지뢰 찾기 숫자

```lua
let board = {
    '*...',
    '..*.',
    '....',
}
const H = len(board)
const W = len(board[0])

func isMine(x, y)
    if x < 0 or y < 0 or x >= W or y >= H then return false end
    return board[y][x] == '*'
end

for y, line in board do
    let row = {}
    for x, ch in line do
        if ch == '*' then
            row:push('*')
        else
            let n = 0
            for dy = -1, 1 do
                for dx = -1, 1 do
                    if isMine(x + dx, y + dy) then n += 1 end
                end
            end
            row:push(if n == 0 then '.' else toStr(n))
        end
    end
    print(row:join(''))
end
```

출력

```
*211
12*1
.111
```

- 범위 밖 인덱스는 오류이므로 `isMine`이 먼저 범위를 확인한다.
- 문자열의 `board[y][x]`는 x번째 글자다.

---

## 12. 미로 최단 경로

```lua
let maze = {
    'S.#.',
    '..#.',
    '#...',
    '..#G',
}
const H = len(maze)
const W = len(maze[0])
const DIRS = {{1, 0}, {0, 1}, {-1, 0}, {0, -1}}   -- 오른쪽, 아래, 왼쪽, 위

func findChar(ch)
    for y, line in maze do
        let x = line:indexOf(ch)
        if x ~= nil then return x, y end
    end
end

let sx, sy = findChar('S')
let gx, gy = findChar('G')

-- 칸마다 거리(-1: 아직 안 감)와 이전 칸
let dist, prev = {}, {}
for line in maze do
    let d, p = {}, {}
    for ch in line do
        d:push(-1)
        p:push(nil)
    end
    dist:push(d)
    prev:push(p)
end

-- 너비 우선 탐색. 리스트를 큐로 쓰고 head로 앞을 가리킨다
let queue = {{sx, sy}}
dist[sy][sx] = 0
let head = 0
while head < len(queue) do
    let x, y = unpack(queue[head])
    head += 1
    for d in DIRS do
        let nx, ny = x + d[0], y + d[1]
        if nx >= 0 and ny >= 0 and nx < W and ny < H
                and maze[ny][nx] ~= '#' and dist[ny][nx] == -1 then
            dist[ny][nx] = dist[y][x] + 1
            prev[ny][nx] = {x, y}
            queue:push({nx, ny})
        end
    end
end
print('최단 거리:', dist[gy][gx])

-- 도착점에서 거꾸로 따라가며 길 표시
let grid = maze:map(func(line)
    let cells = {}
    for ch in line do cells:push(ch) end
    return cells
end)
let p = prev[gy][gx]
while p ~= nil do
    let px, py = unpack(p)
    if grid[py][px] == '.' then grid[py][px] = '*' end
    p = prev[py][px]
end
for cells in grid do print(cells:join('')) end
```

출력

```
최단 거리: 6
S*#.
.*#.
#***
..#G
```

- `while`로 도는 중에 `queue`에 넣는 것은 된다. 길이를 바꾸면 안 되는 것은 `for … in`으로 도는 리스트뿐이다.
- 리스트에는 `nil`도 원소로 들어간다(`prev`의 빈칸).

---

## 13. 벡터 클래스

```lua
class Vec
    let x, y = 0, 0
    func init(x, y)
        self.x = x
        self.y = y
    end
    func add(o) return Vec(self.x + o.x, self.y + o.y) end
    func scale(k) return Vec(self.x * k, self.y * k) end
    func length() return math.sqrt(self.x * self.x + self.y * self.y) end
    func normalized()
        let l = self.length()
        return if l == 0 then Vec(0, 0) else self.scale(1 / l)
    end
    func toStr() return '(%.2f, %.2f)':format(self.x, self.y) end
end

const GRAVITY = Vec(0, -1)
let pos, vel = Vec(0, 0), Vec(3, 4)
print(vel.length(), vel.normalized())
print('%.1f°':format(math.angle(0, 0, vel.x, vel.y)))   -- 각도는 도

for t = 1, 4 do
    pos = pos.add(vel)
    vel = vel.add(GRAVITY)
end
print(pos, vel)
```

출력

```
5 (0.60, 0.80)
53.1°
(12.00, 10.00) (3.00, 0.00)
```

- 메서드는 바뀐 새 객체를 돌려주므로 `GRAVITY`는 그대로다.
- 각도는 도다. 호스트의 회전 값과 같은 단위라 바꿀 필요가 없다.

---

## 14. 은행 계좌

```lua
let accountCount = 0                           -- 클래스 전체가 함께 쓰는 값: 모듈 최상위

class Account
    let owner
    let _balance = 0                           -- 숨긴 필드: 밖에서는 deposit·withdraw로만 바꾼다
    let _log = {}                              -- 객체마다 새 리스트

    func init(owner, balance)
        self.owner = owner
        if balance ~= nil then self._balance = balance end
        accountCount += 1
    end

    func balance() return self._balance end
    func history() return self._log:copy() end  -- 복사본을 준다: 밖에서 고쳐도 기록은 그대로

    func deposit(amount)
        self._record(amount, `+{amount}`)
        return self
    end

    func withdraw(amount)
        if amount > self._balance then
            error(`잔액 부족: {self._balance}원`, 0)   -- 0: 위치를 붙이지 않는다
        end
        self._record(-amount, `-{amount}`)
        return self
    end

    func _record(change, text)                 -- 숨긴 메서드
        self._balance += change
        self._log:push(text)
    end

    func toStr()
        return `{self.owner}: {self._balance}원`
    end
end

class Savings(Account)
    let rate = 0

    func init(owner, balance, rate)
        super.init(owner, balance)
        self.rate = rate
    end

    func addInterest()
        return self.deposit(math.floor(self._balance * self.rate))   -- 자식도 self._balance를 쓴다
    end

    func withdraw(amount)
        return super.withdraw(amount + 500)    -- 수수료 500원
    end
end

let a = Account('민수', 10000)
a.deposit(5000).withdraw(3000)
print(a, a.history())
-- a._balance = 0 은 컴파일 오류: '_balance' is private; use self._balance in a method, or d['_balance'] for a dict key

let s = Savings('지영', 100000, 0.02)
s.addInterest()
s.withdraw(10000)
print(s, s.history(), s.balance())

let ok, err = pcall(func() a.withdraw(999999) end)
print(ok, err)
print(isObj(s, Account), isObj(a, Savings), accountCount)
```

출력

```
민수: 12000원 {'+5000', '-3000'}
지영: 91500원 {'+2000', '-10500'} 91500
false 잔액 부족: 12000원
true false 2
```

- 필드는 본문에 `let`으로 선언하고 `init`에서는 값만 넣는다. 공유 값(`accountCount`)은 모듈 최상위에 둔다.
- `_balance`, `_log`, `_record`는 숨긴 멤버라 `self._이름`으로만 쓴다. 잔액은 `deposit`·`withdraw`를 거쳐야만 바뀌고, 밖에서는 `balance()`·`history()`로 읽는다.
- `Savings`는 부모의 필드(`owner`, `_balance`, `_log`)를 물려받고 `rate`만 더 선언한다. 같은 객체이므로 자식 메서드에서도 `self._balance`를 쓸 수 있다.
- `Savings`는 `deposit`·`toStr`을 물려받고, `withdraw`만 덮어써서 `super.withdraw`로 부모 동작을 잇는다.

---

## 15. 상태 기계

```lua
class Guard
    let name
    let state = 'patrol'
    let timer = 0

    func init(name)
        self.name = name
    end

    func update(seesPlayer)
        if self.state == 'patrol' then
            if seesPlayer then self.state = 'chase' end
        elseif self.state == 'chase' then
            if not seesPlayer then
                self.state = 'search'
                self.timer = 2
            end
        elseif self.state == 'search' then
            if seesPlayer then
                self.state = 'chase'
            else
                self.timer -= 1
                if self.timer == 0 then self.state = 'patrol' end
            end
        end
        return self.state
    end
end

let g = Guard('경비')
let sight = {false, true, true, false, false, false, true, false}
let states = sight:map(g.update)               -- 묶인 메서드를 함수 값으로 넘긴다
print(states:join(' > '))
print(g.update == g.update)
```

출력

```
patrol > chase > chase > search > search > patrol > chase > search
true
```

- `g.update`를 부르지 않고 꺼내면 `g`가 묶인 함수다. `map`은 원소 하나만 넘기므로 `g.update(v)`가 된다.
- 같은 객체에서 같은 메서드를 꺼내면 언제나 같은 값이다.

---

## 16. 명령어 해석

```lua
func parseCommand(line)
    let parts = line:trim():split(' ')
    let cmd = parts[0]
    if cmd == 'move' then
        if len(parts) < 3 then error('move에는 x, y가 필요하다', 0) end
        let x, y = toNum(parts[1]), toNum(parts[2])
        if x == nil or y == nil then error(`좌표가 숫자가 아니다: {line}`, 0) end
        return {cmd = 'move', x = x, y = y}
    elseif cmd == 'say' then
        return {cmd = 'say', text = parts:slice(1):join(' ')}
    end
    error(`모르는 명령: {cmd}`, 0)
end

for line in {'move 3 4', 'say 안녕 친구', 'move 3', 'move a b', 'jump'} do
    let ok, result = pcall(parseCommand, line)
    print(if ok then `OK  {result}` else `ERR {result}`)
end
```

출력

```
OK  {cmd = 'move', x = 3, y = 4}
OK  {cmd = 'say', text = '안녕 친구'}
ERR move에는 x, y가 필요하다
ERR 좌표가 숫자가 아니다: move a b
ERR 모르는 명령: jump
```

- 숫자로 바꾸기는 `toNum`이 `nil`로 실패를 알려 주므로 `pcall`이 필요 없다. 여기서 `pcall`은 `error`로 실패를 알리는 함수(`parseCommand`)를 부를 때만 쓴다.

---

## 17. 템플릿 채우기

```lua
let tpl = '{name}님, {item}을(를) {count}개 얻었다! {unknown}'
let data = {name = '용사', item = '포션', count = '3'}
print(tpl:gsub('{(%a+)}', func(k) return data:get(k, '{' + k + '}') end))
```

출력

```
용사님, 포션을(를) 3개 얻었다! {unknown}
```

- `gsub`에 함수를 주면 캡처(`name` 등)를 받아 바꿀 문자열을 돌려준다. 없는 키(`unknown`)는 `d:get`의 기본값으로 원래 글자를 돌려준다. 없는 키를 어떻게 할지가 코드에 드러난다.
- 작은따옴표 문자열 안의 `{name}`은 보간이 아니라 글자 그대로다. 보간은 백틱 문자열에서만 된다.

---

## 18. 모듈과 `global`

```lua
-- config.sf
const W, H = 480, 320
const START_HP = 3
```

```lua
-- score.sf
let best = 0                       -- 다른 파일은 score.best로 읽기만 한다

func submit(points)
    if points > best then best = points end
    global.plays = global:get('plays', 0) + 1
end
```

```lua
-- main.sf
import config (W, H, START_HP)     -- const는 괄호로 바로 가져온다
import score                       -- let은 score.best로 읽는다
import score (submit)              -- func도 괄호로

submit(120)
submit(80)
submit(150)
print(score.best, global.plays)
print(`화면 {W}x{H}, 시작 HP {START_HP}`)
```

출력

```
150 3
화면 480x320, 시작 HP 3
```

- `import score (best)`는 컴파일 오류다. 바뀔 수 있는 `let`은 주인이 보이도록 `score.best`로 읽는다.
- `score`는 값이 아니라 이름 공간이다. `print(score)`는 컴파일 오류다.
- 여러 파일이 함께 바꾸는 값은 `global`에 둔다. 키는 실행 때 확인하므로 처음 읽을 때는 `global:get(k, 기본값)`을 쓴다.
