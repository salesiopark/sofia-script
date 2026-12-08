# `continue`가 꼭 필요한가

- 날짜: 2026-11-27
- 결과: **`continue`를 넣는다. `for` 안에서만 쓸 수 있다(선택 C).** 가장 안쪽 반복이 `while`이면 컴파일 오류다. 예약어는 25개가 되었다.
  - [언어명세](../언어명세.md): 0장, 1.2, 1.5, 2.2, 2.6, 5.6, 8.2, 부록 A, 부록 B
  - [예제](../예제/예제.md): 예제 4, 부록 A
  - [VM개발방향](../VM개발방향.md): 6.2
- 관련: [언어에-빠진-기능.md](언어에-빠진-기능.md) (남은 후보로 올라왔던 항목), [while을-for로.md](while을-for로.md) (무한 루프를 피한 다른 결정)

## 질문

> continue가 꼭 필요한지 다시 한번 깊게 검토해줄래?

## 답변

### 0. 결론

**꼭 필요한 기능은 아니다.** `if`로 감싸거나 몸통을 함수로 빼서 `return`하면 같은 일을 할 수 있다.

그래도 **`for` 안에서만 쓰는 `continue`를 넣는 편이 낫다.** 이유는 셋이다.

- Lua가 `continue`를 뺀 기술적 이유가 Sofia에는 없다.
- Lua가 대신 쓰던 `goto continue`도 Sofia에는 없다.
- `while`에서만 생기는 무한 루프 위험은 "`for` 안에서만"이라는 한 줄로 막을 수 있다.

### 1. 지금 무엇이 불편한가

```lua
-- continue가 있으면: 건너뛸 조건을 생각한 그대로 쓴다
for e in enemies do
    if e.dead then continue end
    if not e.visible then continue end
    e.move(dt)
    e.checkHit(player)
end

-- 지금: 조건을 뒤집어 몸통 전체를 감싼다
for e in enemies do
    if not e.dead and e.visible then
        e.move(dt)
        e.checkHit(player)
    end
end
```

| 불편 | 설명 |
|---|---|
| **조건을 뒤집어야 한다** | "죽었거나 안 보이면 건너뛴다"를 "죽지 않았고 보이면 한다"로 바꿔야 한다. `not (a or b)` = `not a and not b` 변환은 처음 배우는 사람이 자주 틀린다. Sofia가 `not a == b`를 경고하는 것(8.5)도 부정이 헷갈리기 쉬워서다. 그때까지의 오류 메시지 `put the rest of the loop body inside an if`도 사실상 "조건을 뒤집으라"는 뜻이었다 |
| **들여쓰기가 는다** | 거르는 조건이 따로따로 생기면 `if` 안에 `if`가 겹친다 |
| **다른 언어에서 오면 기대한다** | C, Java, JS, Python, Go, Rust, C#, Swift, Kotlin, Luau에 모두 있다. 없는 쪽은 Lua뿐이다 |

### 2. Lua는 왜 뺐나: Sofia에는 해당하지 않는다

Lua 팀이 든 주된 기술적 이유는 `repeat … until`과의 충돌이다.

```lua
repeat
    if skip then continue end   -- until로 바로 간다
    local done = check()
until done                      -- 그런데 done의 선언은 건너뛰었다
```

- `until` 조건은 몸통의 지역 변수를 볼 수 있다. 그래서 `continue`가 그 선언을 건너뛰면 뜻이 정해지지 않는다.
- Lua는 `continue`를 넣지 않고, 5.2부터 `goto continue`를 대신 쓰게 했다.
- Luau는 이 경우만 따로 막는 규칙을 두고 `continue`를 넣었다.

| | Lua | Sofia |
|---|---|---|
| `repeat … until` | 있다 → `continue`와 충돌한다 | **없다** (5.6) |
| 대신 쓰는 방법 | `goto continue` + `::continue::` | **`goto`도 없다** |

Lua가 뺀 이유는 Sofia에서 사라졌는데, Lua 사용자가 대신 쓰던 방법도 함께 사라진 상태다. 그래서 설계철학 2로 보면 "Lua에 없으니 뺀다"보다 "Lua가 `goto`로 하던 일을 막았으니 그 자리를 채운다"에 가깝다.

### 3. 넣으면 생기는 위험: `while`의 무한 루프

```lua
let i = 0
while i < len(l) do
    if l[i] == nil then continue end   -- i += 1을 건너뛴다 → 무한 루프
    total += l[i]
    i += 1
end
```

- `for`는 다음 값으로 넘어가는 일을 **반복문 머리**가 한다. 그래서 `continue`가 몸통을 건너뛰어도 언제나 다음 차례로 간다.
- `while`은 그 일을 **몸통**이 한다. 그래서 건너뛰면 영원히 같은 자리에 머물 수 있다.
- Sofia는 무한 루프를 특히 피해 왔다. 부록 B의 "반복자 함수 없음"과 [`for 조건 do` 거절](while을-for로.md)이 그 예다. 게임에서는 무한 루프가 오류 메시지 없이 화면이 멈추는 것으로 나타나기 때문이다.

### 4. 세 가지 선택

| | (A) 지금대로 빼 두고 이유 기록 | (B) 모든 반복문에서 | (C) `for` 안에서만 |
|---|---|---|---|
| 배울 것 | 없음 | `continue` 하나 | `continue` 하나 + "`for`에서만" |
| 거르는 코드 | 조건을 뒤집어 감싼다 | 생각한 그대로 쓴다 | 생각한 그대로 쓴다. 목록을 도는 일은 대부분 `for`다(5.6 스타일) |
| 무한 루프 위험 | 없음 | `while`에 있다 | 없음 |
| 예외 규칙 | 없음 | 없음 | 하나. 다만 이유를 한 문장으로 설명할 수 있다 |
| 예약어 | 24개 | 25개 | 25개 |
| 같은 일에 두 방법 | 아니다 | 거르기를 `if`로도 `continue`로도 쓴다 | (B)와 같다 |

- "같은 일에 두 방법"이라는 지적은 `break`에도 똑같이 해당한다(`while flag do`와 `break`). 그런데 `break`는 이미 받아들였다.
- 일찍 빠져나가기(`break`, `return`)는 있는데 일찍 다음으로 넘어가기만 없다는 것이 오히려 비대칭이다.

### 5. 권장: (C)

규칙:

- `continue`는 가장 안쪽 `for`의 다음 차례로 간다.
- 블록의 마지막 문장이어야 한다(1.2의 `break`·`return`과 같다).
- 람다 안에서 바깥 반복으로 넘어가지 못한다(`break`와 같다).
- 가장 안쪽 반복이 `while`이면 컴파일 오류다: `'continue' cannot be used in a while loop; put the rest of the body inside an if`
- 반복문 밖이면 컴파일 오류다: `cannot use 'continue' outside a loop`

## 반영 (선택 C)

| 문서 | 위치 | 내용 |
|---|---|---|
| 언어명세 | 0장 표 | 반복 줄에 "`continue`는 `for` 안에서만"을 넣고, "없는 것"에서 `continue`를 뺐다 |
| 언어명세 | 1.2 | "`return`, `break`, `continue`는 블록의 마지막 문장", `unreachable code after 'continue'` |
| 언어명세 | 1.5 | 예약어 25개. 선언하지 않은 `continue`에 대한 전용 메시지 설명을 뺐다 |
| 언어명세 | 2.2, 2.6 | `laststat`에 `continue`, 쓰는 자리 |
| 언어명세 | 5.6 | `continue` 설명, 예, `for`에서만 쓰는 이유 |
| 언어명세 | 8.2 | 새 오류 두 줄, `unreachable` 줄. "없는 문법" 줄에서 `continue`를 뺐다 |
| 언어명세 | 부록 A | 받아들일 조각 둘(`for` 안, `while` 안의 `for` 안), 거부할 조각 하나(`while true do continue end`) |
| 언어명세 | 부록 B | 결정과 이유 |
| 예제 | 4 | "홀수는 건너뛰고 짝수만 합하기"를 `continue`로 바꿨다(출력은 그대로 `짝수 합 30`). 설명에 `while`에서 못 쓰는 이유를 적었다 |
| 예제 | 부록 A | 컴파일 오류 셋(반복 밖, `while` 안, `continue` 뒤의 문장) |
| VM개발방향 | 6.2 | 새 명령 없이 `FORLOOP`·`ITERNEXT` 바로 앞(업밸류를 닫는 자리)으로 가는 `JMP` |

가장 안쪽 반복이 기준이다.

- `while` 안의 `for` 안에서는 쓸 수 있다.
- `for` 안의 `while` 안에서는 오류다.

---

## 이어진 질문: `while`에서 못 쓰는 이유와 다른 언어

> while안에서는 continue를 못쓰는 이유는? 다른 언어는 어떤가?

### 이유

`for`와 `while`은 **다음 차례로 넘어가는 일을 누가 하느냐**가 다르다.

```lua
-- for: 다음 값으로 넘어가는 일을 머리(for i = 1, 10)가 한다
for i = 1, 10 do
    if i % 2 == 1 then continue end    -- 몸통을 건너뛰어도 i는 다음 값이 된다
    sum += i
end

-- while: 다음 차례 준비(i += 1)를 몸통이 한다
let i = 0
while i < 10 do
    if i % 2 == 1 then continue end    -- i += 1까지 건너뛴다 → i가 1에 머문다
    sum += i
    i += 1
end
```

- 두 번째 코드는 `i`가 1이 되는 순간 영원히 1에 머문다.
- 오류 메시지도 없이 프로그램이 멈추고, 게임이면 화면이 굳는다.
- Sofia는 이런 "조용한 무한 루프"를 피하려고 다른 결정도 내렸다. "반복자 함수 없음"과 [`for 조건 do` 거절](while을-for로.md)이다. 그래서 `continue`는 `for`에만 허용했다.

### 다른 언어

Claude가 아는 범위에서, 주요 언어 가운데 **`while` 안의 `continue`를 막는 언어는 없다.** Sofia가 처음이다.

| 언어 | `while`에서 `continue` | 비고 |
|---|---|---|
| C, C++, Java, C#, JavaScript | 된다 | C의 `for`에서 `continue`는 증가식(`i++`)으로 간다. 그래서 C에서도 `for`는 안전하고 `while`은 위험하다. 구조가 Sofia와 같다 |
| Python | 된다 | 위의 무한 루프는 Python 입문자가 자주 묻는 실수다 |
| Go | 된다 | `while`이 없고 `for cond { }`로 쓴다. 같은 위험이 있다 |
| Rust, Swift, Kotlin | 된다 | |
| Ruby, Perl | 된다 (`next`) | |
| Luau | 된다 | `repeat … until` 조건이 건너뛴 지역 변수를 보는 경우만 막는다 |
| Lua | `continue`가 없다 | `goto continue`로 대신한다 |

규칙으로 `continue`를 아예 막는 쪽도 있다. 다만 `while`만이 아니라 모든 반복에서 막는다.

- 안전 중심의 C 코딩 기준인 MISRA C:2004는 `continue`를 쓰지 않게 했다. MISRA C:2012에서는 이 규칙이 빠진 것으로 알고 있다.
- JavaScript의 ESLint에는 `no-continue` 규칙이 있고, Airbnb 스타일 가이드가 이를 켠다.

(이 두 사례는 기억에 기댄 것이라 이번에 따로 확인하지 않았다.)

### 이 제한의 대가

**① 다른 언어에서 온 사람이 한 번은 걸린다.** 다만 실행 중에 조용히 멈추는 것이 아니라 컴파일 오류로 걸린다. 메시지가 고칠 방법을 알려 주므로 대가가 작다.

**② 안전한 `while`도 막힌다.** 다음 차례 준비를 `continue`보다 **앞에서** 하는 `while`은 실제로는 문제가 없다.

```lua
while len(queue) > 0 do
    let msg = queue:pop()            -- 다음 차례 준비가 맨 앞에 있다
    if msg.ignored then continue end -- 그래서 건너뛰어도 안전하다
    handle(msg)
end
```

컴파일러가 이런 경우를 확실하게 가려낼 수는 없다. 그래서 지금 규칙은 이런 코드도 막는다. 이때는 `if`로 감싼다. 안전하지만 보수적인 규칙이다.

### 선택지

| | 지금 (C) `for`에서만 | (B) 다른 언어처럼 어디서나 |
|---|---|---|
| 무한 루프 | 생길 수 없다 | `while`에서 생길 수 있다(오류 메시지 없이 멈춘다) |
| 다른 언어와 | 다르다. 대신 컴파일 오류로 바로 알려 준다 | 같다 |
| 안전한 `while` + `continue` | 막힌다 → `if`로 감싼다 | 된다 |

**결론: (C)를 유지한다.**

- Sofia의 다른 결정과 같은 기준이다. "조용히 틀리는 것보다 컴파일할 때 막는 것이 낫다."
- 목록을 도는 일은 거의 다 `for`이므로 막히는 경우가 드물다.
