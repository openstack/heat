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
from oslo_config import cfg

from heat.engine.clients.os import openstacksdk
from heat.tests import common
from heat.tests import utils


class OpenStackSDKPluginTest(common.HeatTestCase):
    @mock.patch('openstack.connection.Connection')
    def setUp(self, mock_connection):
        super(OpenStackSDKPluginTest, self).setUp()
        context = utils.dummy_context()
        self.plugin = context.clients.client_plugin('openstack')

    def test_create(self):
        client = self.plugin.client()
        self.assertIsNotNone(client.network.segments)

    def test_get_service_interfaces(self):
        cfg.CONF.set_override('endpoint_type', 'internal',
                              group='clients')
        cfg.CONF.set_override('endpoint_type', 'admin',
                              group='clients_neutron')
        interfaces = self.plugin._get_service_interfaces()
        # per-client override from [clients_neutron] is honoured
        self.assertEqual('admin', interfaces['network_interface'])
        # other services fall back to the generic value
        self.assertEqual('internal', interfaces['compute_interface'])
        # service types containing '-' are normalised the same way as
        # openstacksdk does when looking up '<service_type>_interface'
        self.assertEqual('internal', interfaces['load_balancer_interface'])
        self.assertNotIn('load-balancer_interface', interfaces)

    @mock.patch('openstack.config.cloud_region.from_session')
    @mock.patch('openstack.connection.Connection')
    def test_create_passes_interfaces(self, mock_conn, mock_from_session):
        cfg.CONF.set_override('endpoint_type', 'internal',
                              group='clients_neutron')
        self.plugin._create()
        kwargs = mock_from_session.call_args.kwargs
        self.assertEqual('internal', kwargs['network_interface'])
        self.assertEqual('public', kwargs['compute_interface'])
        self.assertEqual('public', kwargs['load_balancer_interface'])

    def test_is_not_found(self):
        self.assertFalse(self.plugin.is_not_found(
            exceptions.HttpException(http_status=400)))
        self.assertFalse(self.plugin.is_not_found(Exception))
        self.assertTrue(self.plugin.is_not_found(
            exceptions.NotFoundException(http_status=404)))


class SegmentConstraintTest(common.HeatTestCase):

    def setUp(self):
        super(SegmentConstraintTest, self).setUp()
        self.ctx = utils.dummy_context()
        self.mock_find_segment = mock.Mock()
        self.ctx.clients.client_plugin(
            'openstack').find_network_segment = self.mock_find_segment
        self.constraint = openstacksdk.SegmentConstraint()

    def test_validation(self):
        self.mock_find_segment.side_effect = [
            "seg1", exceptions.ResourceNotFound(),
            exceptions.DuplicateResource()]
        self.assertTrue(self.constraint.validate("foo", self.ctx))
        self.assertFalse(self.constraint.validate("bar", self.ctx))
        self.assertFalse(self.constraint.validate("baz", self.ctx))
