# SofiaScript (sofia-core)

**SofiaScript**(줄여서 **Sofia**)는 게임 엔진 같은 프로그램에 넣어 쓰는 작은 스크립트 언어다. 소스 파일 확장자는 `.sf`다.
Lua의 문장 모양(`if … then … end`, `--` 주석, 적은 예약어)을 빌렸지만 **Lua와 별개인 독립 언어**다.
처음 배우는 사람이 규칙을 한 문장으로 설명할 수 있게 하는 것이 첫째 원칙이다: 전역 변수 없음, 자동 형 변환 없음, 없는 키는 오류, 자료형 9개 고정.

```sofia
-- main.sf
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

let rooms = {'입구', '창고', '탑'}
let found = 0
for i, room in rooms do
    let chest = Chest(i)                 -- 리스트 번호는 0부터
    if chest.take() then found += 1 end
    print('{room}: 남은 열쇠 {chest.keys}')
end
print('열쇠를 찾은 방 {found}개')
```

```text
입구: 남은 열쇠 0
창고: 남은 열쇠 0
탑: 남은 열쇠 1
열쇠를 찾은 방 2개
```

이 저장소는 언어 자체(명세, 실행기 셋, 시험, 예제)다. 편집기·IDE와 게임 화면 같은 호스트는 따로 있다.

## 실행해 보기

Python 3.10 이상이면 된다(외부 패키지 없음).

```
python 0-AST-interpreter/run.py path/to/main.sf     # 기준 실행기 (AST를 바로 실행)
python 1-bytecode/run.py path/to/main.sf            # 바이트코드로 컴파일해 실행
python 1-bytecode/run.py --save prog.sfc main.sf    # .sfc 파일로 컴파일
python 2-c/build.py                                 # C VM을 gcc로 빌드하고 시험을 모두 돌린다
2-c/build/sofia prog.sfc                            # C VM으로 .sfc 실행
```

## 폴더

| 자리 | 내용 |
|---|---|
| [`0-AST-interpreter/`](0-AST-interpreter/README.md) | 기준 실행기(Python). 명세의 뜻을 정하고 예제 출력을 검증한다 |
| [`1-bytecode/`](1-bytecode/README.md) | 컴파일러와 바이트코드 시제품(Python). `.sfc` 파일을 만든다 |
| [`2-c/`](2-c/README.md) | C11 VM: 값(NaN-boxing), GC, `.sfc` 읽기·검증, 표준 라이브러리, 호스트에 넣는 C API(`include/sofia.h`) |
| [`언어명세.md`](언어명세.md) | 언어의 규칙 전부. 이 문서의 규칙만이 Sofia다 |
| [`!설계철학.md`](!설계철학.md) | 규칙을 정할 때 번호 순서로 따지는 세 원칙 |
| [`표준함수.md`](표준함수.md), [`표준함수모듈.md`](표준함수모듈.md) | 기본 함수(`print`, `toStr`, `pcall` …)와 모듈(`str`, `list`, `dict`, `math`, `os`, `json`, `bit`, `file`) |
| [`바이트코드.md`](바이트코드.md), [`VM개발방향.md`](VM개발방향.md) | 명령 집합, `.sfc` 형식, 검증기, 구현 방향과 결과 |
| [`tutorial/sofia문법.md`](tutorial/sofia문법.md) | 처음 배우는 사람을 위한 문법 튜토리얼 |
| [`예제/`](예제/) | 예제 문서(출력까지 시험한다)와 예제 프로그램 |
| `손컴파일/` | 바이트코드를 손으로 컴파일해 본 연습 |
| [`discussion/`](discussion/README.md) | 설계 결정 기록: 주제마다 질문, 답, 결론과 반영한 명세의 절. 다른 도구로 받은 검토는 `discussion/reviews/` |
| `status/` | 날짜별 상태 기록 |

## 시험

세 실행기가 같은 시험, 같은 기대값을 쓴다: 예제 출력 72개, 오류 표, 명세 부록 A 조각, 회귀 시험.

```
python 0-AST-interpreter/run_examples.py --appendix
python 0-AST-interpreter/spec_tests.py
python 1-bytecode/run_tests.py          # 기준 실행기의 시험 전부 + 한계 시험 + 깨뜨린 .sfc 파일
python 2-c/build.py                     # C VM이 Python과 같은 결과를 내는지 대조
```

## 라이선스

[MIT](LICENSE)
