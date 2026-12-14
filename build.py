"""Build the .wotmod package with CPython 2.7."""

import os
import py_compile
import shutil
import sys
import tempfile
from zipfile import ZIP_STORED, ZipFile, ZipInfo


MOD_ID = 'autogaragerewards.collector'
VERSION = '2.1.4'
MODULES = (
    ('mod_auto_garage_rewards', 'res/scripts/client/gui/mods/'),
    ('garage_rewards_history', 'res/scripts/client/'),
    ('garage_rewards_holiday', 'res/scripts/client/'),
    ('garage_rewards_i18n', 'res/scripts/client/'),
    ('garage_rewards_panel', 'res/scripts/client/'),
    ('garage_rewards_regular', 'res/scripts/client/'),
    ('garage_rewards_settings', 'res/scripts/client/'),
)
UI_FILES = (
    ('autogaragerewards.collector.json', 'res/gui/gen_resources/'),
    ('settings.html', 'res/gui/gameface/mods/autogaragerewards/'),
    ('settings.css', 'res/gui/gameface/mods/autogaragerewards/'),
    ('settings.js', 'res/gui/gameface/mods/autogaragerewards/'),
    ('mods-list-icon.png', 'res/gui/maps/icons/autogaragerewards/'),
)
META = '''<root>
  <id>{mod_id}</id>
  <version>{version}</version>
  <name>Auto Garage Rewards</name>
  <description>Claims earned Garage rewards with per-source settings, notifications and history.</description>
</root>
'''


def main():
    if sys.version_info[:2] != (2, 7):
        sys.exit('Build this package with CPython 2.7 to match the WoT client.')

    root = os.path.dirname(os.path.abspath(__file__))
    output = os.path.join(root, '{}_{}.wotmod'.format(MOD_ID, VERSION))
    temporary = tempfile.mkdtemp(prefix='autogaragerewards-')
    try:
        modules = []
        for module, directory in MODULES:
            bytecode = os.path.join(temporary, module + '.pyc')
            entry = directory + module + '.pyc'
            py_compile.compile(os.path.join(root, module + '.py'), cfile=bytecode,
                               dfile=entry[4:-1], doraise=True)
            with open(bytecode, 'rb') as compiled:
                # Retain the Python magic number and omit the source timestamp.
                header = compiled.read(8)
                modules.append((entry, header[:4] + b'\0' * 4 + compiled.read()))
        with open(os.path.join(root, 'LICENSE'), 'rb') as license_file:
            license_text = license_file.read().replace(b'\r\n', b'\n')
        with ZipFile(output, 'w', ZIP_STORED) as archive:
            archive.writestr(ZipInfo('meta.xml'), META.format(mod_id=MOD_ID, version=VERSION))
            archive.writestr(ZipInfo('LICENSE'), license_text)
            for directory in ('res/', 'res/scripts/', 'res/scripts/client/',
                              'res/scripts/client/gui/', 'res/scripts/client/gui/mods/',
                              'res/gui/', 'res/gui/gen_resources/', 'res/gui/gameface/',
                              'res/gui/gameface/mods/', 'res/gui/gameface/mods/autogaragerewards/',
                              'res/gui/maps/', 'res/gui/maps/icons/',
                              'res/gui/maps/icons/autogaragerewards/'):
                info = ZipInfo(directory)
                info.external_attr = 0o40755 << 16 | 0x10
                archive.writestr(info, '')
            for entry, payload in modules:
                archive.writestr(ZipInfo(entry), payload)
            for filename, directory in UI_FILES:
                with open(os.path.join(root, 'ui', filename), 'rb') as asset:
                    payload = asset.read()
                if filename.endswith(('.json', '.html', '.css', '.js')):
                    # Keep the archive identical across Git checkout line-ending settings.
                    payload = payload.replace(b'\r\n', b'\n')
                archive.writestr(ZipInfo(directory + filename), payload)
    finally:
        shutil.rmtree(temporary)
    print(output)


if __name__ == '__main__':
    main()
