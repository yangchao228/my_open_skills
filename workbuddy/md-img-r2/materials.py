"""Make a separate review kit with sanitized examples and verified listing copy."""
from hashlib import sha256
import struct
from tempfile import TemporaryDirectory

from build import BASE, DIST, archive, build, check, checked_meta
from fixture import fixture
from verify_trial import trial


def example_zip():
    with TemporaryDirectory() as folder:
        root = fixture(folder)
        parts = {}
        for name in ('check.md', 'tour.md', 'links.json', 'notes.txt',
                     '照片/江 面.png', '照片/boat.png', 'paths.json'):
            data = (root / name).read_bytes()
            if name.endswith('.md'):
                data = data.split(b'\n<!--')[0].replace(b'?demo=opaque-sample', b'')
            parts[name] = data
        return archive(parts)


def kit():
    if not __debug__:
        raise RuntimeError('Run the trial with Python assertions enabled')
    package = build()
    files = {package.name: package.read_bytes()}
    for name in ('icon.png', 'demo-01.png', 'demo-02.png', 'demo-03.png'):
        data = (BASE / 'assets' / name).read_bytes()
        dims = (512, 512) if name == 'icon.png' else (1600, 900)
        check(data.startswith(b'\x89PNG\r\n\x1a\n') and struct.unpack('>II', data[16:24]) == dims, name)
        if name == 'icon.png':
            check(len(data) < 500_000, name)
        files[name] = data
    files['上架说明.md'] = (BASE / '上架说明.md').read_bytes()
    files['示例.md'] = (BASE / 'samples.md').read_bytes()
    files['验收记录.md'] = (BASE / 'verification.md').read_bytes()
    files['离线试用.zip'] = example_zip()
    meta = checked_meta()
    listing = files['上架说明.md'].decode()
    for value in (package.name, meta['description'], meta['description_zh'], meta['description_en'],
                  *meta['examples_zh'], *meta['examples_en']):
        check(value in listing, 'Listing does not match the release')
    check(sha256(files[package.name]).hexdigest() in files['验收记录.md'].decode(),
          'Verify the current package and record its hash before preparing materials')
    files['SHA256SUMS'] = ''.join(f'{sha256(v).hexdigest()}  {k}\n' for k, v in files.items()).encode()
    for name, data in files.items():
        if name != package.name:
            (DIST / name).write_bytes(data)
    target = DIST / package.name.replace('-' + meta['version'], '-materials-' + meta['version'])
    target.write_bytes(archive(files))
    check(trial(target, 'links.json') == trial(target, 'paths.json'), 'Different trial outputs')
    print('Review kit:', target.name)


if __name__ == '__main__':
    kit()
