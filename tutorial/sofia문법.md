# Sofia 기초 문법 튜토리얼

처음에는 동전 하나를 얻었다는 메시지만 출력해 보자. 마지막에는 여러 방을 지나며 동전과 보석을 모으고, 목표 점수를 넘으면 멈추는 보물 탐험 게임을 만든다. 모든 예제는 콘솔에서 실행할 수 있다.

## 실습 준비

1. 빈 폴더 `연습`을 만들고 그 안에 UTF-8 텍스트 파일 `main.sf`를 만든다.
2. 아래 예제 하나를 `main.sf`에 복사해 저장한다. **각 예제는 독립된 프로그램**이므로 다음 예제를 시작할 때 파일 내용을 교체한다. 모듈 실습에서만 두 파일을 함께 쓴다.
3. Sofia IDE에서는 파일을 열고 **F5**를 누른다. 터미널을 쓴다면 저장소의 `Sofia` 폴더 아래에 `연습`을 두고, `Sofia` 폴더에서 다음 명령을 실행한다. Python 3.10 이상이 필요하다. [IDE 사용법](https://github.com/salesiopark/sofia-ide#readme) · [콘솔 실행기](../0-AST-interpreter/README.md)

```powershell
python 0-AST-interpreter/run.py 연습/main.sf
```

각 예제의 **출력**을 먼저 가리고 결과를 예상해 보자. 실행한 뒤 숫자나 조건 하나를 바꾸어 어느 줄이 달라지는지 살펴보면 좋다.

## 1. 값을 저장하고 출력하기

### 첫 프로그램

`print()`는 괄호 안의 값을 한 줄에 출력한다. 따옴표 사이에 글을 쓰고, 설명을 덧붙일 때는 `--`로 주석을 시작한다.

```sofia
-- 여기는 보물 창고다
print('창고 문이 열렸다.')
print('얻은 동전', 3)
```

출력

```text
창고 문이 열렸다.
얻은 동전 3
```

### 동전을 모으는 변수

`let`으로 값을 기억할 이름을 만든다. `+=`는 현재 값에 더해 저장한다. 바뀌지 않을 가격은 `const`로 선언한다. 이름은 영문자나 밑줄로 시작하고, 문자열과 주석에는 한글을 쓸 수 있다.

```sofia
const PRICE = 4
let coins = 3
coins += 5
print('구매 전', coins)
coins -= PRICE
print('구매 후', coins)
```

출력

```text
구매 전 8
구매 후 4
```

### 숫자 나누기

열일곱 개의 보석을 주머니 하나에 다섯 개씩 담아 보자. `/`는 나눈 값, `//`는 나눈 값을 내림한 수, `%`는 나머지를 구한다.

```sofia
let gems = 17
print(gems / 5)
print('가득 찬 주머니', gems // 5)
print('남은 보석', gems % 5)
```

출력

```text
3.4
가득 찬 주머니 3
남은 보석 2
```

### 문장에 값 끼워 넣기

따옴표 문자열 안의 `{식}` 자리에 계산 결과가 들어간다. 이 기능을 문자열 보간이라고 한다. `+`는 숫자를 더할 때 쓴다.

```sofia
let hero = '나래'
let keys = 2
print('{hero}의 열쇠는 {keys}개')
print('하나 더 찾으면 {keys + 1}개')
```

출력

```text
나래의 열쇠는 2개
하나 더 찾으면 3개
```

### 숫자처럼 보이는 글자

`'12'`는 문자열이고 `12`는 숫자다. `type()`으로 종류를 보고 `toNum()`으로 바꿔 계산한다. 변환할 수 없는 글을 주면 값이 없다는 뜻의 `nil`을 돌려준다.

```sofia
let tag = '12'
print(type(tag), type(12))
print(toNum(tag) * 2)
print(toNum('열둘'))
```

출력

```text
str num
24
nil
```

## 2. 조건에 따라 선택하기

### 세 갈래로 나뉘는 체력 경고

조건을 `if … then`으로 시작하고, 다른 조건을 `elseif`, 남은 경우를 `else`에 쓴다. 위에서 처음 맞은 갈래 하나만 실행한다. `end`는 블록의 끝이다.

```sofia
let hp = 2
if hp <= 0 then
    print('쓰러졌다')
elseif hp <= 3 then
    print('물약을 마시자')
else
    print('계속 탐험하자')
end
```

출력

```text
물약을 마시자
```

### 안쪽 문이 열리는 조건

`==`는 두 값이 같은지, `~=`는 다른지 검사한다. `and`는 두 조건을 모두, `or`는 둘 중 하나를 만족하는지 확인할 때 쓴다. `not`은 참과 거짓을 뒤집는다.

```sofia
let keys = 0
let hasPass = true
let sealed = false
print(keys ~= 0)
print((keys > 0 or hasPass) and not sealed)
print(keys == 0)
```

출력

```text
false
true
true
```

### 0개여도 값은 있다

조건에서 거짓으로 취급되는 값은 `false`와 `nil`뿐이다. 동전을 가지고 있는지 확인하려면 개수를 직접 비교한다. 한 값을 고르는 `if … then … else …` 식은 변수에 바로 담을 수 있다.

```sofia
let coins = 0
if coins then
    print('개수가 기록되어 있다')
end
let wallet = if coins > 0 then '동전 있음' else '빈 지갑'
print(wallet)
```

출력

```text
개수가 기록되어 있다
빈 지갑
```

## 3. 같은 일을 반복하기

### 숫자를 세는 for

`for i = 시작, 끝 do`는 끝값까지 포함한다. 세 번째 수는 간격이다. 거꾸로 셀 때는 음수 간격을 적는다. 숫자 `for`는 "1부터 4까지"처럼 숫자를 셀 때 쓰고, 리스트의 원소를 차례대로 꺼낼 때는 4장의 `for i, item in bag`을 기본으로 쓴다.

```sofia
let total = 0
for i = 1, 4 do
    total += i
end
print('합계', total)
for n = 3, 1, -1 do
    print(n)
end
```

출력

```text
합계 10
3
2
1
```

### 조건이 참인 동안 걷기

남은 연료로 몇 번 움직일 수 있을까? `while`은 한 번 움직일 때마다 조건을 다시 확인한다. 반복 안에서 연료가 줄어드는 줄을 찾아보자.

```sofia
let fuel = 7
let steps = 0
while fuel >= 2 do
    fuel -= 2
    steps += 1
end
print('{steps}걸음, 남은 연료 {fuel}')
```

출력

```text
3걸음, 남은 연료 1
```

### 건너뛰기와 멈추기

2번 방은 비어 있고, 4번 방부터는 길이 막혔다. `for` 안의 `continue`는 다음 차례로 넘어가고, `break`는 반복문 전체에서 빠져나온다.

```sofia
for room = 1, 5 do
    if room == 2 then continue end
    if room == 4 then break end
    print('{room}번 방 조사')
end
```

출력

```text
1번 방 조사
3번 방 조사
```

## 4. 여러 값을 묶어 다루기

### 순서가 있는 가방

리스트는 `{값, 값}`으로 만든다. 첫 칸의 번호는 0이고 `len()`은 칸 수를 알려 준다. 끝에 물건을 넣을 때는 `:push()`를 쓴다.

```sofia
let bag = {'열쇠', '지도'}
print(bag[0])
bag[1] = '나침반'
bag:push('횃불')
print(len(bag), bag[len(bag) - 1])
for i, item in bag do
    print(i, item)
end
```

출력

```text
열쇠
3 횃불
0 열쇠
1 나침반
2 횃불
```

### 작은 타일 지도

리스트 안에 리스트를 넣으면 행과 열로 된 지도를 표현할 수 있다. `grid[y][x]`는 먼저 위에서 몇 번째 줄인지, 그다음 왼쪽에서 몇 번째 칸인지를 고른다.

```sofia
let grid = {{'.', '.', '#'}, {'#', '.', '.'}}
let x, y = 1, 0
grid[y][x] = '@'
for row in grid do
    print(row:join(''))
end
```

출력

```text
.@#
#..
```

### 이름으로 찾는 딕셔너리

빈 리스트는 `{}`, 빈 딕셔너리는 `{=}`다. 딕셔너리는 문자열 키에 값을 저장한다. 없는 키를 바로 읽으면 오류가 나므로, 처음 보는 전리품은 `:get(키, 0)`으로 0개부터 센다.

```sofia
let counts = {=}
for item in {'버섯', '약초', '버섯'} do
    counts[item] = counts:get(item, 0) + 1
end
print(counts['버섯'], counts['약초'])
print(counts:get('보석', 0))
let door = {open = false}
door.open = true
print(door.open)
```

출력

```text
2 1
0
true
```

### 한글 문자열 자르기

문자열도 0부터 센다. `:slice(시작, 끝)`은 시작 위치의 글자는 포함하고 끝 위치 바로 앞에서 멈춘다. 숫자 `for`의 끝값 규칙과 비교해 보자.

```sofia
let sign = '보물창고'
print(len(sign), sign[0])
print(sign:slice(2, 4))
print(sign:startsWith('보물'))
```

출력

```text
4 보
창고
true
```

### 끝값 규칙 비교: `for`와 `:slice`

숫자 `for`는 끝값을 **포함**하지만, 리스트와 문자열의 `:slice(i, j)`는 끝값 `j`를 **포함하지 않는다(`i` 이상 `j` 미만)**. 두 규칙이 다른 이유는 각자 가장 자연스럽게 쓰이는 상황이 다르기 때문이다.

| 구문 | 범위 | 주로 쓰는 상황과 장점 |
|---|---|---|
| `for i = 1, 4 do` | `1, 2, 3, 4` (끝 포함) | 숫자를 1부터 4까지 세거나, 정한 횟수만큼 반복할 때 직관적이다. |
| `x:slice(i, j)` | `i` 이상 `j` 미만 (끝 미포함) | 잘라낸 길이가 정확히 `j - i`이고, `slice(0, k)`와 `slice(k, len(x))`이 겹치지 않고 딱 이어진다. |
| `for i, v in l do` | `0`부터 끝까지 자동 | 리스트를 순회할 때 `len(l) - 1`을 계산할 필요가 없으므로 이 모양을 기본으로 쓴다. |

`slice`의 끝 인자를 생략하면(`x:slice(i)`) 끝까지 자른다. 리스트를 둘로 나누고 순회하는 예제로 두 규칙을 한눈에 비교해 보자.

```sofia
let loot = {'동전', '열쇠', '지도', '보석', '횃불'}

-- slice(i, j): i 이상 j 미만 (길이는 j - i)
print('앞 2개:', loot:slice(0, 2))
print('나머지:', loot:slice(2))
print('1 이상 4 미만:', loot:slice(1, 4))
print('빈 조각:', loot:slice(2, 2))

-- 리스트 순회는 for i, v in l을 기본으로 쓴다
for i, item in loot do
    print('{i}: {item}')
end

-- 숫자 for는 1부터 3까지 끝값을 포함해 센다
for n = 1, 3 do
    print('{n}번째 확인')
end
```

출력

```text
앞 2개: {'동전', '열쇠'}
나머지: {'지도', '보석', '횃불'}
1 이상 4 미만: {'열쇠', '지도', '보석'}
빈 조각: {}
0: 동전
1: 열쇠
2: 지도
3: 보석
4: 횃불
1번째 확인
2번째 확인
3번째 확인
```

## 5. 함수로 행동에 이름 붙이기

### 입력과 반환값

`func` 뒤에 이름과 매개변수를 적는다. `return`은 계산한 값을 호출한 곳으로 돌려준다. 지역 변수 `missing`은 이 함수 안에서만 쓴다.

```sofia
func heal(hp, amount, limit)
    let missing = limit - hp
    return hp + math.min(amount, missing)
end

print(heal(3, 2, 10))
print(heal(9, 5, 10))
```

출력

```text
5
10
```

### 기본값과 여러 결과

동전 묶음의 크기를 생략하면 5개 단위로 계산한다. 함수가 두 값을 반환하면 호출하는 쪽에서도 이름 둘로 받을 수 있다.

```sofia
func bundles(coins, size = 5)
    return coins // size, coins % size
end

let bags, loose = bundles(17)
print(bags, loose)
let pairs, single = bundles(17, 2)
print(pairs, single)
```

출력

```text
3 2
8 1
```

### 입력받은 문자열 검사하기

터미널에서 이 프로그램을 실행한 뒤 `7`을 입력하고 Enter를 누른다. 다시 실행해서 `일곱`을 입력하면 어느 갈래로 갈까? 아래 출력은 `7`을 입력한 경우다.

```sofia
print('동전 개수를 입력하세요.')
let line = input()
let coins = toNum(line)
if coins == nil then
    print('숫자로 입력해 주세요.')
else
    print('두 배 보상은 {coins * 2}개')
end
```

출력

```text
동전 개수를 입력하세요.
두 배 보상은 14개
```

## 6. 클래스로 상태와 행동 묶기

### 각자 열쇠를 보관하는 상자

클래스는 여러 객체가 따를 설계도다. `Chest(2)`로 객체를 만들면 `init`이 호출된다. `self`는 지금 메서드를 실행하는 객체를 가리킨다. 상자 두 개가 같은 메서드를 사용해도 각각 자기 수량을 기억한다.

```sofia
class Chest
    let keys = 0

    func init(keys)
        self.keys = keys
    end

    func take()
        if self.keys == 0 then return false end
        self.keys -= 1
        return true
    end
end

let blue = Chest(2)
let red = Chest(0)
print(blue.take(), blue.keys)
print(red.take(), red.keys)
```

출력

```text
true 1
false 0
```

호출 기호는 **무엇을 부르는지**로 고르면 된다.

| 코드 | 읽는 법 |
|---|---|
| `len(bag)` | 기본 함수에 가방을 넘긴다. |
| `math.min(a, b)` | 모듈에 속한 함수를 점으로 부른다. |
| `blue.take()` | 객체에 정의한 메서드를 점으로 부른다. |
| `bag:push(item)` | 리스트·문자열·딕셔너리에 제공되는 자료형 함수는 콜론으로 부른다. |

## 7. 모듈로 파일 나누기

상점 계산을 여러 곳에서 쓰게 되었다. 이번에는 `연습` 폴더에 `shop.sf`와 `main.sf`를 나란히 저장하고, **`main.sf`를 실행한다.**

**shop.sf**

```sofia
const PRICE = 4

func cost(count)
    return PRICE * count
end
```

**main.sf**

```sofia
import shop

func main()
    print('횃불 3개의 값은 {shop.cost(3)}')
end
```

출력

```text
횃불 3개의 값은 12
```

`import`는 파일 위쪽에 적고 모듈 이름에서 `.sf`를 뺀다. 실행기는 시작 파일의 최상위 문장들을 먼저 실행한 다음, 그 파일에 `func main()`이 있으면 호출한다. 그래서 앞의 한 파일 예제는 모두 `main()` 없이도 실행됐다. 가져온 모듈에 정의된 `main()`은 자동으로 호출되지 않는다.

## 8. 미니 프로젝트

### 목표 점수에 도달하면 탐험 끝

다시 `main.sf` 하나로 실행한다. 각 방은 전리품 이름과 개수를 가진 딕셔너리이고, 방들은 방문 순서대로 리스트에 들어 있다. 실행하기 전에 어느 방에서 목표 10점을 넘길지 계산해 보자.

```sofia
const GOAL = 10
const POINTS = {coin = 1, gem = 3}

func explore(rooms)
    let total = 0
    for index, room in rooms do
        let gain = POINTS[room.item] * room.count
        total += gain
        print('{index + 1}번 방: +{gain}점, 누적 {total}점')
        if total >= GOAL then break end
    end
    return total
end

let rooms = {
    {item = 'coin', count = 2},
    {item = 'gem', count = 3},
    {item = 'coin', count = 4},
}
let score = explore(rooms)
print(if score >= GOAL then '탐험 성공' else '다시 도전')
```

출력

```text
1번 방: +2점, 누적 2점
2번 방: +9점, 누적 11점
탐험 성공
```

**직접 바꿔 보기**

1. 목표를 14점으로 바꾼다. 세 번째 방까지 방문하고 15점으로 성공하면 된다.
2. 목표를 20점으로 바꾼다. 세 방의 합은 15점이다. 반복을 끝낸 이유와 마지막 문구가 어떻게 바뀌는지 확인한다.
3. 목표를 다시 10점으로 돌리고, 첫 방의 전리품을 `star` 한 개로 바꾼다. 가격표에 없는 키에서 실행이 멈춘다. 미등록 전리품을 0점으로 처리하려면 `POINTS[room.item]`을 `POINTS:get(room.item, 0)`으로 바꾼다. 방별 누적 점수가 0, 9, 13이면 성공이다.

## 오류를 만났을 때

메시지가 `main.sf:4:`로 시작하면 `main.sf`의 네 번째 줄부터 살펴본다. 블록 끝이나 따옴표를 빠뜨린 경우에는 그 앞줄도 확인한다.

| 증상 | 확인할 곳 |
|---|---|
| 변수 이름을 찾을 수 없다 | 처음 대입할 때 `let`을 썼는지, 선언한 블록 안인지, 대소문자가 맞는지 확인한다. |
| 첫 번째 또는 마지막 칸에서 인덱스 오류가 난다 | 길이 3인 리스트의 유효한 번호는 0, 1, 2다. 마지막 값은 `bag[len(bag) - 1]`이다. 리스트를 돌 때는 숫자 `for` 대신 `for i, v in bag`을 쓴다. |
| `:slice(i, j)`에서 `j`번 칸이 빠진다 | `:slice(i, j)`는 `i` 이상 `j` 미만이다(`j` 미포함). `j`번 칸까지 넣으려면 `j + 1`을, 끝까지 자르려면 `:slice(i)`를 쓴다. |
| 딕셔너리에서 키를 찾을 수 없다 | 고정 키의 철자를 확인한다. 없어도 되는 키라면 `:get(키, 기본값)`으로 읽는다. |
| 함수 호출에서 점과 콜론이 헷갈린다 | 객체 메서드에는 `chest.take()`, 리스트 함수에는 `bag:push('열쇠')`를 쓴다. |
| 글과 숫자를 더하다가 오류가 난다 | 문장을 만들 때는 `'점수 {score}'`, 숫자로 계산할 때는 `toNum()`을 쓴다. |

## 9. 기본 모듈 예제 (`math`, `str`, `list`, `dict`)

`math`, `str`, `list`, `dict` 네 모듈은 `import` 없이 어느 파일에서나 바로 쓸 수 있다. `math`는 `math.함수(...)`처럼 점으로 부르고, `str`·`list`·`dict`는 값 뒤에 콜론(`값:함수(...)`)으로 부른다. 앞 장에서 다루지 않은 자주 쓰는 함수들을 모듈별로 정리했다.

### `math` — 범위 제한, 반올림, 각도(도), 난수

`math.clamp(x, lo, hi)`는 값을 범위 안에 가둔다. 삼각함수(`sin`, `cos`, `atan`)는 라디안이 아니라 **도(degree)**를 쓰므로 `pixel`의 회전 각도와 그대로 맞는다. `math.random(a, b)`는 `a` 이상 `b` **이하**(끝값 포함) 정수이며, `math.randomSeed()`로 씨앗을 고정하면 매번 같은 결과를 재현할 수 있다.

```sofia
-- 체력 보정, 내림·올림·반올림, 절댓값
print('clamp:', math.clamp(120, 0, 100), math.clamp(-5, 0, 100))
print('floor/ceil/round:', math.floor(3.7), math.ceil(3.2), math.round(3.5))
print('abs/pow/sqrt:', math.abs(-12), math.pow(2, 5), math.sqrt(81))

-- 거리와 각도 (Sofia의 삼각함수는 라디안이 아니라 도(degree)다)
let dx, dy = 3, 4
print('거리:', math.sqrt(dx * dx + dy * dy))
print('각도(1, 1):', math.atan(1, 1), 'cos 60:', math.round(math.cos(60) * 100) / 100)

-- 난수: randomSeed로 같은 결과 재현, random(a, b)는 a 이상 b 이하
math.randomSeed(7)
print('주사위:', math.random(1, 6), math.random(1, 6), math.random(1, 6))
```

출력

```text
clamp: 100 0
floor/ceil/round: 3 4 4
abs/pow/sqrt: 12 32 9
거리: 5
각도(1, 1): 45 cos 60: 0.5
주사위: 3 2 4
```

### `str` — 문자열 다듬기, 찾기, 바꾸기, 형식 맞추기

문자열 함수는 **글자 그대로** 다루는 함수(`trim`, `split`, `contains`, `indexOf`, `replace`)와 **패턴**을 쓰는 함수(`match`, `matchAll`, `gsub`)가 나뉘어 있다. 단순 치환은 `:replace()`를 쓰고, 숫자(`%d`)나 한글(`%k`) 같은 패턴이 필요할 때 `:matchAll()`·`:gsub()`을 쓴다. 자리수·소수점 정렬에는 `:format()`을 쓴다.

```sofia
-- 글자 그대로 다듬고 나누고 바꾸기
let raw = '  coin, gem, key  '
let items = raw:trim():split(', ')
print('나눈 목록:', items)
print('대문자/반복:', items[0]:upper(), '★':rep(3))
print('포함/위치:', raw:contains('gem'), '보물창고':indexOf('창고'))
print('글자 바꾸기:', 'a.b.c':replace('.', '/'))

-- 패턴으로 숫자와 한글 꺼내기 (%d 숫자, %k 한글)
let log = '방 3에서 보석 12개 발견'
print('숫자들:', log:matchAll('%d+'))
print('단위 바꾸기:', log:gsub('(%d+)개', '%1점'))

-- format으로 폭과 소수 자리 맞추기
print('%-5s #%03d  %.1f점':format('나래', 7, 12.34))
```

출력

```text
나눈 목록: {'coin', 'gem', 'key'}
대문자/반복: COIN ★★★
포함/위치: true 2
글자 바꾸기: a/b/c
숫자들: {'3', '12'}
단위 바꾸기: 방 3에서 보석 12점 발견
나래    #007  12.3점
```

### `list` — 넣고 빼기, 걸러내기, 정렬, 섞기와 뽑기

`:insert`, `:remove`, `:pop`, `:sort`, `:shuffle`은 리스트 **제자리**를 바꾸고, `:copy`, `:filter`, `:map`, `:slice`는 **새 리스트**를 돌려준다. `:shuffle()`과 `:pick()`도 `math.randomSeed()`의 난수 상태를 함께 쓴다.

```sofia
-- 넣고 빼기, 찾기
let bag = {'열쇠', '지도', '횃불'}
bag:insert(1, '물약')
let removed = bag:remove(2)
let last = bag:pop()
print('현재:', bag, '뺀 값:', removed, last)
print('물약 위치/포함:', bag:indexOf('물약'), bag:contains('열쇠'))

-- 복사, 걸러내기(filter), 바꾸기(map), 정렬(sort)
let scores = {30, 10, 50, 20, 40}
let top = scores:filter(func(x) return x >= 30 end)
let bonus = top:map(func(x) return x + 5 end)
let desc = bonus:copy()
desc:sort(func(a, b) return a > b end)
print('원본:', scores)
print('30 이상 +5 내림차순:', desc)

-- 섞기(shuffle)와 하나 뽑기(pick)도 math.randomSeed를 따른다
math.randomSeed(42)
let deck = {'동전', '보석', '열쇠', '함정'}
deck:shuffle()
print('섞은 카드:', deck, '뽑기:', deck:pick())
```

출력

```text
현재: {'열쇠', '물약'} 뺀 값: 지도 횃불
물약 위치/포함: 1 true
원본: {30, 10, 50, 20, 40}
30 이상 +5 내림차순: {55, 45, 35}
섞은 카드: {'열쇠', '보석', '함정', '동전'} 뽑기: 보석
```

### `dict` — 키 확인, 삭제, 복사, 정렬해 순회하기

`:has(키)`로 존재 여부를 확인하고, `:remove(키)`로 키를 지운다(없는 키를 지워도 오류가 아니라 `nil`을 돌려준다). 원본을 보존하려면 `:copy()`로 얕은 복사본을 만든다. 키를 알파벳·가나다 순으로 출력하려면 `:keys()`로 리스트를 꺼낸 뒤 `:sort()`한다.

```sofia
let inv = {coin = 10, gem = 3, key = 1}
print('종류 수:', len(inv), '열쇠 있음:', inv:has('key'), '지도 있음:', inv:has('map'))

-- 얕은 복사(copy)와 키 삭제(remove: 없어도 오류 아님)
let backup = inv:copy()
let taken = inv:remove('key')
let none = inv:remove('map')
print('꺼낸 key:', taken, '없는 map:', none, '백업 key:', backup.key)

-- keys()로 키 목록을 얻어 정렬한 뒤 차례대로 출력
let ks = inv:keys()
ks:sort()
for k in ks do
    print('  {k}: {inv[k]}')
end
```

출력

```text
종류 수: 3 열쇠 있음: true 지도 있음: false
꺼낸 key: 1 없는 map: nil 백업 key: 1
  coin: 10
  gem: 3
```

더 연습하려면 조건과 반복은 [기초 예제 모음](../예제/예제1.md), 함수와 클래스는 [함수·클래스 예제](../예제/예제2.md), 여러 폴더의 import는 [폴더 구조 예제](../예제/폴더구조/README.md)에서 이어갈 수 있다. 정확한 문법 규칙과 함수 목록은 [언어명세](../언어명세.md), [표준 함수](../표준함수.md), [표준 모듈](../표준함수모듈.md)에 정리되어 있다.
