# Berry, JerryScript, mruby: 마이크로컨트롤러에서 도는 스크립트 언어 셋

- 날짜: 2026-11-26
- 결과: 참고 자료다. 언어명세·VM개발방향은 바꾸지 않았다. 마지막 절에 Sofia에 참고할 점을 모았다.

## 질문

> Berry, JerryScript, mruby 의 자세한 설명을 discussion 폴더에 만들어줘. 내가 궁금해서 그래

[VM개발방향](../VM개발방향.md) 2장에 "마이크로컨트롤러에서 도는 스크립트 언어(Lua, MicroPython, Berry, JerryScript, mruby)도 C로 짜여 있다"는 문장이 있다. 그중 덜 알려진 셋을 정리한다. 내용은 2026-11-26에 각 언어의 공식 문서와 저장소에서 확인했다(맨 끝 "출처"). 출처에서 확인하지 못한 것은 "널리 알려진 것"이라고 따로 적었다.

---

## 0. 한눈에

| | Berry | JerryScript | mruby |
|---|---|---|---|
| 언어 | 독자 언어. Lua 구조를 참고하고 모양은 Python에 가깝다 | JavaScript (ECMAScript) | Ruby (ISO/IEC 30170의 일부) |
| 만든 곳 | Guan Wenliang (개인). 지금은 Tasmota 쪽이 릴리스를 낸다 | Samsung + 헝가리 세게드 대학 | Yukihiro "Matz" Matsumoto (Ruby를 만든 사람). 일본 경제산업성 지원 |
| 공개 | 매뉴얼 2019년. v1.1.0이 2022-08-01 | 2015-06 | 2012-04 (1.0.0은 2014-02) |
| 라이선스 | MIT | Apache 2.0 | MIT |
| 구현 언어 | C99 | C99 | C |
| 컴파일러 | 한 번 훑기, AST 없음 | 한 번 훑기, AST 없음 | 파서(4.0부터 Prism 기반) → 코드 생성 |
| VM | 레지스터 방식 | 압축 바이트코드(CBC) 해석기 | 레지스터 방식 |
| GC | 표시 후 쓸기 | 모든 객체를 사슬로 이어 두고 훑는 방식 + 객체마다 참조 수 | 나눠서 하는 삼색 표시 후 쓸기 + 세대 모드 |
| 메모리 | 코어 코드 40KiB 미만, 힙 4KiB 미만(Cortex-M4) | RAM 64KB 미만, 플래시 200KB 미만 | RAM 400KB 미만(mruby/c 문서의 비교표) |
| 미리 컴파일 | `.bec` 바이트코드, `solidify`로 C 소스에 굳히기 | 스냅숏(ROM에서 바로 실행) | `.mrb` 바이트코드, `mrbc -B`로 C 배열 |
| 숫자 | `int`와 `real`이 따로 | `number`(double) 하나 + `BigInt` | `Integer`와 `Float`이 따로 |
| 최신 | 릴리스 태그는 v1.1.0(2022-08-01)이 마지막 | v3.0.0(2024-12-18). 그 뒤 커밋 2개 | 4.0.0(2026-04-20). 해마다 새 판 |
| 대표 사용처 | Tasmota(ESP32 스마트홈 펌웨어) | IoT.js, Fitbit OS | PicoRuby, mruby/c, 웹 서버 H2O·nginx 확장(널리 알려진 것) |
| GitHub 별 | 1.1k | 7.4k | 5.6k |

한 줄로 줄이면:

- **Berry**: "Lua가 작은 MCU에는 크다"에서 출발해 Lua 구조로 다시 만든 독자 언어다. Sofia와 출발점이 가장 비슷하다.
- **JerryScript**: 거대한 JavaScript 표준을 64KB RAM에 넣으려고 메모리 기법을 짜낸 엔진이다. 지금은 거의 멈췄다.
- **mruby**: Ruby를 작게 만든 것인데, 그래도 원칩 MCU에는 커서 더 작은 형제(mruby/c, PicoRuby)가 따로 생겼다.

---

## 1. Berry

### 1.1 내력

- 만든 사람은 Guan Wenliang이다. 매뉴얼 머리말(2019년 4월)에 동기가 적혀 있다.
  - STM32F4 마이크로컨트롤러에 Lua를 올려 보고, ESP8266에서 Lua 기반 펌웨어 NodeMCU를 써 봤다.
  - 그 결과 "메모리가 적은 32비트 MCU에는 Lua 인터프리터도 충분히 작지 않다"고 보고, Lua 코드를 읽은 뒤 Berry를 만들었다.
  - README: "Berry 인터프리터는 Lua의 설계를 일부 참고했다." 문법은 다른 언어에서도 빌렸다.
- 지금은 ESP32용 스마트홈 펌웨어 **Tasmota**의 스크립트 언어로 가장 많이 쓰인다. 마지막 릴리스 v1.1.0(2022-08-01)도 Tasmota 개발자(s-hadinger)가 냈다.
- 저자가 머리말에서 꼽은 약점은 넷이다.
  - 표준 라이브러리가 작다.
  - 정수와 실수 처리 같은 설계가 아직 정해지지 않았다.
  - 성능은 주류 언어에 못 미친다.
  - 사용자가 적다.

### 1.2 구현

| 항목 | 내용 |
|---|---|
| 컴파일러 | **한 번 훑는 컴파일러**. AST를 만들지 않고 바로 바이트코드를 낸다. 메모리를 아끼려는 선택이다 |
| VM | **레지스터 방식**(Lua 5와 같은 구조) |
| GC | 표시 후 쓸기(mark-sweep) |
| 크기 | 인터프리터 코어 코드가 **40KiB 미만**, **힙 4KiB 미만**으로 돈다(ARM Cortex-M4, Thumb, ARMCC 기준) |
| 시작 메모리 | 상수 객체 대부분을 **읽기 전용 영역**(플래시)에 둬서 시작할 때 RAM을 거의 쓰지 않는다. Tasmota에서는 시작 RAM이 약 10KB이고, ESP32에 PSRAM이 있으면 쓴다 |

### 1.3 값

- `nil`, `bool`, `int`, `real`, `string`, `list`, `map`, `range`, `class`, `instance`, `module`, 함수(클로저, 네이티브 함수).
- **`int`와 `real`이 따로다.** 섞어 계산하면 `real`이 된다. `int`의 크기는 빌드 설정을 따른다. 기본은 C의 `long long`이고 32비트로 줄일 수 있다.
- `int`, `real`, `bool`, `string`은 객체가 아니고, `list`, `map`, `range`는 클래스 객체다(메서드가 있다).
- 리스트 `[1, 2, 3]`, 맵 `{'a': 1, 2: 3}`. 맵 키는 문자열만이 아니다.
- 범위 `0..5`는 **양 끝을 포함**한다.

### 1.4 문법

```berry
def fib(x)                     # 함수. if 뒤에 then이 없다
    if x <= 1
        return x
    end
    return fib(x - 1) + fib(x - 2)
end

for i: 0 .. 4                  # 0, 1, 2, 3, 4 (끝 포함)
    print(i)
end

var l = [10, 20, 30]           # 지역 변수는 var. l[0]이 10 (0부터)
for e: l print(e) end          # 리스트 원소 돌기
var m = {'a': 1, 'b': 2}
for k: m.keys() print(k, m[k]) end

var sq = / x -> x * x          # 람다
var add = def (a, b) return a + b end   # 이름 없는 함수
```

- 인덱스는 **0부터**다. `-1`은 마지막 원소이고, `l[1..-1]`처럼 범위로 자를 수 있다.
- 범위 밖 처리는 함수마다 다르다.
  - `l.item(i)`와 `find`는 범위 밖이면 `nil`을 돌려준다.
  - 바이트열 `b[5]` 같은 첨자 접근은 `index_error`를 낸다.
- 문자열을 잇는 방법이 넷이다.
  - `+`: 문자열끼리 잇는다.
  - `..`: 아무 값이나 문자열로 바꿔 잇는다.
  - f-문자열 `f"Hello {name}"`
  - `format('%d', n)`
- 가변 인자는 `def f(a, *rest)`이고, `rest`는 리스트다.

### 1.5 클래스

```berry
class Animal
    var name                    # 필드 선언. 선언에서 초깃값을 줄 수 없다
    def init(name)              # 생성자
        self.name = name
    end
    def speak() print(self.name, '...') end
end

class Dog: Animal               # 상속은 하나만
    def init(name)
        super(self).init(name)  # 부모 생성자
    end
    def speak() print(self.name, 'woof') end
end

Dog('bob').speak()              # 클래스를 부르면 객체가 생긴다
```

- 단일 상속만 있다. 접근 제한(private)이 없고, 클래스는 선언한 뒤 바꿀 수 없다.
- `static var`, `static def`가 있다. static 메서드는 `self` 대신 `_class`를 받는다.
- **연산자 오버로드**: `def +(other)`, 단항 `-`는 `def -*()`. 첨자 `obj[i]`는 `item`/`setitem` 메서드로 처리한다. 소멸자는 `deinit`이다.

### 1.6 예외

```berry
try
    raise 'my_error', 'something went wrong'   # 오류 값(무엇이든) + 메시지
except 'my_error' as e, m                     # 값은 e, 메시지는 m
    print(e, m)
except ..                                     # 나머지 전부
    print('other')
end
```

표준 오류 이름은 문자열이다: `index_error`, `key_error`, `type_error`, `io_error`, `runtime_error` 등.

### 1.7 C와 붙이기

C API는 Lua처럼 **가상 스택**을 쓴다. 인자가 스택에 놓이고(1부터, 음수는 꼭대기부터), 돌려줄 값을 스택에 올린다. 아래는 매뉴얼 9장의 예를 줄인 것이다.

```c
static int l_add(bvm *vm)
{
    if (be_top(vm) == 2 && be_isnumber(vm, 1) && be_isnumber(vm, 2)) {
        breal x = be_toreal(vm, 1), y = be_toreal(vm, 2);
        be_pushreal(vm, x + y);
        be_return(vm);           /* 스택 꼭대기 값을 돌려준다 */
    }
    be_return_nil(vm);
}

be_regfunc(vm, "myadd", l_add);  /* 스크립트를 읽기 전에 등록 */
```

Berry만의 특징은 **플래시에 굳혀 넣는 도구 둘**이다.

| 도구 | 하는 일 |
|---|---|
| `coc` (상수 객체 컴파일러) | C 소스 주석의 `@const_object_info_begin … @const_object_info_end` 블록을 읽는다. 내장 모듈·클래스의 이름 표를 C 상수로 만들어 플래시에 둔다. 그래서 내장 모듈이 RAM을 거의 쓰지 않는다 |
| `solidify` | 실행 중에 만든 Berry 함수·클래스·모듈을 C 소스로 덤프한다(`solidify.dump(f)`). 그 C 소스를 펌웨어에 넣으면 바이트코드와 상수가 플래시에서 바로 돈다. 매뉴얼은 메모리를 "극적으로" 줄인다고 한다 |

`solidify`의 제약은 다음과 같다.

- 굳힌 것은 읽기 전용이다.
- 업밸류가 있는 클로저는 굳힐 수 없다.
- 문자열 상수는 255바이트까지다.
- `int`·`real` 크기에 묶여 대상마다 다시 굳혀야 한다.

이 모듈 자체가 약 10kB라 기본으로 꺼져 있다.

### 1.8 Tasmota에서

- ESP32용 빌드(Tasmota32)에 모두 들어 있다. ESP8266은 안 된다.
- 사용자가 쓰는 것은 대략 이런 일이다.
  - 규칙: `tasmota.add_rule("Dimmer>50", f)`
  - 타이머: `tasmota.set_timer(5000, f)`. 해상도는 약 50ms다.
  - cron: `tasmota.add_cron("*/15 * * * * *", f, "id")`
  - 드라이버: `every_second()`, `every_100ms()` 같은 메서드를 가진 객체를 `tasmota.add_driver(d)`로 등록한다.
  - 빠른 반복: `tasmota.add_fast_loop(f)`가 5ms마다 부른다.
  - 조명·릴레이 제어, LVGL로 화면 UI 만들기.
- 인터프리터가 도는 동안 펌웨어가 멈추므로 "50ms 넘게 막지 말라"는 지침이 있다. 게임의 "프레임마다 부르는 콜백"과 같은 구조다.
- `.be` 소스를 기기에서 `.bec` 바이트코드로 컴파일해 둘 수 있다.

---

## 2. JerryScript

### 2.1 내력

- Samsung OSG와 헝가리 세게드 대학이 만들었고, 2015년 6월 GitHub에 공개했다.
- 2016년 10월 JS Foundation이 생길 때 첫 프로젝트 가운데 하나였다. JS Foundation은 2019년 Node.js Foundation과 합쳐 OpenJS Foundation이 되었다(널리 알려진 것).
- 라이선스는 Apache 2.0이다.
- **IoT.js**(Samsung의 Node.js 비슷한 IoT 플랫폼)가 이 위에서 돈다.
- **Fitbit OS**(2017년 스마트워치 Ionic부터)의 앱도 이 엔진으로 돌았다. 앱을 JavaScript·CSS·SVG로 만든다.

### 2.2 목표와 크기

- **RAM 64KB 미만, 플래시 200KB 미만**인 기기에서 JavaScript를 돌리는 것이 목표다.
- 바이너리는 ARM Thumb-2로 **258K**다(README). 옛 자료에는 160~170K로 적혀 있다. v3.0 릴리스 노트도 "새 언어 기능을 많이 넣어 바이너리가 커졌다"고 적었다.
- 기본 힙은 512KB이고, 컴파일할 때 정적으로 잡는다(`--mem-heap`으로 바꾼다).
- 공식 지원 대상(v1.0)은 다음과 같다. 나중에 OpenWrt, Particle, Windows가 실험 대상으로 붙었다.
  - Linux(x86, ARMv7)
  - STM32F4 위의 NuttX·RIOT
  - Arduino 101·FRDM-K64F 위의 Zephyr
  - mbed OS
  - ESP8266(실험)

### 2.3 표준을 얼마나 따르나

- **ECMAScript 5.1은 완전히** 따른다.
- v3.0.0 기준으로 ES2020 Test262 통과율이 84%이고, Kangax 표의 ES2016+(ES2025) 기능은 70%다.
- 판마다 더한 기능:
  - v2.0: 화살표 함수, 클래스, 모듈, 템플릿 문자열, Promise, Map/Set, TypedArray
  - v2.4: async, BigInt, `??`
  - v3.0: 동적 import, `?.`, private 메서드 등
- 빌드 프로필로 `es.next`(기본)와 `minimal`을 고른다.

### 2.4 메모리를 아끼는 내부 기법

JerryScript의 가치는 언어보다 이 기법들에 있다.

| 기법 | 내용 |
|---|---|
| **AST 없는 파서** | 재귀 하강 파서가 소스를 바로 바이트코드로 바꾼다. 미리 한 번 훑는 스캐너가 따로 있다 |
| **압축 바이트코드(CBC)** | "CISC 같은" 명령 집합이다. 자주 쓰는 명령(약 215개)은 1바이트, 드문 명령(약 70개)은 2바이트다. 리터럴 번호도 개수에 따라 1~2바이트로 줄인다 |
| **압축 포인터** | 포인터를 **16비트**로 저장하고 8바이트 정렬을 가정해 512KB까지 가리킨다. 그래서 힙 최대가 512KB다. 32비트 포인터로 바꾸면 메모리를 약 20% 더 쓴다 |
| **값 표현** | 값 하나가 32비트다. 아래 3비트가 종류 표시(단순값, 숫자, 문자열, 객체, 심볼, 오류)다 |
| **숫자** | 기본은 64비트 double이다. 설정으로 32비트 float을 쓸 수 있다 |
| **매직 문자열** | 자주 쓰는 문자열(`length`, `prototype` 등)은 번호로 두고, 실제 글자는 읽기 전용 표에 둔다 |
| **속성** | 이름·값 한 쌍이 16바이트다. 속성이 16개를 넘으면 해시 표를 붙인다 |
| **GC** | 모든 객체를 사슬로 이어 두고, 수거할 때 쓰지 않는 객체를 찾는다. 객체마다 참조 수도 둔다(C 쪽에서 붙잡은 것 등). 참조 수만으로는 순환 참조를 못 잡으므로 사슬을 훑는다 |
| **스냅숏** | 컴파일한 바이트코드를 파일로 저장해 파싱을 건너뛴다. **ROM에서 바로 실행**할 수도 있어서 RAM에 올리는 비용도 없다 |

### 2.5 C와 붙이기

값은 **핸들**(`jerry_value_t`)로 다루고, 받은 핸들은 **반드시 `jerry_value_free`로 놓아야** 한다. 아래는 공식 API 예제의 흐름을 줄인 것이다(v3 API).

```c
#include "jerryscript.h"

static jerry_value_t
my_print (const jerry_call_info_t *call_info_p,
          const jerry_value_t args[], const jerry_length_t argc)
{
  /* args를 읽어 출력한다 */
  return jerry_undefined ();
}

int main (void)
{
  const jerry_char_t script[] = "myprint('hi');";
  jerry_init (JERRY_INIT_EMPTY);

  jerry_value_t global = jerry_current_realm ();
  jerry_value_t name = jerry_string_sz ("myprint");
  jerry_value_t func = jerry_function_external (my_print);
  jerry_value_free (jerry_object_set (global, name, func));
  jerry_value_free (func);
  jerry_value_free (name);
  jerry_value_free (global);

  jerry_value_t result = jerry_eval (script, sizeof (script) - 1, JERRY_PARSE_NO_OPTS);
  if (jerry_value_is_exception (result)) { /* 오류 처리 */ }
  jerry_value_free (result);

  jerry_cleanup ();
  return 0;
}
```

- 파싱과 실행을 나눌 수도 있다: `jerry_parse` → `jerry_run`.
- 시간 읽기, 모듈 찾기, 처리하지 않은 Promise 거부 알림 같은 플랫폼 함수는 이식하는 쪽이 **`jerry-port`** 층에 채운다.
- 핸들을 하나라도 놓지 않으면 메모리가 샌다. 위 예처럼 한 줄마다 `free`가 따라붙는 것이 이 API의 부담이다.

### 2.6 지금 상태

- 마지막 릴리스는 **v3.0.0(2024-12-18)**이다. 그 뒤 master에 커밋이 2개뿐이고, 마지막 커밋은 2025-10-08이다. 열린 이슈는 212개다.
- 보관(archived) 처리는 되지 않았지만 **사실상 멈춘 상태**로 보인다. 회사가 주도한 프로젝트는 회사의 관심이 떠나면 이렇게 된다.

---

## 3. mruby

### 3.1 내력

- Ruby를 만든 Matz가 이끈 **가벼운 Ruby**다.
- 일본 경제산업성(METI)의 지역 이노베이션 창출 R&D 사업 지원을 받았다.
- 2012년 4월 GitHub에 공개했고, 1.0.0은 2014년 2월에 냈다.
- Ruby의 ISO 표준(ISO/IEC 30170)의 **일부**를 따른다.
- 라이선스는 MIT다.
- 최근에는 해마다 새 판을 낸다.
  - 3.0: 2021-03
  - 3.1: 2022-03
  - 3.2: 2023-02
  - 3.3: 2024-02
  - 3.4: 2025-04-20
  - **4.0: 2026-04-20**
- 셋 가운데 가장 활발하다.

### 3.2 구조

```
Ruby 소스 ─▶ 파서(4.0은 Prism 기반) ─▶ 코드 생성 ─▶ 바이트코드(irep) ─▶ 레지스터 VM
                                                  └▶ mrbc: .mrb 파일 또는 C 배열
```

- VM은 **레지스터 방식**이다(예전 이름은 RiteVM).
- `mrbc`로 미리 컴파일한 `.mrb`를 쓰거나, `mrbc -Bhello_code hello.rb`로 `const uint8_t hello_code[]` C 배열을 만들어 펌웨어에 넣고 `mrb_load_irep()`로 실행한다.
- 미리 컴파일한 것만 실행하면 **컴파일러(`mruby-compiler` gem)를 빼고** 빌드해 바이너리를 줄일 수 있다. Sofia VM개발방향 8.2의 `SF_NO_COMPILER`와 같은 생각이다.

### 3.3 GC와 "GC 아레나"

- **삼색 표시 후 쓸기를 나눠서**(incremental) 한다. VM 명령 사이사이에 조금씩 표시하고, 쓰기 장벽으로 정확성을 지킨다. **세대 모드**도 고를 수 있다.
- 색은 흰색, 회색, 검은색에 **빨강**(ROM에 고정된 객체)이 더 있다.
- **GC 아레나**는 C 확장을 쓰는 사람이 알아야 하는 숨은 규칙이다.
  - C 함수 안에서 만든 객체는 "아레나"라는 스택에 쌓여 살아 있는 것으로 취급된다. C 함수가 VM으로 돌아갈 때 비워진다.
  - 그래서 C에서 긴 반복으로 객체를 많이 만들면 아레나가 넘친다(`arena overflow error`).
  - 피하려면 `mrb_gc_arena_save()` / `mrb_gc_arena_restore()`로 감싸야 한다.
  - 공식 문서가 따로 한 장을 들여 설명할 만큼 자주 틀리는 곳이다.

### 3.4 mrbgems: 기능을 넣고 빼는 단위

- 정규식, IO, Time, `catch`/`throw`, `binding` 같은 것도 gem이다. **빌드에 넣지 않으면 없다.** 최소 빌드에서 `NoMethodError`가 나면 gem이 빠진 경우가 많다.
- `build_config.rb`에서 고른다.

```ruby
MRuby::Build.new do |conf|
  conf.toolchain
  conf.gembox 'default'                 # 기본 묶음
  conf.gem core: 'mruby-array-ext'      # 하나씩 더하기
  conf.defines << 'MRB_NO_FLOAT'        # 실수 빼기
end
```

- 작은 기기용 설정:
  - `MRB_NO_FLOAT`: 실수가 없다. 실수 리터럴은 경고와 함께 정수 0이 된다.
  - `MRB_INT32`
  - 값 표현: `MRB_WORD_BOXING`(기본), `MRB_NAN_BOXING`, `MRB_NO_BOXING`
  - `MRB_NO_STDIO`
  - `MRB_CONSTRAINED_BASELINE_PROFILE`: "마이크로컨트롤러용". 메서드 캐시를 끄고 표 크기를 줄인다.
- **빌드 설정에 따라 정수 범위가 달라진다.**
  - 워드 박싱, 64비트: 약 ±2⁶²
  - 워드 박싱, 32비트: 약 ±2³⁰
  - NaN 박싱: ±2³¹
  - 같은 Ruby 코드가 빌드에 따라 다른 결과를 낼 수 있다는 뜻이다.

### 3.5 C와 붙이기

```c
#include <mruby.h>
#include <mruby/compile.h>

static mrb_value my_add(mrb_state *mrb, mrb_value self)
{
  mrb_int a, b;
  mrb_get_args(mrb, "ii", &a, &b);       /* 인자 형식 문자열: 정수 둘 */
  return mrb_int_value(mrb, a + b);
}

int main(void)
{
  mrb_state *mrb = mrb_open();
  if (!mrb) return 1;
  mrb_define_method(mrb, mrb->kernel_module, "my_add", my_add, MRB_ARGS_REQ(2));
  mrb_load_string(mrb, "puts my_add(1, 2)");
  if (mrb->exc) mrb_print_error(mrb);
  mrb_close(mrb);
  return 0;
}
```

- 값은 `mrb_value` 그대로 주고받는다. Lua식 스택도, JerryScript식 핸들 해제도 없는 대신 위의 GC 아레나 규칙이 있다.
- 공식 문서는 빌드 설정에 따라 값 배치가 바뀌므로 꼭 `mruby-config --cflags`로 컴파일하라고 경고한다.

### 3.6 CRuby와 다른 점

- `Encoding` 클래스가 없다. 문자열은 바이트열이다(`MRB_UTF8_STRING`을 켜면 UTF-8).
- `to_str`, `to_int` 같은 암시적 변환이 없다.
- 정규식, IO 등은 gem이 있어야 한다.
- Fiber가 C 함수 안에서는 전환되지 않는다.
- 4.0에서 패턴 매칭(`case … in`), ROM 메서드 표, 협력형 멀티태스킹 gem(`mruby-task`)이 들어왔다.

### 3.7 더 작은 형제들

mruby도 원칩 MCU에는 커서 따로 갈라져 나온 구현이 있다.

| | mruby/c | PicoRuby |
|---|---|---|
| 만든 곳 | 시마네현 산업기술센터, 규슈공업대 | HASUMI Hitoshi (Ruby Association 지원) |
| 무엇 | mruby VM의 **다른 구현**. 작게 만드는 것을 속도보다 앞에 둔다. 클래스 라이브러리가 적다 | "원칩 MCU용 가장 작은 Ruby" |
| RAM | **40KB 미만** (같은 표에서 mruby는 400KB 미만) | 512KB 이하(네트워크 포함), FemtoRuby는 128KB 이하 |
| 컴파일 | 기기에는 VM만 두고, 바이트코드는 PC에서 mruby의 `mrbc`로 만든다(널리 알려진 방식) | `bin/mrbc`, `bin/picoruby` |
| 대상 | 원칩 마이크로프로세서 | Raspberry Pi Pico / Pico 2 W, ESP32 포트(R2P2-ESP32) |
| 라이선스 | BSD-3 | MIT |

PicoRuby는 이름이 한 번 바뀌었다. 지금의 **PicoRuby**는 mruby VM을 쓰는 판(예전 MicroRuby)이고, 예전 PicoRuby(mruby/c VM을 쓰는 판)는 **FemtoRuby**가 되었다. 보드에서 도는 셸 R2P2, 키보드 펌웨어 PRK Firmware가 PicoRuby로 만들어졌다.

---

## 4. Sofia에 참고할 점

### 4.1 셋 다 "PC에서 컴파일, 기기에서 실행"을 따로 둔다

| | 미리 컴파일한 형태 | 플래시·ROM에서 바로 실행 |
|---|---|---|
| Berry | `.bec` | `coc`(내장 표), `solidify`(스크립트를 C 소스로) |
| JerryScript | 스냅숏 | 스냅숏을 ROM에서 바로 실행 |
| mruby | `.mrb`, `mrbc -B`(C 배열) | ROM 객체(빨강), 4.0의 ROM 메서드 표 |
| Sofia (VM개발방향) | `.sfc` (8.2), `SF_NO_COMPILER` | **아직 정하지 않았다** |

VM개발방향 9.3은 Arduino에서 "PC에서 컴파일하고 바이트코드만 올린다"고 정했다. 셋 모두 여기서 한 걸음 더 나간다. **바이트코드와 상수를 RAM에 복사하지 않고 플래시에서 바로 읽는다.**

ESP32-S3·RP2040의 RAM은 수백 KB이고 플래시는 MB 단위다. 그래서 이 차이가 크다. 12장 미정에 "바이트코드를 플래시에서 바로 실행할지"를 넣을 만하다. 그렇게 하려면 `.sfc`의 상수 표·문자열을 읽기 전용으로 쓸 수 있는 배치로 정해야 한다.

### 4.2 AST를 만들지 않는 쪽과 만드는 쪽

- Berry와 JerryScript는 메모리를 아끼려고 AST 없이 바로 바이트코드를 낸다(Lua와 같다).
- Sofia는 VM개발방향 4장에서 **AST를 거친다**고 정했다. 끌어올림, "아래에 선언된 `let`", 쓰지 않는 이름 경고처럼 블록 전체를 봐야 하는 검사가 많기 때문이다.
- 이 선택은 "컴파일은 PC에서"와 짝이 맞는다. mruby/c처럼 기기에는 VM만 두면 AST의 메모리 부담이 기기에 오지 않는다. 기기에서 직접 컴파일하는 기능(Berry의 `.be` → `.bec`)은 Sofia에서는 기대하지 않는 편이 맞다.

### 4.3 숫자: 빌드마다 결과가 달라지는 문제

- mruby는 `MRB_INT32`, `MRB_NO_FLOAT`, 박싱 방식에 따라 **정수 범위가 ±2³⁰에서 ±2⁶²까지** 달라진다.
- Berry도 `int` 크기가 빌드 설정을 따른다. 그래서 `solidify`한 코드는 대상마다 다시 굳혀야 한다.
- JerryScript도 설정으로 숫자를 32비트 float으로 바꿀 수 있다.
- 셋 모두 "작은 기기용 빌드는 같은 코드라도 결과가 다를 수 있다"를 받아들였다.
- Sofia VM개발방향 12장의 (b) "32비트 실수 빌드는 표준 Sofia가 아니다"는 이 문제를 이름 붙여 드러낸 것이다. (a) "결과는 64비트 실수와 같게, 속으로만 정수로 저장"은 JavaScript 엔진들이 흔히 쓰는 방식이다(V8의 Smi가 널리 알려진 예다). 언어에는 숫자가 double 하나뿐인데, 작은 정수는 속으로 정수로 두고 넘칠 때만 실수로 바꾼다. 빌드와 상관없이 결과가 같다는 장점이 있고, 연산마다 넘침 검사가 든다.

### 4.4 C API: 셋이 셋 다 다르다

| | 값을 주고받는 방법 | C 쪽 사용자가 틀리기 쉬운 곳 |
|---|---|---|
| Berry | Lua식 가상 스택(`be_push…`, `be_to…`) | 스택 위치 계산 |
| JerryScript | 핸들 + **매번 `free`** | 하나라도 빠뜨리면 메모리가 샌다 |
| mruby | `mrb_value`를 그대로 + **GC 아레나** | C 반복 안에서 객체를 많이 만들면 아레나가 넘친다 |
| Sofia (초안) | 3장: 등록 함수, `sf_ref`/`sf_unref` 핸들 | 아직 값 주고받기 방식은 정하지 않았다 |

Sofia의 C API는 호스트 개발자(게임·Arduino 작성자)가 쓴다. **"모르면 틀리는 숨은 규칙"이 가장 적은 쪽**을 고르는 것이 원칙 1에 맞는다. 셋 중에서는 Berry의 스택 방식(Lua와 같다)이 규칙이 가장 적다. 값이 스택에 있는 동안 GC가 지우지 않으므로 해제도 아레나도 신경 쓸 일이 없다. 오래 잡아 둘 값만 `sf_ref`로 고정하는 지금 초안과도 맞는다.

### 4.5 언어 범위와 프로젝트 지속성

- JerryScript와 mruby는 **기존 언어의 표준을 따라야** 한다. 그래서 기능이 계속 늘고(JerryScript v3.0은 "바이너리가 커졌다"고 적었다), 작은 판이 따로 갈라진다(mruby/c, PicoRuby).
- Berry와 Sofia는 독자 언어라 범위를 스스로 정한다. 그 대신 Berry 저자가 꼽은 약점처럼 **라이브러리와 사용자가 적다.**
- 지속성은 이렇게 갈렸다.
  - Berry: Tasmota라는 실제 쓰임처가 붙은 뒤로 유지되고 있다.
  - JerryScript: Samsung이 주도한 프로젝트라 회사의 관심이 줄자 멈췄다.
  - mruby: 창시자와 공동체가 해마다 새 판을 낸다.
- Sofia에 비추면 **"분명한 쓰임처 하나"**(VM개발방향의 SDL3 게임, Arduino)를 먼저 끝까지 만드는 것이 언어를 살아 있게 하는 길이다.

### 4.6 Berry와 Sofia의 언어 비교

Berry는 Sofia처럼 "Lua 구조를 빌리고 모양은 다른 곳에서" 만든 언어라 바로 비교된다.

| 항목 | Berry | Sofia | 메모 |
|---|---|---|---|
| 인덱스 | 0부터, 음수 인덱스 있음 | 0부터, 음수는 오류 | |
| 범위 반복 | `for i: 0 .. 4` (끝 포함) | `for i = 0, 4` (끝 포함) | 둘 다 끝 포함 |
| 리스트·맵 | `[]`, `{}` | `{}`, `{=}` | 둘 다 둘을 나눴다 |
| 범위 밖 읽기 | `item()`은 `nil`, 첨자는 오류(함수마다 다름) | 언제나 오류 | Sofia는 규칙이 하나다 |
| 문자열 잇기 | `+`, `..`, f-문자열, `format` (넷) | 보간 하나 | 설계철학 1 "같은 일에 한 방법"의 차이가 그대로 보인다 |
| 숫자 | `int`, `real` 따로 | `num` 하나 | |
| 함수 값 | `def`, 이름 없는 `def`, 람다 `/ x -> …` | `func` 하나 | Sofia는 짧은 람다를 빌리지 않았다(명세 부록 B) |
| 클래스 | 단일 상속, `var` 필드(초깃값 없음), 연산자 오버로드 | 단일 상속, `let` 필드(초깃값 있음) | |
| 오류 | `raise 값, 메시지` / `try … except` | `error(문자열)` / `pcall` | Sofia는 Lua 방식을 유지했다 |

Berry는 편의 기능을 많이 받아들인 쪽이고, Sofia는 원칙 1·3으로 걸러 한 방법만 남긴 쪽이다. 같은 출발점에서 철학이 어떻게 결과를 바꾸는지 보여 주는 좋은 대조다.

---

## 출처

Berry
- https://github.com/berry-lang/berry (README, 릴리스 v1.1.0, PR #280: 2022-08-01 병합)
- https://berry.readthedocs.io/en/latest/ (매뉴얼 1장, 머리말) / https://github.com/berry-lang/berry_doc (매뉴얼 원본: 2·3·4·5·6·7·8·9장, FFI 예)
- https://tasmota.github.io/docs/Berry/

JerryScript
- https://github.com/jerryscript-project/jerryscript (README, 릴리스, 커밋 기록)
- https://jerryscript.net/internals/ , https://jerryscript.net/getting-started/ , https://jerryscript.net/api-example/
- https://en.wikipedia.org/wiki/JerryScript
- https://thenewstack.io/fitbit-%E2%9D%A4%EF%B8%8Fs-jerryscript-javascript-breaks-internet-things/ (Fitbit Ionic)

mruby
- https://github.com/mruby/mruby (README, doc/guides/mrbgems.md, gc-arena-howto.md, mrbconf.md, getting-started.md, doc/internal/architecture.md, doc/limitations.md)
- https://mruby.org/about/ (릴리스 목록), https://mruby.org/releases/2026/04/20/mruby-4.0.0-released.html
- https://en.wikipedia.org/wiki/Mruby (2012-04 공개)
- https://github.com/mrubyc/mrubyc , https://github.com/picoruby/picoruby
