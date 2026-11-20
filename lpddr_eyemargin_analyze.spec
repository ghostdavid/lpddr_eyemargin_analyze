from pathlib import Path

package = 'lpddr_eyemargin_analyze-v2026.11.20'

a = Analysis(['desktop.py'])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name=package,
          console=False, upx=False)
app = COLLECT(exe, a.binaries, a.datas, name=package, upx=False)

output = Path(DISTPATH) / package
if not (output / (package + '.exe')).is_file() or not (output / '_internal').is_dir():
    raise RuntimeError(f'Incomplete application directory: {output}')
print(f'Built {output}. Distribute the entire directory.')
