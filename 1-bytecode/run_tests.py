"""Run the reference interpreter's test suites with the bytecode prototype (바이트코드.md 4단계).

    python run_tests.py            # examples + appendix A, spec appendix + ch.8 + ch.10, regression, limits, .sfc
    python run_tests.py -v         # show differences

The suites are the files in ../0-AST-interpreter; only `sofia.run_file` is replaced by `sofiavm.run_file`.
"""

import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import sofiavm                     # noqa: E402  (also puts ../0-AST-interpreter on sys.path)
import sofia                       # noqa: E402

sofia.run_file = sofiavm.run_file

import run_examples                # noqa: E402
import spec_tests                  # noqa: E402
import regression_tests            # noqa: E402


def main(argv):
    if hasattr(sys.stdout, 'reconfigure'):
        sys.stdout.reconfigure(encoding='utf-8')
    v = ['-v'] if '-v' in argv else []
    print('== 바이트코드 시제품으로 실행 ==')
    rc = run_examples.main(['--appendix'] + v)
    print()
    for test in (spec_tests.test_appendix, spec_tests.test_chapter8, spec_tests.test_host):
        ok, n = test(bool(v))
        rc |= int(ok != n)
        print()
    print()
    rc |= regression_tests.main(v)
    print()
    from sofiavm.vm import OP_COUNTS
    from sofiavm.verify import KINDS
    unused = [op for op in KINDS if not OP_COUNTS[op]]
    total = sum(OP_COUNTS.values())
    print()
    import limit_tests
    rc |= limit_tests.main(v)
    print()
    import sfc_tests                     # 6단계: .sfc without sources, header/host, verifier rules, damaged files
    for test in (sfc_tests.test_no_source, sfc_tests.test_header, sfc_tests.test_rules, sfc_tests.test_misc):
        ok, n = test(bool(v))
        rc |= int(ok != n)
    ok, n = sfc_tests.test_fuzz(bool(v), 500)
    rc |= int(ok != n)
    from sofiavm.verify import STATS
    ni, nr, ns = STATS['largest']
    print(f"검증기: 함수 {STATS['functions']:,}개, 명령 {STATS['instructions']:,}개에 상태 {STATS['stored states']:,}개를 저장했다"
          f" (블록 첫 명령에만). 가장 큰 함수: 명령 {ni:,}개 x 레지스터 {nr}개에 상태 {ns:,}개"
          f" (명령마다 저장하면 {ni:,}개). 저장한 칸이 가장 많은 함수: 상태 {STATS['most kept'][0]:,}개 x 레지스터 {STATS['most kept'][1]}개")
    print(f'명령 실행: {total:,}번, {len(KINDS)}개 중 {len(KINDS) - len(unused)}개를 썼다' + (f'. 안 쓴 명령: {", ".join(unused)}' if unused else ''))
    return rc


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
