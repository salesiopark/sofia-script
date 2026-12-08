# 폴더 구조 예제: 작은 전투 시뮬레이션

여러 폴더와 외부 라이브러리로 나눈 프로그램이다. 명세 7.3(세 가지 import), 7.3.1(외부 라이브러리 `lib/`), 7.3.2(자원 경로와 `here`)를 한곳에서 보여 준다. 콘솔에서 돌아가도록 그림·소리 파일은 열지 않고 경로만 출력한다.

## 폴더

```
폴더구조/                    ← 프로젝트 폴더 (main.sf가 있다)
  main.sf                    시작 파일
  game/
    battle.sf                import .rules, import .units.hero (Hero), import data.stats, import lib.tween
    rules.sf                 import data.stats (CRIT_EVERY)
    units/
      unit.sf                부모 클래스 Unit
      hero.sf                import .unit (Unit)              ← 같은 폴더
      slime.sf               import game.units.unit (Unit)    ← 같은 파일을 프로젝트 기준으로
  data/
    stats.sf                 숫자 설정(const)
  ui/
    report.sf                import .text.pad (left, right)
    text/pad.sf
  lib/                       ← 외부 라이브러리 (폴더째 복사해 설치)
    tween/
      main.sf                파일 하나짜리 라이브러리. func main()은 데모
    fx/
      main.sf                진입 파일: import util, import .shaders.glow, here('icons/spark.png')
      util.sf
      core/color.sf          공개 하위 모듈 (앱이 import lib.fx.core.color로 직접 가져온다)
      shaders/
        glow.sf              import .common, import util, import core.color (RED), here('glow.png')
        common.sf
  build/                     ← VS Code의 C 실행기 모드가 만든 .sfc (지워도 다시 만든다)
```

## 보여 주는 것

| 모양 | 이 예제의 자리 | 찾는 곳 |
|---|---|---|
| `import a.b` (기준 폴더) | `main.sf`의 `import game.battle`, `game/rules.sf`의 `import data.stats` | 프로젝트 폴더 |
| `import .a.b` (이 파일의 폴더) | `game/battle.sf`의 `import .units.hero`, `ui/report.sf`의 `import .text.pad` | 그 파일이 있는 폴더 |
| 같은 파일, 두 철자 | `hero.sf`의 `import .unit`과 `slime.sf`의 `import game.units.unit` | 같은 `game/units/unit.sf`, 한 번만 실행 |
| `import lib.n` | `import lib.fx`, `import lib.tween` | `lib/fx/main.sf`, `lib/tween/main.sf` |
| 공개 하위 모듈 | `main.sf`의 `import lib.fx.core.color (RED, GOLD)` | `lib/fx/core/color.sf` |
| 라이브러리 안의 기준 폴더 | `lib/fx/shaders/glow.sf`의 `import util`, `import core.color` | `lib/fx/` (라이브러리 폴더) |
| `here` | `main.sf`, `game/battle.sf`, `lib/fx/main.sf`, `lib/fx/shaders/glow.sf` | 그 파일의 폴더 기준 경로를 프로젝트 기준으로 |

## 실행

VS Code에서 `main.sf`를 열고 F5. 명령줄에서는 다음 셋이 같은 출력을 낸다.

```
python ../../0-AST-interpreter/run.py main.sf
python ../../1-bytecode/run.py main.sf
python ../../1-bytecode/run.py --save build/main.sfc main.sf
../../2-c/build/sofia.exe build/main.sfc
```

```
== 전투 시작 ==
1회 용사   준  5 받은  4  체력  26 /  20  속도 0.26
2회 용사   준 10 받은  8  체력  18 /  10  속도 0.74
3회 용사   준  5 받은  4  체력  14 /   5  속도 1.00
== 효과 ==
<#fc3>hit!</#fc3>
<#e33>~hero~ lib/fx/shaders/glow.png</#e33>
색: #e33, #fc3
체력 막대: [######..]
== 자원 경로 ==
assets/hero.png
lib/fx/icons/spark.png
game/battle.ogg
== 끝 ==
```

## 하나씩 실행해 보기

- `game/battle.sf`를 열고 F5: 그 파일의 `func main()`만 돈다(명세 7.6.1). 프로젝트 폴더는 그대로 `폴더구조/`다.
- `lib/fx/main.sf`를 열고 F5: `lib/fx/`가 프로젝트 폴더가 되어 라이브러리 혼자 돈다. import는 설치했을 때와 똑같이 풀리고, `here`는 `icons/spark.png`, `shaders/glow.png`처럼 라이브러리 기준 경로를 낸다. `.sfc`는 라이브러리 폴더가 아니라 바깥의 `build/lib.fx.main.sfc`에 생긴다.
- `lib/tween/main.sf`를 열고 F5: `ease`·`bar` 데모가 돈다.

## 직접 고쳐 보기 (컴파일 오류)

| 바꾸기 | 메시지 |
|---|---|
| `main.sf` 맨 위에 `import .lib.fx.util`을 넣기 | `'lib' cannot follow '.' in an import; write import lib.fx.util` |
| `hero.sf`의 `import .unit`을 `import .Unit`으로 | `module path 'game/units/Unit.sf' differs in case from 'game/units/unit.sf'; use import .unit` |
| `lib/fx/main.sf`의 import 줄들 사이에 `import lib.fx.util`을 넣기 | `library 'fx' cannot import itself through lib; write import util` |
| `lib/fx/shaders/glow.sf`의 `here('glow.png')`를 `here('../glow.png')`로 | `invalid path '../glow.png' in here; '.' and '..' cannot be used` |
| `main.sf`에 `import game.battle (*)` | `'*' is not used in import; write import game.battle, or list the names: import game.battle (name1, name2)` |
