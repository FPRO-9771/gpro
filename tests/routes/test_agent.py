"""The machine agent, published under /agent/ with no login."""
import io
import tarfile

from machine.package import ARCHIVE_NAME, VERSION_FILE, build


class TestPublishedWithNoLogin:

    def test_the_version_is_the_packages(self, anon_client):
        response = anon_client.get('/agent/version')
        assert response.status_code == 200
        assert response.get_json() == {'version': build().version}

    def test_the_package_is_the_one_built_from_these_files(self, anon_client):
        response = anon_client.get(f'/agent/{ARCHIVE_NAME}')
        assert response.status_code == 200
        assert response.data == build().archive
        with tarfile.open(fileobj=io.BytesIO(response.data)) as tar:
            stamp = tar.extractfile(VERSION_FILE).read().decode().strip()
        assert stamp == build().version

    def test_the_install_script_installs_from_the_site_that_served_it(self, anon_client):
        response = anon_client.get('/agent/install.sh', base_url='https://cnc.fpro.team')
        text = response.get_data(as_text=True)
        assert response.status_code == 200
        assert 'SITE="${GPRO_SITE:-https://cnc.fpro.team}"' in text
        assert '__SITE__' not in text

    def test_the_uninstall_script(self, anon_client):
        response = anon_client.get('/agent/uninstall.sh')
        assert response.status_code == 200
        assert response.get_data(as_text=True).startswith('#!/bin/sh')

    def test_nothing_else_is_served(self, anon_client):
        for name in ('agent.json', 'install.ps1', '../app.py', 'macos.py'):
            assert anon_client.get(f'/agent/{name}').status_code == 404
