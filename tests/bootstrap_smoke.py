"""Offline isolated bootstrap test using verified local runtime artifacts, no user auth."""
import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--python-runtime',required=True)
    parser.add_argument('--cli',required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[1]
    with tempfile.TemporaryDirectory(prefix='ttoc-bootstrap-') as folder:
        root = Path(folder)
        profile = root/'profile'
        local = profile/'AppData/Local'
        tools = local/'Codex/lark-ttoc-video-intake/tools'
        tools.mkdir(parents=True)
        shutil.copytree(args.python_runtime,tools/'python')
        shutil.copy2(args.cli,tools/'lark-cli.exe')
        media = root/'客户自己的成片盘'
        media.mkdir()
        env = os.environ.copy()
        env.update(USERPROFILE=str(profile),HOME=str(profile),LOCALAPPDATA=str(local),
                   APPDATA=str(profile/'AppData/Roaming'),CODEX_HOME=str(profile/'.codex'))
        # Never inherit custom CLI paths that may point at the real user's credentials.
        for key in list(env):
            if key.startswith(('LARK_', 'FEISHU_', 'LARKSUITE_')):
                del env[key]
        completed = subprocess.run(['powershell','-NoProfile','-File',str(source/'setup.ps1'),
                                    '-Platform','all'], input='',
                                   env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=120)
        if completed.returncode:
            raise AssertionError(completed.stdout + completed.stderr)
        assert not (tools.parent/'config.json').exists(), 'Install must not invent a personal root'
        assert 'authorization was NOT performed' in completed.stdout
        configured = subprocess.run([str(tools/'python/python.exe'), '-X', 'utf8',
                                     str(profile/'.agents/skills/lark-ttoc-video-intake/scripts/setup_colleague.py'),
                                     '--root',str(media),'--layout','{date}/{customer}','--json'],
                                    env=env,capture_output=True,text=True,encoding='utf8',errors='replace',timeout=60)
        assert configured.returncode == 0, configured.stdout + configured.stderr
        config = json.loads((tools.parent/'config.json').read_text(encoding='utf8'))
        assert Path(config['root']) == media
        assert config['layout'] == '{date}/{customer}'
        before = (tools.parent/'config.json').read_bytes()
        updated = subprocess.run(['powershell','-NoProfile','-File',str(source/'setup.ps1'),
                                  '-Platform','all'], input='', env=env,capture_output=True,
                                 text=True,encoding='utf8',errors='replace',timeout=120)
        assert updated.returncode == 0, updated.stdout + updated.stderr
        assert (tools.parent/'config.json').read_bytes() == before, 'Update must preserve personal config'
        for relative in ['.agents/skills','.gemini/config/skills','.gemini/antigravity-cli/skills','.claude/skills']:
            target = profile/relative/'lark-ttoc-video-intake'
            assert (target/'VERSION').read_text().strip() == (source/'skills/lark-ttoc-video-intake/VERSION').read_text().strip()
            env['PSExecutionPolicyPreference'] = 'Restricted'
            check = subprocess.run(['cmd.exe','/d','/c','run.cmd','batch_intake','--help'],cwd=target/'scripts',
                                   env=env,capture_output=True,text=True,timeout=30)
            assert check.returncode == 0, check.stderr
            assert '--summary-only' in check.stdout
        print('PASS: install without path/auth, configure later, update preserves config, four platform entries. No login or upload.')


if __name__ == '__main__':
    main()
