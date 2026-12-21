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

from heat.engine.clients.os import barbican_sdk
from heat.engine import resource


class BarbicanResource(resource.Resource):
    default_client_name = 'barbicansdk'

    _SDK_RESOURCE_NAMES = {
        'secrets': 'secret',
        'containers': 'container',
        'orders': 'order',
    }

    def _show_resource(self):
        sdk_name = self._SDK_RESOURCE_NAMES[self.entity]
        get_method = getattr(
            self.client().key_manager,
            f'get_{sdk_name}')

        sdk_resource = get_method(
            barbican_sdk.ref_to_id(self.resource_id))

        return sdk_resource.to_dict(
            computed=False,
            original_names=True,
            headers=False)

    def handle_delete(self):
        if self.resource_id is None:
            return

        sdk_name = self._SDK_RESOURCE_NAMES[self.entity]
        delete_method = getattr(
            self.client().key_manager,
            f'delete_{sdk_name}')

        delete_method(
            barbican_sdk.ref_to_id(self.resource_id),
            ignore_missing=True)

        return self.resource_id
