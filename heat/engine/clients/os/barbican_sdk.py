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

from openstack import exceptions
from oslo_log import log as logging

from heat.common import exception
from heat.engine.clients.os import openstacksdk as sdk_plugin
from heat.engine import constraints

LOG = logging.getLogger(__name__)


def ref_to_id(ref):
    """Return the bare resource UUID from a Barbican HATEOAS ref.

    Barbican identifies resources by full hrefs (e.g.
    http://host/key-manager/v1/secrets/<uuid>) and Heat stores that href as
    the resource_id, matching the old barbicanclient. The openstacksdk
    *typed* proxy calls -- get_secret()/get_container()/get_order() and the
    delete_* calls -- require the bare UUID: passing the full href fetches an
    empty (all-None) resource or 404s on delete. The raw adapter
    get()/delete() accept the full href, so those call sites pass the ref
    through unchanged.
    """
    if ref is None:
        return None
    return ref.rstrip('/').rsplit('/', 1)[-1]


class BarbicanSDKPlugin(sdk_plugin.OpenStackSDKPlugin):

    exceptions_module = exceptions

    service_types = [KEY_MANAGER] = ['key-manager']

    def get_secret_by_ref(self, secret_ref):
        # Metadata-only existence check for the secret constraint. The raw
        # adapter GET skips the typed get_secret()'s payload decrypt (an extra
        # round-trip and payload:decrypt perm the old client never needed here)
        # and, with raise_exc=False, returns a 404 Response instead of raising.
        resp = self.client().key_manager.get(secret_ref)
        if resp.status_code == 404:
            raise exception.EntityNotFound(entity="Secret", name=secret_ref)
        # Surface any other HTTP error (403/500/...), like the old client did.
        resp.raise_for_status()
        return resp

    def get_order_raw(self, order_ref):
        response = self.client().key_manager.get(order_ref)
        exceptions.raise_from_response(response)
        return response.json()

    def get_secret_payload_by_ref(self, secret_ref):
        # RemoteStack needs the decrypted payload, so this keeps the typed
        # get_secret() -> Secret.fetch() path that fetches it.
        try:
            secret = self.client().key_manager.get_secret(
                ref_to_id(secret_ref))
        except Exception as ex:
            if self.is_not_found(ex):
                raise exception.EntityNotFound(
                    entity="Secret",
                    name=secret_ref)
            LOG.info('Failed to get Barbican secret from reference %s',
                     secret_ref)
            raise
        # The SDK's custom Secret.fetch() does not raise on a 404; an unknown
        # secret comes back as an unpopulated resource (secret_ref is None).
        if secret.secret_ref is None:
            raise exception.EntityNotFound(entity="Secret", name=secret_ref)
        return secret.payload

    def get_container_by_ref(self, container_ref):
        try:
            return self.client().key_manager.get_container(
                ref_to_id(container_ref))
        except Exception as ex:
            if self.is_not_found(ex):
                raise exception.EntityNotFound(
                    entity="Container",
                    name=container_ref)
            raise


class SecretConstraint(constraints.BaseCustomConstraint):
    resource_client_name = 'barbicansdk'
    resource_getter_name = 'get_secret_by_ref'
    expected_exceptions = (exception.EntityNotFound,)


class ContainerConstraint(constraints.BaseCustomConstraint):
    resource_client_name = 'barbicansdk'
    resource_getter_name = 'get_container_by_ref'
    expected_exceptions = (exception.EntityNotFound,)
