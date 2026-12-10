"""Make the Windows release of sofia-script: one zip that runs Sofia without installing anything.

    python tools/make_release.py --python-embed python-3.13.x-embed-amd64.zip [--out DIR]

The zip has the layout of this repository, so the IDE (sofia-ide) can use the unpacked folder as its runtime:
it looks for 0-AST-interpreter/run.py, 1-bytecode/run.py, 2-c/build/sofia.exe and python/python.exe there, and its AI pane
reads the three manuals (언어명세.md, 표준함수.md, 표준함수모듈.md) from there.

    sofia-script-<ver>-win-x64/
      sofia.cmd, sofia.py      the command: sofia main.sf
      python/                  the embeddable Python from python.org (its own LICENSE.txt inside)
      0-AST-interpreter/       run.py, sofia/
      1-bytecode/              run.py, sofiavm/
      2-c/build/sofia.exe      the C VM (build it first: python 2-c/build.py)
      예제/sofia-ex/            small programs to try
      예제/폴더구조/             a project with modules and libraries in folders
      언어명세.md, 표준함수.md, 표준함수모듈.md   the manuals
      LICENSE, README.txt

Only files git tracks are copied (no tests, no __pycache__). sofia.exe must be newer than the C sources. SHA256SUMS.txt is
written beside the zip.
"""

import argparse
import hashlib
import os
import re
import subprocess
import sys
import zipfile

CORE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TRACKED_DIRS = ['0-AST-interpreter/sofia', '1-bytecode/sofiavm', '예제/sofia-ex', '예제/폴더구조']
TRACKED_FILES = ['0-AST-interpreter/run.py', '1-bytecode/run.py', 'sofia.py', 'LICENSE', '언어명세.md', '표준함수.md', '표준함수모듈.md']

SOFIA_CMD = '@echo off\r\n"%~dp0python\\python.exe" "%~dp0sofia.py" %*\r\n'

README = '''SofiaScript {ver} (Windows x64)
================================

설치할 것이 없다. 압축을 푼 폴더에서 바로 실행한다.

  sofia main.sf                  컴파일해서 C VM으로 실행 (프로젝트의 build/ 폴더에 .sfc를 만든다)
  sofia --ast main.sf            기준 실행기(AST 인터프리터)로 실행
  sofia --bytecode main.sf       Python 바이트코드 VM으로 실행
  sofia --save prog.sfc main.sf  컴파일만
  sofia prog.sfc                 컴파일한 파일을 C VM으로 실행
  sofia --version

해 보기:  sofia 예제\\sofia-ex\\01-hello-vars\\main.sf

어느 폴더에서나 sofia로 부르려면 이 폴더를 PATH에 더한다.
처음 실행할 때 Windows가 "PC 보호" 경고를 띄우면 "추가 정보 > 실행"을 누른다 (서명하지 않은 프로그램이다).

들어 있는 것
  sofia.cmd, sofia.py      실행 명령
  python\\                  python.org의 embeddable Python {pyver} (PSF 라이선스: python\\LICENSE.txt)
  0-AST-interpreter\\       기준 실행기
  1-bytecode\\              컴파일러와 Python 바이트코드 VM
  2-c\\build\\sofia.exe       C VM
  예제\\sofia-ex\\            예제 프로그램
  예제\\폴더구조\\             모듈과 라이브러리를 폴더로 나눈 프로젝트
  언어명세.md 등            설명서 (다른 문서로 가는 링크는 아래 저장소에서 본다)

문서: https://github.com/salesiopark/sofia-script  (위키: 기본 문법, 예제)
라이선스: MIT (LICENSE)
'''


def tracked(paths):
    out = subprocess.run(['git', '-C', CORE, '-c', 'core.quotepath=false', 'ls-files', '-z', '--', *paths],
                         capture_output=True, check=True).stdout.decode('utf-8')
    return sorted(f for f in out.split('\0') if f)


def version():
    with open(os.path.join(CORE, 'sofia.py'), encoding='utf-8') as f:
        return re.search(r"^VERSION = '([^']+)'", f.read(), re.M).group(1)


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--python-embed', required=True, help='python-3.x.y-embed-amd64.zip from python.org')
    ap.add_argument('--out', default=os.path.join(CORE, 'dist'))
    args = ap.parse_args()

    ver = version()
    exe = os.path.join(CORE, '2-c', 'build', 'sofia.exe')
    if not os.path.isfile(exe):
        sys.exit('2-c/build/sofia.exe is missing: run python 2-c/build.py first')
    sources = tracked(['2-c/src', '2-c/include'])
    newest = max(os.path.getmtime(os.path.join(CORE, s)) for s in sources)
    if os.path.getmtime(exe) < newest:
        sys.exit('2-c/build/sofia.exe is older than the C sources: run python 2-c/build.py first')
    m = re.search(r'python-(\d+\.\d+\.\d+)-embed-amd64\.zip$', os.path.basename(args.python_embed))
    if not m:
        sys.exit('--python-embed: expected python-X.Y.Z-embed-amd64.zip')
    pyver = m.group(1)

    top = f'sofia-script-{ver}-win-x64'
    os.makedirs(args.out, exist_ok=True)
    zpath = os.path.join(args.out, top + '.zip')
    files = tracked(TRACKED_DIRS) + TRACKED_FILES
    part = zpath + '.part'                    # a failed run leaves no zip that looks finished
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for rel in files:
            z.write(os.path.join(CORE, rel), f'{top}/{rel}')
        z.write(exe, f'{top}/2-c/build/sofia.exe')
        z.writestr(f'{top}/sofia.cmd', SOFIA_CMD)
        z.writestr(f'{top}/README.txt', README.format(ver=ver, pyver=pyver).replace('\n', '\r\n'))
        with zipfile.ZipFile(args.python_embed) as py:
            for info in py.infolist():
                if not info.is_dir():
                    z.writestr(f'{top}/python/{info.filename}', py.read(info), zipfile.ZIP_DEFLATED)
        names = z.namelist()
    bad = [n for n in names if '__pycache__' in n or n.endswith('.pyc') or '/test' in n.lower()]
    if bad:
        os.remove(part)
        sys.exit('unexpected files in the zip: ' + ', '.join(bad))
    os.replace(part, zpath)

    with open(zpath, 'rb') as f:
        digest = hashlib.sha256(f.read()).hexdigest()
    with open(os.path.join(args.out, 'SHA256SUMS.txt'), 'w', encoding='ascii', newline='\n') as f:
        f.write(f'{digest}  {top}.zip\n')
    print(f'{zpath}\n  {len(names)} files, {os.path.getsize(zpath) / 1e6:.1f} MB, sha256 {digest}')


if __name__ == '__main__':
    main()
