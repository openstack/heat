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

from unittest import mock

from openstack import exceptions

from heat.common import exception
from heat.engine.clients.os import barbican_sdk
from heat.tests import common
from heat.tests import utils


class BarbicanSDKPluginTest(common.HeatTestCase):

    def setUp(self):
        super(BarbicanSDKPluginTest, self).setUp()
        self.barbican_client = mock.MagicMock()
        con = utils.dummy_context()
        c = con.clients
        self.plugin = c.client_plugin('barbicansdk')
        self.plugin.client = lambda: self.barbican_client

    def test_public_client_name_uses_sdk_plugin(self):
        self.assertIsInstance(self.plugin, barbican_sdk.BarbicanSDKPlugin)

    def test_get_order_raw(self):
        response = mock.Mock(
            status_code=200, headers={}, content=b'', reason='OK', text='')
        response.json.return_value = {'container_ref': 'container'}
        self.barbican_client.key_manager.get.return_value = response

        self.assertEqual(
            {'container_ref': 'container'},
            self.plugin.get_order_raw('order'))
        self.barbican_client.key_manager.get.assert_called_once_with('order')

    def test_get_order_raw_raises_before_json(self):
        response = mock.Mock(status_code=404, headers={}, content=b'',
                             reason='Not Found', text='Not Found')
        response.json.side_effect = AssertionError(
            'JSON must not be parsed after an HTTP error')
        self.barbican_client.key_manager.get.return_value = response

        self.assertRaises(exceptions.NotFoundException,
                          self.plugin.get_order_raw, 'order')
        response.json.assert_not_called()

    def test_get_order_raw_propagates_forbidden(self):
        response = mock.Mock(status_code=403, headers={}, content=b'',
                             reason='Forbidden', text='Forbidden')
        self.barbican_client.key_manager.get.return_value = response

        self.assertRaises(exceptions.ForbiddenException,
                          self.plugin.get_order_raw, 'order')
        response.json.assert_not_called()

    def test_get_secret_by_ref(self):
        # The constraint path is a metadata-only raw adapter GET (no payload
        # decrypt); a 200 response means the secret exists.
        resp = mock.Mock(status_code=200)
        self.barbican_client.key_manager.get.return_value = resp
        self.assertEqual(resp, self.plugin.get_secret_by_ref("secret"))

    def test_get_secret_by_ref_uses_raw_metadata_get(self):
        # The raw adapter get() must be used (not the typed, decrypting
        # get_secret()), and it accepts the full href unchanged.
        href = 'http://192.0.2.1/key-manager/v1/secrets/abc-123'
        self.barbican_client.key_manager.get.return_value = mock.Mock(
            status_code=200)
        self.plugin.get_secret_by_ref(href)
        self.barbican_client.key_manager.get.assert_called_once_with(href)
        self.barbican_client.key_manager.get_secret.assert_not_called()

    def test_get_secret_by_ref_not_found(self):
        # raise_exc defaults to False, so a missing secret comes back as a
        # 404 Response rather than an exception.
        self.barbican_client.key_manager.get.return_value = mock.Mock(
            status_code=404)
        self.assertRaises(
            exception.EntityNotFound,
            self.plugin.get_secret_by_ref,
            "http://192.0.2.1/key-manager/v1/secrets/does-not-exist")

    def test_get_secret_payload_by_ref(self):
        secret = mock.Mock(
            secret_ref='ref', payload='payload content')
        self.barbican_client.key_manager.get_secret.return_value = secret
        self.assertEqual('payload content',
                         self.plugin.get_secret_payload_by_ref("secret"))

    def test_get_secret_payload_by_ref_reduces_href_to_id(self):
        # The payload path uses the typed get_secret(), which needs the bare
        # UUID, not the full href.
        href = 'http://192.0.2.1/key-manager/v1/secrets/abc-123'
        self.barbican_client.key_manager.get_secret.return_value = mock.Mock(
            secret_ref=href, payload='p')
        self.plugin.get_secret_payload_by_ref(href)
        self.barbican_client.key_manager.get_secret.assert_called_once_with(
            'abc-123')

    def test_get_secret_payload_by_ref_unpopulated_raises(self):
        # The SDK's Secret.fetch() swallows a 404 and returns an unpopulated
        # resource (secret_ref is None); the plugin must translate that into
        # EntityNotFound.
        self.barbican_client.key_manager.get_secret.return_value = mock.Mock(
            secret_ref=None)
        self.assertRaises(
            exception.EntityNotFound,
            self.plugin.get_secret_payload_by_ref,
            "http://192.0.2.1/key-manager/v1/secrets/does-not-exist")

    def test_get_secret_payload_by_ref_not_found(self):
        self.barbican_client.key_manager.get_secret.side_effect = (
            exceptions.NotFoundException())
        self.assertRaises(
            exception.EntityNotFound,
            self.plugin.get_secret_payload_by_ref,
            "secret")

    def test_get_container_by_ref(self):
        container = mock.Mock()
        self.barbican_client.key_manager.get_container.return_value = container
        self.assertEqual(container,
                         self.plugin.get_container_by_ref("container"))

    def test_get_container_by_ref_not_found(self):
        self.barbican_client.key_manager.get_container.side_effect = (
            exceptions.NotFoundException())
        self.assertRaises(
            exception.EntityNotFound,
            self.plugin.get_container_by_ref,
            "container")

    def test_get_container_by_ref_reduces_href_to_id(self):
        href = 'http://192.0.2.1/key-manager/v1/containers/def-456'
        self.barbican_client.key_manager.get_container.return_value = (
            mock.Mock())
        self.plugin.get_container_by_ref(href)
        self.barbican_client.key_manager.get_container.assert_called_once_with(
            'def-456')


class RefToIdTest(common.HeatTestCase):

    def test_none(self):
        self.assertIsNone(barbican_sdk.ref_to_id(None))

    def test_full_href(self):
        self.assertEqual(
            'abc-123',
            barbican_sdk.ref_to_id(
                'http://192.0.2.1/key-manager/v1/secrets/abc-123'))

    def test_trailing_slash(self):
        self.assertEqual(
            'abc-123',
            barbican_sdk.ref_to_id(
                'http://192.0.2.1/key-manager/v1/secrets/abc-123/'))

    def test_bare_id_passthrough(self):
        self.assertEqual('abc-123', barbican_sdk.ref_to_id('abc-123'))


class SecretConstraintTest(common.HeatTestCase):

    def setUp(self):
        super(SecretConstraintTest, self).setUp()
        self.ctx = utils.dummy_context()
        self.mock_get_secret_by_ref = mock.Mock()
        self.ctx.clients.client_plugin(
            'barbicansdk').get_secret_by_ref = self.mock_get_secret_by_ref
        self.constraint = barbican_sdk.SecretConstraint()

    def test_validation(self):
        self.mock_get_secret_by_ref.return_value = {}
        self.assertTrue(self.constraint.validate("foo", self.ctx))

    def test_validation_error(self):
        self.mock_get_secret_by_ref.side_effect = exception.EntityNotFound(
            entity='Secret', name='bar')
        self.assertFalse(self.constraint.validate("bar", self.ctx))


class ContainerConstraintTest(common.HeatTestCase):

    def setUp(self):
        super(ContainerConstraintTest, self).setUp()
        self.ctx = utils.dummy_context()
        self.mock_get_container_by_ref = mock.Mock()
        self.ctx.clients.client_plugin(
            'barbicansdk').get_container_by_ref = (
                self.mock_get_container_by_ref)
        self.constraint = barbican_sdk.ContainerConstraint()

    def test_validation(self):
        self.mock_get_container_by_ref.return_value = {}
        self.assertTrue(self.constraint.validate("foo", self.ctx))

    def test_validation_error(self):
        self.mock_get_container_by_ref.side_effect = exception.EntityNotFound(
            entity='Container', name='bar')
        self.assertFalse(self.constraint.validate("bar", self.ctx))
