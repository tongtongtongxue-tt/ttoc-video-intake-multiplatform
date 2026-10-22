"""Build a source-only, allowlisted colleague package; never publish automatically."""
import hashlib
import json
from pathlib import Path
import sys
import zipfile

ROOT = Path(__file__).resolve().parent
SKILL = ROOT / 'skills/lark-ttoc-video-intake'
sys.path.insert(0, str(SKILL / 'scripts'))
import install_or_update as installer


def main():
    version = installer.validate_skill(SKILL)['version']
    files = [ROOT / name for name in ('README.md','SECURITY.md','plugin.json','install.ps1','setup.ps1','Setup.cmd','build_release.py')]
    files += sorted((ROOT/'platforms').glob('*.md'))
    files += sorted((ROOT/'tests').glob('*.py'))
    files += list(installer.release_files(SKILL))
    allowed_suffixes = {'.md','.py','.ps1','.cmd','.yaml','.json'}
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError('Unsafe or missing package file: ' + str(path))
        if path.name != 'VERSION' and path.suffix.lower() not in allowed_suffixes:
            raise ValueError('Unexpected package file: ' + str(path))
        if path.name in ('config.json','customer-map.json') or any(part in ('logs','auth','tools') for part in path.relative_to(ROOT).parts):
            raise ValueError('Private runtime data cannot be packaged')
    output = ROOT/'dist'
    output.mkdir(exist_ok=True)
    archive = output/f'ttoc-video-intake-v{version}-windows-x64.zip'
    # Exclusive creation prevents silently replacing an already distributed version.
    with zipfile.ZipFile(archive,'x',compression=zipfile.ZIP_DEFLATED) as package:
        for path in files:
            package.write(path, arcname='ttoc-video-intake/' + path.relative_to(ROOT).as_posix())
    print(json.dumps({'archive':str(archive),'version':version,'files':len(files),
                      'bytes':archive.stat().st_size,'sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),
                      'published':False},ensure_ascii=False,indent=2))
    folder_archive = output/f'ttoc-video-intake-v{version}-skill-folder.zip'
    skill_files = list(installer.release_files(SKILL))
    with zipfile.ZipFile(folder_archive, 'x', compression=zipfile.ZIP_DEFLATED) as package:
        for path in skill_files:
            package.write(path, arcname='lark-ttoc-video-intake/' + path.relative_to(SKILL).as_posix())
    print(json.dumps({'archive':str(folder_archive),'version':version,'files':len(skill_files),
                      'sha256':hashlib.sha256(folder_archive.read_bytes()).hexdigest(),
                      'runtime_binaries_included':False,'published':False},ensure_ascii=False,indent=2))


if __name__ == '__main__':
    main()
