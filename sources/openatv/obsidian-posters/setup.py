#!/usr/bin/env python3
"""Configure Obsidian posters through the running GUI; never touch API keys."""
import json
import os
import urllib.parse
import urllib.request


def save(key, value):
    body = urllib.parse.urlencode({'key': 'config.plugins.ObsidianPosters.' + key, 'value': value}).encode()
    result = json.loads(urllib.request.urlopen('http://127.0.0.1/api/saveconfig', data=body, timeout=10).read())
    if not result.get('result'):
        raise RuntimeError('Cannot save ' + key + '; start Enigma2 and retry.')


def usable(path):
    if not os.path.isdir(path):
        return False
    st, root = os.stat(path), os.stat('/')
    # The image may boot from USB; never use internal flash or an unmounted directory.
    if st.st_dev == root.st_dev and os.major(root.st_dev) not in {8, *range(65, 72), *range(128, 136)}:
        return False
    fs = os.statvfs(path)
    if fs.f_bavail * fs.f_frsize < 100 * 1024 * 1024:
        return False
    test = os.path.join(path, '.xc-poster-write-test')
    try:
        with open(test, 'x') as f:
            f.write('ok')
        os.unlink(test)
        return True
    except OSError:
        return False


def main():
    settings = dict(line.rstrip('\n').split('=', 1) for line in open('/etc/enigma2/settings') if '=' in line)
    if not settings.get('config.skin.primary_skin', '').startswith('Obsidian-FHD/'):
        raise RuntimeError('Select the Obsidian FHD skin first.')
    drive = settings.get('config.plugins.ObsidianPosters.drive', '')
    if not drive:
        drive = next((p for p in ('/media/hdd', '/media/usb') if usable(p)), '')
        if drive:
            save('drive', drive)
    if not drive or not usable(drive):
        raise RuntimeError('Choose a writable USB/HDD in Obsidian Apps > Posters > Poster folder.')
    os.makedirs(os.path.join(drive, 'obsidian-posters'), exist_ok=True)
    save('mode', 'infobar')
    save('enabled', 'true')
    print('Poster folder: ' + drive + '/obsidian-posters')
    print('Infobar enabled. Your TMDB key is unchanged.')


if __name__ == '__main__':
    try:
        main()
    except Exception as e:
        raise SystemExit('Setup: ' + str(e))
