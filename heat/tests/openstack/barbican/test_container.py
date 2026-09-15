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

from heat.common import exception
from heat.common import template_format
from heat.engine.clients.os import barbican_sdk
from heat.engine.resources.openstack.barbican import container
from heat.engine import rsrc_defn
from heat.engine import scheduler
from heat.tests import common
from heat.tests import utils

stack_template_generic = '''
heat_template_version: 2015-10-15
description: Test template
resources:
  container:
    type: OS::Barbican::GenericContainer
    properties:
      name: mynewcontainer
      secrets:
        - name: secret1
          ref: ref1
        - name: secret2
          ref: ref2
'''

stack_template_certificate = '''
heat_template_version: 2015-10-15
description: Test template
resources:
  container:
    type: OS::Barbican::CertificateContainer
    properties:
      name: mynewcontainer
      certificate_ref: cref
      private_key_ref: pkref
      private_key_passphrase_ref: pkpref
      intermediates_ref: iref
'''

stack_template_rsa = '''
heat_template_version: 2015-10-15
description: Test template
resources:
  container:
    type: OS::Barbican::RSAContainer
    properties:
      name: mynewcontainer
      private_key_ref: pkref
      private_key_passphrase_ref: pkpref
      public_key_ref: pubref
'''


def template_by_name(name='OS::Barbican::GenericContainer'):
    mapping = {'OS::Barbican::GenericContainer': stack_template_generic,
               'OS::Barbican::CertificateContainer':
               stack_template_certificate,
               'OS::Barbican::RSAContainer': stack_template_rsa}
    return mapping[name]


class FakeContainer(object):

    def __init__(self, container_ref):
        self.container_ref = container_ref


class TestContainer(common.HeatTestCase):

    def setUp(self):
        super(TestContainer, self).setUp()

        self.patcher_client = mock.patch.object(
            container.GenericContainer, 'client')
        self.patcher_plugin = mock.patch.object(
            container.GenericContainer, 'client_plugin')
        mock_client = self.patcher_client.start()
        self.client = mock_client.return_value
        mock_plugin = self.patcher_plugin.start()
        self.client_plugin = mock_plugin.return_value
        # Containers reference secrets via the 'barbicansdk.secret' constraint.
        validate = self.patchobject(barbican_sdk.SecretConstraint, 'validate')
        validate.return_value = True

    def tearDown(self):
        super(TestContainer, self).tearDown()
        self.patcher_client.stop()
        self.patcher_plugin.stop()

    def _create_resource(self, name, snippet=None, stack=None,
                         tmpl_name='OS::Barbican::GenericContainer'):

        tmpl = template_format.parse(template_by_name(tmpl_name))
        if stack is None:
            self.stack = utils.parse_stack(tmpl)
        else:
            self.stack = stack
        resource_defns = self.stack.t.resource_definitions(self.stack)
        if snippet is None:
            snippet = resource_defns['container']
        res_class = container.resource_mapping()[tmpl_name]
        res = res_class(name, snippet, self.stack)
        res.check_create_complete = mock.Mock(return_value=True)
        self.client.key_manager.create_container.return_value = FakeContainer(
            name + '_ref')
        scheduler.TaskRunner(res.create)()
        return res

    def test_create_generic(self):
        res = self._create_resource('foo')
        expected_state = (res.CREATE, res.COMPLETE)
        self.assertEqual(expected_state, res.state)
        args = self.client.key_manager.create_container.call_args[1]
        self.assertEqual('mynewcontainer', args['name'])
        self.assertEqual('generic', args['type'])
        self.assertEqual([{'name': 'secret1', 'secret_ref': 'ref1'},
                          {'name': 'secret2', 'secret_ref': 'ref2'}],
                         args['secret_refs'])
        self.assertEqual(sorted(['ref1', 'ref2']), sorted(res.get_refs()))

    def test_create_certificate(self):
        res = self._create_resource(
            'foo', tmpl_name='OS::Barbican::CertificateContainer')
        expected_state = (res.CREATE, res.COMPLETE)
        self.assertEqual(expected_state, res.state)
        args = self.client.key_manager.create_container.call_args[1]
        self.assertEqual('mynewcontainer', args['name'])
        self.assertEqual('certificate', args['type'])
        expected = [{'name': 'certificate', 'secret_ref': 'cref'},
                    {'name': 'private_key', 'secret_ref': 'pkref'},
                    {'name': 'private_key_passphrase', 'secret_ref': 'pkpref'},
                    {'name': 'intermediates', 'secret_ref': 'iref'}]
        self.assertEqual(sorted(expected, key=lambda r: r['name']),
                         sorted(args['secret_refs'], key=lambda r: r['name']))
        self.assertEqual(sorted(['pkref', 'pkpref', 'iref', 'cref']),
                         sorted(res.get_refs()))

    def test_create_rsa(self):
        res = self._create_resource(
            'foo', tmpl_name='OS::Barbican::RSAContainer')
        expected_state = (res.CREATE, res.COMPLETE)
        self.assertEqual(expected_state, res.state)
        args = self.client.key_manager.create_container.call_args[1]
        self.assertEqual('mynewcontainer', args['name'])
        self.assertEqual('rsa', args['type'])
        expected = [{'name': 'public_key', 'secret_ref': 'pubref'},
                    {'name': 'private_key', 'secret_ref': 'pkref'},
                    {'name': 'private_key_passphrase', 'secret_ref': 'pkpref'}]
        self.assertEqual(sorted(expected, key=lambda r: r['name']),
                         sorted(args['secret_refs'], key=lambda r: r['name']))
        self.assertEqual(sorted(['pkref', 'pubref', 'pkpref']),
                         sorted(res.get_refs()))

    def test_create_failed_on_validation(self):
        tmpl = template_format.parse(template_by_name())
        stack = utils.parse_stack(tmpl)
        props = tmpl['resources']['container']['properties']
        props['secrets'].append({'name': 'secret3', 'ref': 'ref1'})
        defn = rsrc_defn.ResourceDefinition(
            'failed_container', 'OS::Barbican::GenericContainer', props)
        res = container.GenericContainer('foo', defn, stack)
        self.assertRaisesRegex(exception.StackValidationFailed,
                               'Duplicate refs are not allowed',
                               res.validate)

    def test_attributes(self):
        mock_container = mock.Mock()
        mock_container.status = 'test-status'
        mock_container.container_ref = 'test-container-ref'
        # The SDK returns secret_refs as a list of dicts; FnGetAtt converts
        # it back to the {name: ref} map the attribute has always exposed.
        mock_container.secret_refs = [{'name': 'name1', 'secret_ref': 'ref'}]
        mock_container.consumers = [{'name': 'name1', 'ref': 'ref1'}]
        res = self._create_resource('foo')
        self.client.key_manager.get_container.return_value = mock_container
        self.assertEqual('test-status', res.FnGetAtt('status'))
        self.assertEqual('test-container-ref', res.FnGetAtt('container_ref'))
        self.assertEqual({'name1': 'ref'}, res.FnGetAtt('secret_refs'))
        self.assertEqual([{'name': 'name1', 'ref': 'ref1'}],
                         res.FnGetAtt('consumers'))

    def test_check_create_complete(self):
        tmpl = template_format.parse(template_by_name())
        stack = utils.parse_stack(tmpl)
        resource_defns = stack.t.resource_definitions(stack)
        res_template = resource_defns['container']
        res = container.GenericContainer('foo', res_template, stack)
        mock_active = mock.Mock(status='ACTIVE')
        self.client.key_manager.get_container.return_value = mock_active
        self.assertTrue(res.check_create_complete('foo'))
        mock_not_active = mock.Mock(status='PENDING')
        self.client.key_manager.get_container.return_value = mock_not_active
        self.assertFalse(res.check_create_complete('foo'))
        mock_not_active = mock.Mock(status='ERROR', error_reason='foo',
                                    error_status_code=500)
        self.client.key_manager.get_container.return_value = mock_not_active
        exc = self.assertRaises(exception.ResourceInError,
                                res.check_create_complete, 'foo')
        self.assertIn('foo', str(exc))
        self.assertIn('500', str(exc))

    def test_handle_delete(self):
        res = self._create_resource('foo')
        res.resource_id = 'cid'
        res.handle_delete()
        self.client.key_manager.delete_container.assert_called_once_with(
            'cid')

    def test_attributes_reduce_href_to_id(self):
        # resource_id is a full href; the typed get_container() must receive
        # the bare UUID.
        res = self._create_resource('foo')
        res.resource_id = (
            'http://192.0.2.1/key-manager/v1/containers/def-456')
        self.client.key_manager.get_container.return_value = mock.Mock(
            status='ACTIVE', secret_refs=[])
        res.FnGetAtt('status')
        self.client.key_manager.get_container.assert_called_with('def-456')

    def test_handle_delete_reduces_href_to_id(self):
        res = self._create_resource('foo')
        res.resource_id = (
            'http://192.0.2.1/key-manager/v1/containers/def-456')
        res.handle_delete()
        self.client.key_manager.delete_container.assert_called_once_with(
            'def-456')
