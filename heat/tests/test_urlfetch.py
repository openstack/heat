#
#    Licensed under the Apache License, Version 2.0 (the "License"); you may
#    not use this file except in compliance with the License. You may obtain
#    a copy of the License at
#
#         http://www.apache.org/licenses/LICENSE-2.0
#
#    Unless required by applicable law or agreed to in writing, software
#    distributed under the License is distributed on an "AS IS" BASIS, WITHOUT
#    WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied. See the
#    License for the specific language governing permissions and limitations
#    under the License.

import io
import urllib.error
import urllib.request

from oslo_config import cfg
import requests
from requests import exceptions

from heat.common import urlfetch
from heat.tests import common


class Response(object):
    def __init__(self, buf=''):
        self.buf = buf

    def iter_content(self, chunk_size=1):
        while self.buf:
            yield self.buf[:chunk_size]
            self.buf = self.buf[chunk_size:]

    def raise_for_status(self):
        pass


class UrlFetchTest(common.HeatTestCase):

    def test_file_scheme_default_behaviour(self):
        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, 'file:///etc/profile')

    def test_file_scheme_supported(self):
        data = '{ "foo": "bar" }'
        url = 'file:///etc/profile'
        mock_open = self.patchobject(urllib.request, 'urlopen')
        mock_open.return_value = io.StringIO(data)
        self.assertEqual(data, urlfetch.get(url, allowed_schemes=['file']))
        mock_open.assert_called_once_with(url)

    def test_file_scheme_failure(self):
        url = 'file:///etc/profile'
        mock_open = self.patchobject(urllib.request, 'urlopen')
        mock_open.side_effect = urllib.error.URLError('oops')
        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, url, allowed_schemes=['file'])
        mock_open.assert_called_once_with(url)

    def test_http_scheme(self):
        url = 'http://example.com/template'
        data = b'{ "foo": "bar" }'
        response = Response(data)
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = response
        self.assertEqual(data, urlfetch.get(url))
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_https_scheme(self):
        url = 'https://example.com/template'
        data = b'{ "foo": "bar" }'
        response = Response(data)
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = response
        self.assertEqual(data, urlfetch.get(url))
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_http_error(self):
        url = 'http://example.com/template'
        mock_get = self.patchobject(requests, 'get')
        mock_get.side_effect = exceptions.HTTPError()
        self.assertRaises(urlfetch.URLFetchError, urlfetch.get, url)
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_non_exist_url(self):
        url = 'http://non-exist.com/template'
        mock_get = self.patchobject(requests, 'get')
        mock_get.side_effect = exceptions.Timeout()
        self.assertRaises(urlfetch.URLFetchError, urlfetch.get, url)
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_garbage(self):
        self.assertRaises(urlfetch.URLFetchError, urlfetch.get, 'wibble')

    def test_max_fetch_size_okay(self):
        url = 'http://example.com/template'
        data = b'{ "foo": "bar" }'
        response = Response(data)
        cfg.CONF.set_override('max_template_size', 500)
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = response
        urlfetch.get(url)
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_max_fetch_size_error(self):
        url = 'http://example.com/template'
        data = b'{ "foo": "bar" }'
        response = Response(data)
        cfg.CONF.set_override('max_template_size', 5)
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = response
        exception = self.assertRaises(urlfetch.URLFetchError,
                                      urlfetch.get, url)
        self.assertIn("Template exceeds", str(exception))
        mock_get.assert_called_once_with(url, stream=True, timeout=60)

    def test_allowed_template_url_schemes_empty_disables_all(self):
        cfg.CONF.set_override('allowed_template_url_schemes', [])
        mock_get = self.patchobject(requests, 'get')
        mock_open = self.patchobject(urllib.request, 'urlopen')

        for url, schemes in [
            ('http://example.com/template', ('http', 'https')),
            ('https://example.com/template', ('http', 'https')),
            ('file:///etc/heat/templates/test.yaml',
             ('http', 'https', 'file')),
        ]:
            self.assertRaises(
                urlfetch.URLFetchError,
                urlfetch.get, url, allowed_schemes=schemes)

        mock_get.assert_not_called()
        mock_open.assert_not_called()

    def test_allowed_template_url_schemes_https_only(self):
        cfg.CONF.set_override('allowed_template_url_schemes', ['https'])
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = Response(b'{ "foo": "bar" }')

        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, 'http://example.com/template')
        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, 'file:///etc/profile',
                          allowed_schemes=('http', 'https', 'file'))
        mock_get.assert_not_called()

        self.assertEqual(b'{ "foo": "bar" }',
                         urlfetch.get('https://example.com/template'))
        mock_get.assert_called_once_with(
            'https://example.com/template', stream=True, timeout=60)

    def test_allowed_template_url_schemes_file_only_still_blocks_user(self):
        cfg.CONF.set_override('allowed_template_url_schemes', ['file'])
        mock_open = self.patchobject(urllib.request, 'urlopen')
        mock_open.return_value = io.StringIO('{ "foo": "bar" }')

        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, 'http://example.com/template')
        self.assertRaises(urlfetch.URLFetchError,
                          urlfetch.get, 'file:///etc/profile')
        mock_open.assert_not_called()

        self.assertEqual(
            '{ "foo": "bar" }',
            urlfetch.get('file:///etc/profile',
                         allowed_schemes=('http', 'https', 'file')))
        mock_open.assert_called_once_with('file:///etc/profile')

    def test_allowed_template_url_schemes_case_insensitive(self):
        cfg.CONF.set_override('allowed_template_url_schemes', ['HTTPS'])
        mock_get = self.patchobject(requests, 'get')
        mock_get.return_value = Response(b'{ "foo": "bar" }')

        self.assertEqual(b'{ "foo": "bar" }',
                         urlfetch.get('https://example.com/template'))
