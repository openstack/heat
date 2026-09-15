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
from heat.common import template_format
from heat.engine.resources.openstack.barbican import order
from heat.engine import rsrc_defn
from heat.engine import scheduler
from heat.tests import common
from heat.tests import utils

stack_template = '''
heat_template_version: 2013-05-23
description: Test template
resources:
  order:
    type: OS::Barbican::Order
    properties:
      name: foobar-order
      algorithm: aes
      bit_length: 256
      mode: cbc
      type: key
'''


class FakeOrder(object):

    def __init__(self, order_ref):
        self.order_ref = order_ref


class TestOrder(common.HeatTestCase):

    def setUp(self):
        super(TestOrder, self).setUp()
        tmpl = template_format.parse(stack_template)
        self.stack = utils.parse_stack(tmpl)

        resource_defns = self.stack.t.resource_definitions(self.stack)
        self.res_template = resource_defns['order']
        self.props = tmpl['resources']['order']['properties']

        self.patcher_client = mock.patch.object(order.Order, 'client')
        self.patcher_plugin = mock.patch.object(order.Order, 'client_plugin')
        mock_client = self.patcher_client.start()
        self.barbican = mock_client.return_value
        mock_plugin = self.patcher_plugin.start()
        self.barbican_plugin = mock_plugin.return_value
        self.barbican_plugin.get_order_raw.side_effect = (
            self._get_order_raw)

    def tearDown(self):
        super(TestOrder, self).tearDown()
        self.patcher_client.stop()
        self.patcher_plugin.stop()

    def _get_order_raw(self, order_ref):
        response = self.barbican.key_manager.get(order_ref)
        exceptions.raise_from_response(response)
        return response.json()

    def _create_resource(self, name, snippet, stack):
        res = order.Order(name, snippet, stack)
        res.check_create_complete = mock.Mock(return_value=True)
        self.barbican.key_manager.create_order.return_value = FakeOrder(name)
        scheduler.TaskRunner(res.create)()
        return res

    def test_create_order(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        expected_state = (res.CREATE, res.COMPLETE)
        self.assertEqual(expected_state, res.state)
        args = self.barbican.key_manager.create_order.call_args[1]
        # The SDK Order takes the order type plus a nested 'meta' dict; every
        # other property is packed into meta.
        self.assertEqual('key', args['type'])
        meta = args['meta']
        self.assertEqual('foobar-order', meta['name'])
        self.assertEqual('aes', meta['algorithm'])
        self.assertEqual('cbc', meta['mode'])
        self.assertEqual(256, meta['bit_length'])
        self.assertNotIn('type', meta)

    def test_create_order_without_type_fail(self):
        props = self.props.copy()
        del props['type']
        snippet = self.res_template.freeze(properties=props)

        self.assertRaisesRegex(exception.ResourceFailure,
                               'Property type not assigned',
                               self._create_resource,
                               'foo',
                               snippet, self.stack)

    def test_validate_non_certificate_order(self):
        props = self.props.copy()
        del props['bit_length']
        del props['algorithm']
        snippet = self.res_template.freeze(properties=props)
        res = self._create_resource('test', snippet, self.stack)
        msg = ("Properties algorithm and bit_length are required for "
               "key type of order.")
        self.assertRaisesRegex(exception.StackValidationFailed,
                               msg,
                               res.validate)

    def test_validate_certificate_with_profile_without_ca_id(self):
        props = self.props.copy()
        props['profile'] = 'cert'
        props['type'] = 'certificate'
        snippet = self.res_template.freeze(properties=props)
        res = self._create_resource('test', snippet, self.stack)
        msg = ("profile cannot be specified without ca_id.")
        self.assertRaisesRegex(exception.ResourcePropertyDependency,
                               msg,
                               res.validate)

    def test_key_order_validation_fail(self):
        props = self.props.copy()
        props['pass_phrase'] = "something"
        snippet = self.res_template.freeze(properties=props)
        res = self._create_resource('test', snippet, self.stack)
        msg = ("Unexpected properties: pass_phrase. Only these properties "
               "are allowed for key type of order: algorithm, "
               "bit_length, expiration, mode, name, payload_content_type.")
        self.assertRaisesRegex(exception.StackValidationFailed,
                               msg,
                               res.validate)

    def test_certificate_validation_fail(self):
        props = self.props.copy()
        props['type'] = 'certificate'
        snippet = self.res_template.freeze(properties=props)
        res = self._create_resource('test', snippet, self.stack)
        msg = ("Unexpected properties: algorithm, bit_length, mode. Only "
               "these properties are allowed for certificate type of order: "
               "ca_id, name, profile, request_data, request_type, "
               "source_container_ref, subject_dn.")
        self.assertRaisesRegex(exception.StackValidationFailed,
                               msg,
                               res.validate)

    def test_asymmetric_order_validation_fail(self):
        props = self.props.copy()
        props['type'] = 'asymmetric'
        props['subject_dn'] = 'asymmetric'
        snippet = self.res_template.freeze(properties=props)
        res = self._create_resource('test', snippet, self.stack)
        msg = ("Unexpected properties: subject_dn. Only these properties are "
               "allowed for asymmetric type of order: algorithm, bit_length, "
               "expiration, mode, name, pass_phrase, payload_content_type")
        self.assertRaisesRegex(exception.StackValidationFailed,
                               msg,
                               res.validate)

    def test_attributes(self):
        mock_order = mock.Mock()
        mock_order.status = 'test-status'
        mock_order.order_ref = 'test-order-ref'
        mock_order.secret_ref = 'test-secret-ref'

        res = self._create_resource('foo', self.res_template, self.stack)
        self.barbican.key_manager.get_order.return_value = mock_order

        self.assertEqual('test-order-ref', res.FnGetAtt('order_ref'))
        self.assertEqual('test-secret-ref', res.FnGetAtt('secret_ref'))

    def test_attributes_handle_exceptions(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        self.barbican.key_manager.get_order.side_effect = (
            exceptions.SDKException('boom'))
        self.assertRaises(exceptions.SDKException, res.FnGetAtt, 'order_ref')

    def test_container_attributes(self):
        # container_ref is not modelled on the SDK Order, so it is read from
        # the raw order body; the container's secrets are then looked up by
        # name in secret_refs and fetched individually.
        res = self._create_resource('foo', self.res_template, self.stack)
        self.barbican.key_manager.get_order.return_value = mock.Mock()
        response = mock.Mock(status_code=200, headers={}, content=b'',
                             reason='OK', text='')
        response.json.return_value = {'container_ref': 'test-container-ref'}
        self.barbican.key_manager.get.return_value = response

        mock_container = mock.Mock()
        mock_container.secret_refs = [
            {'name': 'public_key', 'secret_ref': 'pubref'},
            {'name': 'private_key', 'secret_ref': 'pkref'},
            {'name': 'certificate', 'secret_ref': 'certref'},
            {'name': 'intermediates', 'secret_ref': 'intref'}]
        self.barbican.key_manager.get_container.return_value = mock_container

        payloads = {
            'pubref': mock.Mock(payload='public-key'),
            'pkref': mock.Mock(payload='private-key'),
            'certref': mock.Mock(payload='cert'),
            'intref': mock.Mock(payload='interm')}
        self.barbican.key_manager.get_secret.side_effect = (
            lambda ref: payloads[ref])

        self.assertEqual('public-key', res.FnGetAtt('public_key'))
        self.barbican.key_manager.get_container.assert_called_with(
            'test-container-ref')
        self.assertEqual('private-key', res.FnGetAtt('private_key'))
        self.assertEqual('cert', res.FnGetAtt('certificate'))
        self.assertEqual('interm', res.FnGetAtt('intermediates'))
        self.assertEqual(4, response.json.call_count)

    def test_container_ref_attribute(self):
        # container_ref comes straight from the raw order body.
        res = self._create_resource('foo', self.res_template, self.stack)
        self.barbican.key_manager.get_order.return_value = mock.Mock()
        response = mock.Mock(status_code=200, headers={}, content=b'',
                             reason='OK', text='')
        response.json.return_value = {'container_ref': 'test-container-ref'}
        self.barbican.key_manager.get.return_value = response
        self.assertEqual('test-container-ref',
                         res.FnGetAtt('container_ref'))
        response.json.assert_called_once_with()

    def test_raw_response_raises_before_json(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        res.resource_id = 'foo'
        self.barbican.key_manager.get_order.return_value = mock.Mock()
        response = mock.Mock(status_code=404, headers={}, content=b'',
                             reason='Not Found', text='Not Found')
        response.json.side_effect = AssertionError(
            'JSON must not be parsed after an HTTP error')
        self.barbican.key_manager.get.return_value = response

        self.assertRaises(exceptions.NotFoundException,
                          res._resolve_attribute, 'container_ref')
        response.json.assert_not_called()

    def test_create_order_sets_resource_id(self):
        self.barbican.key_manager.create_order.return_value = FakeOrder('foo')
        res = self._create_resource('foo', self.res_template, self.stack)

        self.assertEqual('foo', res.resource_id)

    def test_create_order_with_octet_stream(self):
        content_type = 'application/octet-stream'
        self.props['payload_content_type'] = content_type
        defn = rsrc_defn.ResourceDefinition('foo', 'OS::Barbican::Order',
                                            self.props)
        res = self._create_resource(defn.name, defn, self.stack)

        meta = self.barbican.key_manager.create_order.call_args[1]['meta']
        self.assertEqual(content_type, meta[res.PAYLOAD_CONTENT_TYPE])

    def test_check_create_complete(self):
        res = order.Order('foo', self.res_template, self.stack)

        mock_active = mock.Mock(status='ACTIVE')
        self.barbican.key_manager.get_order.return_value = mock_active
        self.assertTrue(res.check_create_complete('foo'))

        mock_not_active = mock.Mock(status='PENDING')
        self.barbican.key_manager.get_order.return_value = mock_not_active
        self.assertFalse(res.check_create_complete('foo'))

        # error_reason / error_status_code are not modelled on the SDK Order,
        # so the failure message is rebuilt from the raw order body.
        self.barbican.key_manager.get_order.return_value = mock.Mock(
            status='ERROR')
        response = mock.Mock(status_code=200, headers={}, content=b'',
                             reason='OK', text='')
        response.json.return_value = {
            'error_reason': 'foo', 'error_status_code': 500}
        self.barbican.key_manager.get.return_value = response
        exc = self.assertRaises(exception.Error,
                                res.check_create_complete, 'foo')
        self.assertIn('foo', str(exc))
        self.assertIn('500', str(exc))
        response.json.assert_called_once_with()

    def test_show_resource_validates_response(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        response = mock.Mock(status_code=200, headers={}, content=b'',
                             reason='OK', text='')
        response.json.return_value = {'container_ref': 'test-container-ref'}
        self.barbican.key_manager.get.return_value = response

        self.assertEqual({'container_ref': 'test-container-ref'},
                         res._show_resource())
        response.json.assert_called_once_with()

    def test_handle_delete(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        res.resource_id = 'oid'
        res.handle_delete()
        self.barbican.key_manager.delete_order.assert_called_once_with(
            'oid')

    def test_handle_delete_reduces_href_to_id(self):
        res = self._create_resource('foo', self.res_template, self.stack)
        res.resource_id = 'http://192.0.2.1/key-manager/v1/orders/oid-789'
        res.handle_delete()
        self.barbican.key_manager.delete_order.assert_called_once_with(
            'oid-789')

    def test_container_attributes_split_href_and_id(self):
        # Proves the seam: TYPED proxy calls (get_order/get_container/
        # get_secret) receive bare UUIDs, while the RAW adapter get() keeps
        # the full href unchanged.
        order_href = 'http://192.0.2.1/key-manager/v1/orders/oid-789'
        container_href = (
            'http://192.0.2.1/key-manager/v1/containers/cid-1')
        secret_href = 'http://192.0.2.1/key-manager/v1/secrets/sid-1'
        res = self._create_resource('foo', self.res_template, self.stack)
        res.resource_id = order_href
        self.barbican.key_manager.get_order.return_value = mock.Mock()
        response = mock.Mock(status_code=200, headers={}, content=b'',
                             reason='OK', text='')
        response.json.return_value = {'container_ref': container_href}
        self.barbican.key_manager.get.return_value = response
        self.barbican.key_manager.get_container.return_value = mock.Mock(
            secret_refs=[{'name': 'public_key', 'secret_ref': secret_href}])
        self.barbican.key_manager.get_secret.return_value = mock.Mock(
            payload='public-key')

        self.assertEqual('public-key', res.FnGetAtt('public_key'))
        # typed calls -> bare ids
        self.barbican.key_manager.get_order.assert_called_with('oid-789')
        self.barbican.key_manager.get_container.assert_called_with('cid-1')
        self.barbican.key_manager.get_secret.assert_called_with('sid-1')
        # raw adapter call -> full href, unchanged
        self.barbican.key_manager.get.assert_called_with(order_href)
